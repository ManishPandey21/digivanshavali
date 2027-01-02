"""The view-only system administration area (ADR-0057): who gets in, and what can never be read.

Negative tests first: the area is invisible without ``system.read``, useless without a fresh two-step
session, never returns a family's row or a hidden value, and accepts no write.
"""

from __future__ import annotations

import ast
import datetime as dt
import json
import smtplib
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import redis
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from app.cli import maintenance
from app.core import audit, events, mailer
from app.core.config import get_settings
from app.core.db import get_engine
from app.main import create_app
from app.models import (
    AuditEvent,
    Base,
    ExternalIdentity,
    PlatformCapability,
    TableCount,
    UsageCount,
    User,
    UserSession,
    VocabularyTerm,
)
from app.models.enums import NotificationChannel
from app.models.rls import READ_ONLY_TABLES, RLS_TABLES
from app.modules.masterdata.loader import load_packs
from app.modules.notifications import channels
from app.modules.platform import service as grants
from app.modules.render import films
from app.modules.sysadmin import catalogue, health
from app.modules.sysadmin.catalogue import Group, Show
from tests.conftest import ApiClient, owner_session
from tests.test_platform_capability import ALLOWED_APP_MODULES, _email, enrol_mfa, sign_in

P = "/admin/system"
ROOT = Path(__file__).resolve().parents[1]
ALL_TABLES = set(Base.metadata.tables)


@pytest.fixture(autouse=True)
def suggestion_packs() -> None:
    """The suggestion lists as the loader puts them there; every other test clears the tables."""
    with owner_session() as db:
        load_packs(db)
        db.commit()


@pytest.fixture
def area_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "system_admin_enabled", True)


def admin(make_client: Any, capability: PlatformCapability = PlatformCapability.SYSTEM_READ) -> ApiClient:
    email = _email()
    first: ApiClient = make_client()
    first.register(email=email, name="Asha Rao")
    secret = enrol_mfa(first)
    with owner_session() as db:
        grants.grant(
            db, email=email, capability=capability, holder_name="Asha Rao", reason="ops", operator="Ravi"
        )
        db.commit()
    c = sign_in(make_client, email, secret)
    assert c.user is not None
    c.user["email"] = email
    return c


def routes() -> list[tuple[str, str]]:
    paths = create_app().openapi()["paths"]
    return [(m.upper(), p) for p, ops in paths.items() if p.startswith("/api/v1" + P) for m in ops]


# also open to a holder of master_data.admin
LISTS = (f"{P}/lists", f"{P}/lists/gotra")


def every_url() -> list[str]:
    return [
        f"{P}/session",
        f"{P}/tables",
        f"{P}/tables/person",
        f"{P}/tables/geo_unit/rows",
        f"{P}/activity",
        f"{P}/health",
        f"{P}/reach",
        *LISTS,
    ]


# a POST only so that the address stays out of URLs and logs; it changes nothing (ADR-0057 §6)
LOOKUP = f"{P}/accounts/lookup"


def look_up(c: ApiClient, email: str) -> Any:
    return c.post(LOOKUP, json={"email": email})


def codes(c: ApiClient) -> set[int]:
    me = c.user["email"] if c.user else "nobody@example.com"
    return {c.get(u).status_code for u in every_url()} | {look_up(c, me).status_code}


# ------------------------------------------------------------------ who gets in
def test_the_area_is_hidden_from_everyone_without_the_permission(
    area_on: None, make_client: Any, tree: dict[str, Any], owner: ApiClient
) -> None:
    assert [r for r in routes() if r[0] != "GET"] == [("POST", "/api/v1" + LOOKUP)]
    assert len(routes()) == len(every_url()) + 1
    assert codes(make_client()) == {401}
    assert codes(owner) == {404}  # the administrator of a family
    with owner_session() as db:  # the old flag grants nothing
        db.execute(update(User).values(is_system_admin=True))
        db.commit()
    assert codes(owner) == {404}
    assert owner.get("/auth/me").json()["platform_capabilities"] == []


def test_the_two_permissions_do_not_open_each_others_area(
    area_on: None, make_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "masterdata_console_enabled", True)
    lists_only = admin(make_client, PlatformCapability.MASTER_DATA_ADMIN)
    assert lists_only.user is not None
    assert {lists_only.get(u).status_code for u in every_url() if u not in LISTS} == {404}
    assert look_up(lists_only, lists_only.user["email"]).status_code == 404
    assert {lists_only.get(u).status_code for u in LISTS} == {200}  # ADR-0057 §2
    monkeypatch.setattr(get_settings(), "masterdata_console_enabled", False)
    assert {lists_only.get(u).status_code for u in LISTS} == {404}  # each area has its own switch
    monkeypatch.setattr(get_settings(), "masterdata_console_enabled", True)
    system = admin(make_client)
    assert system.get("/admin/master-data/session").status_code == 404
    assert codes(system) == {200}


def test_the_area_is_off_by_default_even_for_a_holder(make_client: Any) -> None:
    c = admin(make_client)
    assert get_settings().system_admin_enabled is False
    assert codes(c) == {404}
    assert c.get("/auth/me").json()["platform_capabilities"] == []


def test_a_holder_needs_a_recent_two_step_session(area_on: None, make_client: Any) -> None:
    c = admin(make_client)
    assert codes(c) == {200}
    assert c.get("/auth/me").json()["platform_capabilities"] == ["system.read"]
    with owner_session() as db:
        db.execute(update(User).values(mfa_enabled_at=dt.datetime.now(dt.UTC) - dt.timedelta(days=2)))
        db.execute(
            update(UserSession).values(
                mfa_verified_at=dt.datetime.now(dt.UTC) - dt.timedelta(hours=12, minutes=1)
            )
        )
        db.commit()
    for url in every_url():
        r = c.get(url)
        assert r.status_code == 403 and r.json()["error"]["code"] == "admin_mfa_required"
    r = look_up(c, c.user["email"])  # type: ignore[index]
    assert r.status_code == 403 and r.json()["error"]["code"] == "admin_mfa_required"


def test_nothing_can_be_written(area_on: None, make_client: Any) -> None:
    c = admin(make_client)
    for url in every_url():
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert c.request(method, url).status_code == 405
    for method in ("GET", "PUT", "PATCH", "DELETE"):
        assert c.request(method, LOOKUP).status_code == 405


# ------------------------------------------------------------------ the catalogue is complete
def test_every_table_is_classified() -> None:
    assert set(catalogue.GROUPS) == ALL_TABLES, "classify the new table in sysadmin/catalogue.py"
    assert all(catalogue.GROUPS[t] is Group.FAMILY for t in RLS_TABLES)
    for t in ("tree", "tree_membership", "tree_invitation", "profile_claim_invite", "calendar_feed"):
        assert catalogue.GROUPS[t] is Group.FAMILY


def test_every_column_of_an_open_table_is_classified() -> None:
    for name, spec in catalogue.OPEN.items():
        assert catalogue.GROUPS[name] in (Group.REFERENCE, Group.ACCOUNTS)
        assert set(spec.columns) == set(Base.metadata.tables[name].columns.keys()), name
        assert set(spec.lead) <= {c for c, s in spec.columns.items() if s is not Show.HIDDEN}
        assert set(spec.search) <= {c for c, s in spec.columns.items() if s is Show.PLAIN}
        assert set(spec.filters) <= {c for c, s in spec.columns.items() if s in (Show.PLAIN, Show.FILLED)}
    assert not {"auth_token", "phone_code", "audit_event", "platform_table_count"} & set(catalogue.OPEN)


def test_secrets_and_links_between_accounts_are_hidden() -> None:
    secret = ("hash", "secret", "_enc", "lookup", "token", "subject", "user_agent", "reason", "wording_sha")
    for name, spec in catalogue.OPEN.items():
        for col, show in spec.columns.items():
            if any(s in col for s in secret) or col == "ip":
                assert show is Show.HIDDEN, f"{name}.{col}"
            if catalogue.GROUPS[name] is Group.ACCOUNTS and col in ("id", "user_id"):
                assert show is Show.HIDDEN, f"{name}.{col} would lead from a masked row to an account"
            if "email" in col and not col.endswith("_at"):
                assert show is Show.EMAIL, f"{name}.{col}"


def test_an_unlisted_table_and_column_stay_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(catalogue.GROUPS, "geo_unit")
    monkeypatch.delitem(catalogue.OPEN["vocabulary"].columns, "source")  # type: ignore[attr-defined]
    assert catalogue.group_of("geo_unit") is Group.FAMILY
    assert catalogue.open_spec("geo_unit") is None
    assert catalogue.show("vocabulary", "source") is Show.HIDDEN


def test_every_table_has_a_plain_description_in_both_languages() -> None:
    for lang in ("en", "hi"):
        path = ROOT.parent / "frontend" / "src" / "i18n" / "locales" / f"{lang}.json"
        words = json.loads(path.read_text(encoding="utf-8"))["sysadmin"]
        assert set(words["tables"]) == ALL_TABLES
        named = {c for s in catalogue.OPEN.values() for c in (*s.lead, *s.search, *s.filters)}
        assert set(words["columns"]) == named


# ------------------------------------------------------------------ tables and counts
def test_all_tables_are_listed_with_structure_only(
    area_on: None, make_client: Any, tree: dict[str, Any]
) -> None:
    c = admin(make_client)
    body = c.get(f"{P}/tables").json()
    assert {t["name"] for t in body["items"]} == ALL_TABLES and body["counted_on"] is None
    assert all(t["rows"] is None and t["few"] is False for t in body["items"])  # never 0 when unknown
    person = c.get(f"{P}/tables/person").json()
    assert person["group"] == "family" and person["rows_open"] is False
    assert {x["values"] for x in person["columns"]} == {"never"}
    user = {x["name"]: x for x in c.get(f"{P}/tables/app_user").json()["columns"]}
    assert user["password_hash"]["values"] == "hidden" and user["email"]["values"] == "masked"
    assert user["is_active"]["values"] == "shown"
    link = {x["name"]: x for x in c.get(f"{P}/tables/user_session").json()["columns"]}["user_id"]
    assert link["points_to"] == "app_user"


def count(table: str, n: int, days_ago: int = 0) -> None:
    with owner_session() as db:
        day = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=days_ago)
        db.merge(TableCount(day=day, table_name=table, row_count=n))
        db.commit()


def test_small_counts_and_changes_that_reveal_them_are_withheld(area_on: None, make_client: Any) -> None:
    c = admin(make_client)
    for table, before, now in (
        ("person", 100, 140),
        ("tree", 4, 30),
        ("household", 30, 4),
        ("document", 0, 12),
        ("event", 50, 0),
    ):
        count(table, before, 31)
        count(table, now)
    count("property", 12)  # nothing to compare with
    got = {t["name"]: (t["rows"], t["few"], t["change"]) for t in c.get(f"{P}/tables").json()["items"]}
    assert got["person"] == (140, False, 40)
    assert got["tree"] == (30, False, None)  # 30 and +26 would tell that there were 4
    assert got["household"] == (None, True, None)
    assert got["document"] == (12, False, 12)
    assert got["event"] == (0, False, -50)
    assert got["property"] == (12, False, None)
    assert got["source"] == (None, False, None)


def test_the_daily_count_sees_every_family_but_returns_no_row(tree: dict[str, Any], owner: ApiClient) -> None:
    r = owner.post(f"/trees/{tree['id']}/people", json={"names": [{"given_name": "Ram"}]})
    assert r.status_code == 201, r.text
    for _ in range(2):  # safe to run again the same day
        assert maintenance.main(["count-tables"]) == 0
    with owner_session() as db:
        rows = {x.table_name: x.row_count for x in db.scalars(select(TableCount))}
        people = db.execute(text("SELECT count(*) FROM person")).scalar()
    assert set(rows) == ALL_TABLES and rows["person"] == people and people
    with get_engine().connect() as c:  # the application's own role
        assert c.execute(text("SELECT count(*) FROM person")).scalar() == 0  # row-level security holds
        assert "platform_table_count" in READ_ONLY_TABLES
        with pytest.raises(Exception, match="permission denied"):
            c.execute(text("UPDATE platform_table_count SET row_count = 1"))
    with get_engine().connect() as c, pytest.raises(Exception, match="permission denied"):
        c.execute(text("UPDATE platform_usage_count SET amount = 1"))


@pytest.mark.parametrize("name", ["platform_count_tables", "platform_count_usage"])
def test_the_count_function_is_not_open_to_everyone(name: str) -> None:
    with owner_session() as db:
        config, definer, public = db.execute(
            text(
                "SELECT proconfig, prosecdef, has_function_privilege('public', oid, 'execute') FROM pg_proc "
                "WHERE proname = :name"
            ),
            {"name": name},
        ).one()
        assert definer and public is False and config == ["search_path=pg_catalog, pg_temp"]
        args = db.scalar(text("SELECT pronargs FROM pg_proc WHERE proname = :n"), {"n": name})
        assert args == 0


# ------------------------------------------------------------------ rows
def test_no_family_or_secret_row_by_any_name(
    area_on: None, make_client: Any, owner: ApiClient, tree: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "system_admin_rate_limit_per_minute", 1000)
    owner.post(f"/trees/{tree['id']}/people", json={"names": [{"given_name": "Ramdhari"}]})
    c = admin(make_client)
    for name in sorted(ALL_TABLES - set(catalogue.OPEN)):
        r = c.get(f"{P}/tables/{name}/rows")
        assert r.status_code == 403 and r.json()["error"]["code"] == "rows_not_shown", name
    for name in ("nope", "alembic_version", "pg_user", "app_user;select 1", "public.person", "PERSON"):
        assert c.get(f"{P}/tables/{name}/rows").status_code == 404
        assert c.get(f"{P}/tables/{name}").status_code == 404


def test_account_rows_are_masked_and_carry_no_hidden_value(area_on: None, make_client: Any) -> None:
    other = "meena.sharma@example.org"
    m: ApiClient = make_client()
    m.register(email=other, name="Meena Sharma")
    c = admin(make_client)
    r = c.get(f"{P}/tables/app_user/rows")
    assert r.status_code == 200, r.text
    meena = next(x for x in r.json()["items"] if x["display_name"] == "Meena S•••")
    assert meena["email"] == "m•••@example.org" and meena["email_verified_at"] is True
    assert meena["mfa_enabled_at"] is False and meena["is_active"] is True
    assert len(meena["created_at"]) == 10  # the day, not the moment
    with owner_session() as db:
        users = db.scalars(select(User)).all()
        secrets = [str(v) for u in users for v in (u.id, u.email, u.password_hash, u.mfa_secret_enc) if v]
        secrets += [str(v) for s in db.scalars(select(UserSession)) for v in (s.id, s.token_hash, s.ip) if v]
    for name in catalogue.OPEN:
        page = c.get(f"{P}/tables/{name}/rows")
        assert page.status_code == 200, name
        assert not [s for s in secrets if s in page.text], name
        hidden = {k for k, s in catalogue.OPEN[name].columns.items() if s is Show.HIDDEN}
        assert all(not hidden & set(row) for row in page.json()["items"])


def test_rows_are_filtered_searched_and_paged(area_on: None, make_client: Any) -> None:
    from tests.test_geo import load

    load("2026-02")
    c = admin(make_client)
    unverified = {"email": _email("ravi"), "password": "correct horse battery", "display_name": "Ravi Sharma"}
    assert make_client().post("/auth/register", json=unverified).status_code == 202
    rows = f"{P}/tables/app_user/rows"
    names = [x["display_name"] for x in c.get(rows, params={"where": "email_verified_at:no"}).json()["items"]]
    assert names == ["Ravi S•••"]
    assert c.get(rows, params={"where": ["email_verified_at:no", "is_active:no"]}).json()["items"] == []
    for bad in ("email:yes", "password_hash:yes", "is_active:perhaps", "nope"):
        assert c.get(rows, params={"where": bad}).status_code == 422
    assert c.get(rows, params={"q": "ravi"}).status_code == 422  # people cannot be searched here

    geo = f"{P}/tables/geo_unit/rows"
    page = c.get(geo, params={"limit": 5}).json()
    seen = list(page["items"])
    while page["next_cursor"]:
        page = c.get(geo, params={"limit": 5, "cursor": page["next_cursor"]}).json()
        seen += page["items"]
    assert len(seen) == 14 and len({json.dumps(x, sort_keys=True) for x in seen}) == 14
    one = seen[3]["name_en"]
    assert one in [x["name_en"] for x in c.get(geo, params={"q": one[:4].lower()}).json()["items"]]
    assert c.get(geo, params={"q": "%"}).json()["items"] == []  # a wildcard is an ordinary character
    assert c.get(geo, params={"limit": 51}).status_code == 422


def test_looking_is_recorded_without_the_values(area_on: None, make_client: Any) -> None:
    c = admin(make_client)
    c.get(f"{P}/tables/app_user/rows")
    c.get(f"{P}/tables/geo_unit/rows", params={"q": "Lucknow"})
    c.get(f"{P}/tables/person/rows")
    with owner_session() as db:
        seen = db.scalars(select(AuditEvent).where(AuditEvent.action == "sysadmin.rows_viewed")).all()
        uid = db.scalar(select(User.id).where(User.email == c.user["email"]))  # type: ignore[index]
    assert [e.details for e in seen] == [{"table": "app_user"}, {"table": "geo_unit"}]
    assert all(e.tree_id is None and e.actor_user_id == uid and e.summary is None for e in seen)


def test_looking_is_rate_limited(area_on: None, make_client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "system_admin_rate_limit_per_minute", 3)
    c = admin(make_client)
    got = [c.get(f"{P}/tables/vocabulary/rows").status_code for _ in range(5)]
    assert got == [200, 200, 200, 429, 429]


# ------------------------------------------------------------------ one account
def account(c: ApiClient, email: str) -> dict[str, Any]:
    r = look_up(c, email)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def change(email: str, **values: Any) -> None:
    with owner_session() as db:
        db.execute(update(User).where(User.email == email).values(**values))
        db.commit()


def test_one_account_opens_by_its_full_address_only(
    area_on: None, make_client: Any, owner: ApiClient, tree: dict[str, Any]
) -> None:
    c = admin(make_client)
    email = owner.get("/auth/me").json()["email"]
    got = account(c, f"  {email.upper()} ")
    assert set(got) == {
        "email",
        "active",
        "email_confirmed",
        "password",
        "google",
        "phone",
        "two_step",
        "language",
        "joined_on",
        "last_seen_on",
        "open_sessions",
        "consent",
        "consent_on",
        "consent_version",
        "families",
        "reason",
    }
    assert (got["email"], got["families"], got["open_sessions"]) == (email, 1, 1)
    assert got["active"] and got["email_confirmed"] and got["password"] and not got["google"]
    assert got["consent"] == "given" and got["reason"] == "none" and len(got["joined_on"]) == 10
    text_ = json.dumps(got)
    assert tree["id"] not in text_ and tree["name"] not in text_ and "Tree Owner" not in text_
    for part in (email[:-1], "%@example.com", email.split("@")[0] + "@example.org"):
        r = look_up(c, part)
        assert r.status_code in (404, 422), part
    assert look_up(c, "nobody@example.com").json()["error"]["code"] == "account_not_found"


def test_a_deleted_family_is_not_counted(
    area_on: None, make_client: Any, owner: ApiClient, tree: dict[str, Any]
) -> None:
    c = admin(make_client)
    email = owner.get("/auth/me").json()["email"]
    with owner_session() as db:
        db.execute(text("UPDATE tree SET deleted_at = now()"))
        db.commit()
    assert account(c, email)["families"] == 0


def test_the_reason_they_cannot_sign_in(area_on: None, make_client: Any) -> None:
    c = admin(make_client)
    email = _email("ravi")
    body = {"email": email, "password": "correct horse battery", "display_name": "Ravi Sharma"}
    assert make_client().post("/auth/register", json=body).status_code == 202
    got = account(c, email)
    assert (got["reason"], got["last_seen_on"], got["open_sessions"]) == ("email_unconfirmed", None, 0)
    now = dt.datetime.now(dt.UTC)
    change(email, email_verified_at=now)
    assert account(c, email)["reason"] == "consent"  # a new account that has not answered the notice
    change(email, predates_notice=True)
    assert account(c, email)["reason"] == "none"
    change(email, mfa_enabled_at=now)
    assert account(c, email)["reason"] == "two_step"
    change(email, must_change_password=True)
    assert account(c, email)["reason"] == "temporary_password"
    change(email, is_active=False)
    assert account(c, email)["reason"] == "switched_off"


def test_an_account_made_with_google_has_no_password_until_one_is_set(
    area_on: None, make_client: Any
) -> None:
    c = admin(make_client)
    email = _email("kiran")
    with owner_session() as db:
        user = User(
            email=email,
            password_hash="x",
            display_name="Kiran",
            email_verified_at=dt.datetime.now(dt.UTC),
            predates_notice=True,
        )
        db.add(user)
        db.flush()
        db.add(ExternalIdentity(user_id=user.id, provider="google", subject="s-1", email_at_link=email))
        db.commit()
    got = account(c, email)
    assert got["google"] and not got["password"] and got["reason"] == "no_password"
    assert "s-1" not in json.dumps(got)
    change(email, password_changed_at=dt.datetime.now(dt.UTC) + dt.timedelta(hours=1))
    got = account(c, email)
    assert got["password"] and got["reason"] == "none"


def test_a_closed_account_cannot_be_found(area_on: None, make_client: Any) -> None:
    gone: ApiClient = make_client()
    email = _email("gone")
    gone.register(email=email)
    assert gone.post("/auth/close-account", json={"password": "correct horse battery"}).status_code == 200
    c = admin(make_client)
    assert look_up(c, email).status_code == 404


def test_looking_up_accounts_is_limited_and_recorded_without_the_address(
    area_on: None, make_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "system_admin_lookups_per_minute", 3)
    c = admin(make_client)
    me = c.user["email"]  # type: ignore[index]
    got = [look_up(c, e).status_code for e in (me, "nobody@example.com", me, me)]
    assert got == [200, 404, 200, 429]
    with owner_session() as db:
        seen = db.scalars(select(AuditEvent).where(AuditEvent.action.like("sysadmin.account%"))).all()
        uid = db.scalar(select(User.id).where(User.email == me))
    assert [(e.action, e.target_id) for e in seen] == [
        ("sysadmin.account_opened", uid),
        ("sysadmin.account_not_found", None),
        ("sysadmin.account_opened", uid),
    ]
    assert all(e.tree_id is None and not e.details and e.summary is None for e in seen)


# ------------------------------------------------------------------ activity
def test_activity_tells_what_administrators_did_and_nothing_of_families(
    area_on: None, make_client: Any, owner: ApiClient, tree: dict[str, Any]
) -> None:
    c = admin(make_client)
    for _ in range(2):  # opening the area is recorded once for each sign-in
        c.get(f"{P}/session")
    c.get(f"{P}/tables/app_user/rows")
    look_up(c, owner.get("/auth/me").json()["email"])
    r = c.get(f"{P}/activity")
    assert r.status_code == 200, r.text
    body = r.json()
    assert [(x["action"], x["who"], x["subject"]) for x in body["items"]] == [
        ("account_opened", "Asha Rao", None),
        ("rows_viewed", "Asha Rao", "app_user"),
        ("opened", "Asha Rao", None),
        ("capability_granted", None, "Asha Rao"),
    ]
    assert body["items"][-1]["capability"] == "system.read"
    assert {k for x in body["items"] for k in x} == {"at", "who", "action", "subject", "capability"}
    assert [a["name"] for a in body["administrators"]] == ["Asha Rao"]
    for hidden in (tree["id"], tree["name"], owner.get("/auth/me").json()["id"], "testclient", "ops"):
        assert hidden not in r.text


def test_a_family_entry_never_appears_in_activity(
    area_on: None, make_client: Any, owner: ApiClient, tree: dict[str, Any]
) -> None:
    c = admin(make_client)
    uid = c.get("/auth/me").json()["id"]
    with owner_session() as db:
        for tid in (uuid.UUID(tree["id"]), None):
            for action in ("sysadmin.rows_viewed", "person.updated", "sysadmin.something_new"):
                if tid is None and action == "sysadmin.rows_viewed":
                    continue
                audit.record(
                    db,
                    action=action,
                    actor_user_id=uuid.UUID(uid),
                    tree_id=tid,
                    details={"table": "Ramdhari"},
                )
        audit.record(
            db, action="sysadmin.rows_viewed", actor_user_id=uuid.UUID(uid), details={"table": "Ramdhari"}
        )
        db.commit()
    r = c.get(f"{P}/activity")
    assert "Ramdhari" not in r.text  # only a real table's name is ever repeated
    assert [x["action"] for x in r.json()["items"]] == ["rows_viewed", "capability_granted"]


def test_activity_is_filtered_by_person_and_period_and_paged(area_on: None, make_client: Any) -> None:
    c = admin(make_client)
    with owner_session() as db:
        uid = db.scalar(select(User.id).where(User.email == c.user["email"]))  # type: ignore[index]
        for days in (0, 10, 60, 400):
            e = audit.record(db, action="sysadmin.opened", actor_user_id=uid)
            e.created_at = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
        db.commit()
    url = f"{P}/activity"
    who = c.get(url).json()["administrators"][0]["id"]
    counts = [len(c.get(url, params={"days": d, "administrator": who}).json()["items"]) for d in (7, 30, 90)]
    assert counts == [1, 2, 3]  # the operator's grant is not this person's doing
    assert c.get(url, params={"days": 5000}).status_code == 422
    assert c.get(url, params={"administrator": str(uuid.uuid4())}).json()["items"] == []
    first = c.get(url, params={"days": 90, "limit": 2}).json()
    rest = c.get(url, params={"days": 90, "limit": 2, "cursor": first["next_cursor"]}).json()
    assert len(first["items"]) == 2 and len(rest["items"]) == 2 and rest["next_cursor"] is None


# ------------------------------------------------------------------ system health
@pytest.fixture
def fresh() -> Iterator[None]:
    events.reset_local()
    yield
    events.reset_local()


def parts(c: ApiClient) -> dict[str, dict[str, Any]]:
    r = c.get(f"{P}/health")
    assert r.status_code == 200, r.text
    return {p["part"]: p for p in r.json()["parts"]}


def test_a_part_that_reported_nothing_is_never_called_working(
    area_on: None, make_client: Any, fresh: None
) -> None:
    c = admin(make_client)
    events.reset_local()  # the sign-up above sent an email
    got = parts(c)
    assert {k: v["state"] for k, v in got.items()} == {
        "web": "ok",
        "jobs": "not_measured",
        "films": "off",
        "email": "not_measured",
        "sms": "off",
        "whatsapp": "off",
        "files": "not_measured",
        "storage": "not_measured",
        "backups": "not_measured",
    }
    assert got["backups"]["failed"] is None and got["email"]["failed"] == 0


def test_failures_are_counted_by_reason_and_problems_come_first(
    area_on: None, make_client: Any, fresh: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = admin(make_client)
    clock = [dt.datetime.now(dt.UTC).timestamp() - 30 * 3600]
    monkeypatch.setattr(events.time, "time", lambda: clock[0])
    events.reset_local()
    events.outcome("email", "busy")  # 30 hours ago: no longer counted
    clock[0] += 29 * 3600
    for reason in ("address_refused", "address_refused", "busy"):
        events.outcome("email", reason)
    events.outcome("storage", "file_failed")
    events.outcome("jobs", "job:app.modules.documents.processing.process_document")
    events.outcome("jobs", "job:Ramdhari Sharma <ram@example.com>")  # nothing unknown is repeated
    clock[0] += 60
    events.outcome("storage")
    r = c.get(f"{P}/health")
    got = parts(c)
    assert (got["email"]["state"], got["email"]["issue"], got["email"]["failed"]) == ("problem", "failing", 3)
    assert got["email"]["failures"] == [
        {"reason": "address_refused", "task": None, "count": 2},
        {"reason": "busy", "task": None, "count": 1},
    ]
    assert (got["storage"]["state"], got["storage"]["issue"]) == ("attention", "some_failed")
    assert {(f["reason"], f["task"]) for f in got["jobs"]["failures"]} == {
        ("job", "documents.process_document"),
        ("job", None),
    }
    assert "Ramdhari" not in r.text and "ram@" not in r.text
    states = [p["state"] for p in r.json()["parts"]]
    assert states == sorted(states, key=health.ORDER.index) and states[0] == "problem"


def test_one_wrong_address_does_not_make_email_a_problem(
    area_on: None, make_client: Any, fresh: None
) -> None:
    c = admin(make_client)
    events.reset_local()
    events.outcome("email")
    events.outcome("email", "address_refused")
    got = parts(c)["email"]
    assert (got["state"], got["issue"], got["failed"]) == ("attention", "some_failed", 1)


def test_the_queues_tell_of_a_missing_worker_and_a_long_wait(
    area_on: None, make_client: Any, fresh: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = admin(make_client)
    s = get_settings()
    now = dt.datetime.now(dt.UTC)
    monkeypatch.setattr(s, "render_backend", "stub")
    monkeypatch.setattr(events, "_client", lambda: None)
    queues: dict[str, Any] = {
        s.job_queue_name: health.QueueState(2, now - dt.timedelta(minutes=1), 0),
        s.render_queue_name: health.QueueState(1, now - dt.timedelta(hours=3), 1),
    }
    monkeypatch.setattr(health, "read_queue", lambda name: queues[name])
    monkeypatch.setattr(s, "job_mode", "rq")
    got = parts(c)
    assert (got["jobs"]["state"], got["jobs"]["issue"], got["jobs"]["waiting"]) == ("problem", "no_worker", 2)
    assert (got["films"]["state"], got["films"]["issue"]) == ("attention", "waiting")
    queues[s.job_queue_name] = health.QueueState(0, None, 1)
    queues[s.render_queue_name] = None
    got = parts(c)
    assert (got["jobs"]["state"], got["films"]["issue"]) == ("ok", "unreachable")


def test_an_unreadable_record_is_not_taken_for_good_news(
    area_on: None, make_client: Any, fresh: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = admin(make_client)
    monkeypatch.setattr(events, "outcomes", lambda: None)
    got = parts(c)
    assert got["web"]["state"] == "ok"
    assert (got["email"]["state"], got["email"]["failed"]) == ("not_measured", None)


def test_the_record_is_shared_through_redis(monkeypatch: pytest.MonkeyPatch, fresh: None) -> None:
    conn = redis.Redis.from_url(get_settings().redis_url, socket_timeout=1)
    try:
        conn.ping()
    except redis.RedisError:
        pytest.skip("Redis is not running")
    prefix = f"test:{uuid.uuid4()}:"
    monkeypatch.setattr(events, "_LAST_KEY", prefix + "last")
    monkeypatch.setattr(events, "_HOUR_KEY", prefix + "hour:")
    monkeypatch.setattr(events, "_client", lambda: conn)
    try:
        events.outcome("email")
        events.outcome("email", "busy")
        events.outcome("email", "busy")
        known = events.outcomes()
        assert known is not None and known["email"].failed == {"busy": 2}
        assert (known["email"].last_failed or 0) >= (known["email"].last_ok or 0) > 0
        hours = list(conn.scan_iter(prefix + "hour:*"))
        assert hours and all(0 < conn.ttl(h) <= 26 * 3600 for h in hours)
    finally:
        for key in conn.scan_iter(prefix + "*"):
            conn.delete(key)


def test_mail_and_message_failures_get_a_fixed_reason_and_never_the_reply(
    fresh: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    to = "ram@example.com"
    refused = smtplib.SMTPRecipientsRefused({to: (550, b"no such user ram@example.com")})
    later = smtplib.SMTPRecipientsRefused({to: (451, b"try later")})
    cases: list[tuple[Exception, str]] = [
        (refused, "address_refused"),
        (later, "busy"),
        (smtplib.SMTPAuthenticationError(535, b"bad"), "login_refused"),
        (smtplib.SMTPDataError(554, b"spam"), "message_refused"),
        (smtplib.SMTPServerDisconnected("gone"), "unreachable"),
        (TimeoutError(), "unreachable"),
        (RuntimeError(), "other"),
    ]
    assert [mailer.failure_reason(e) for e, _ in cases] == [r for _, r in cases]

    def fail(_: Any) -> None:
        raise refused

    monkeypatch.setattr(get_settings(), "mail_backend", "smtp")
    monkeypatch.setattr(mailer, "_deliver_smtp", fail)
    mailer.send(to, "Hello", "text", "<p>text</p>")
    known = events.outcomes()
    assert known is not None and known["email"].failed == {"address_refused": 1}
    assert "jobs" not in known  # an email that failed is not counted as a failed task too

    codes_ = {c: channels.failure_reason(c) for c in ("http_429", "http_503", "http_401", "http_400", "x")}
    assert list(codes_.values()) == ["busy", "busy", "login_refused", "message_refused", "other"]
    monkeypatch.setattr(get_settings(), "sms_backend", "mock")
    monkeypatch.setenv("VSH_NOTIFICATION_MOCK_FAIL", "sms")
    with pytest.raises(channels.ProviderError):
        channels.provider_for(NotificationChannel.SMS).send(
            channels.OutboundMessage(
                channel=NotificationChannel.SMS, to="+910000000000", subject="", text="x"
            )
        )
    known = events.outcomes()
    assert known is not None and known["sms"].failed == {"other": 1}


def test_an_unhandled_error_is_counted_for_the_website(fresh: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_: Any) -> Any:
        raise RuntimeError("Ramdhari")

    monkeypatch.setattr("app.main.readiness", broken)
    client = TestClient(create_app(), raise_server_exceptions=False)
    assert client.get("/api/v1/health/ready").status_code == 500
    for _ in range(50):  # written outside the event loop
        known = events.outcomes() or {}
        if "web" in known:
            break
        time.sleep(0.02)
    assert known["web"].failed == {"server_error": 1}


def test_work_done_for_families_reports_on_itself(
    fresh: None, owner: ApiClient, tree: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    events.reset_local()
    url = f"/trees/{tree['id']}/exports/gedcom"
    assert owner.get(url).status_code < 300
    known = events.outcomes()
    assert known is not None and known["files"].last_ok and not known["files"].failed
    films.record_failure("worker_lost")
    films.record_failure("Error:/tmp/ramdhari.png")  # whatever the renderer printed last
    films.record_failure("content_changed")  # the family changed it: not a fault
    known = events.outcomes()
    assert known is not None and known["films"].failed == {"worker_lost": 1, "other": 1}


# ------------------------------------------------------------------ reach
@pytest.fixture
def usage(client: Any) -> Iterator[Any]:
    """Set the daily usage sums of a day, as the counting function would."""

    def put(day: dt.date, **amounts: int) -> None:
        with owner_session() as db:
            for measure, amount in amounts.items():
                db.merge(UsageCount(day=day, measure=measure, amount=amount))
            db.commit()

    yield put
    with owner_session() as db:
        db.execute(text("DELETE FROM platform_usage_count"))
        db.commit()


def reach_of(c: ApiClient) -> dict[str, Any]:
    r = c.get(f"{P}/reach")
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_new_and_returning_accounts_are_counted_by_week_and_month(area_on: None, make_client: Any) -> None:
    c = admin(make_client)
    before = reach_of(c)
    now = dt.datetime.now(dt.UTC)
    ages = {"a": (3, 1), "b": (20, 10), "c": (200, 2), "d": (200, 100)}  # days: opened, last seen
    for key, (opened, seen) in ages.items():
        email = _email()
        make_client().register(name=key, email=email)
        with owner_session() as db:
            user = db.scalars(select(User).where(User.email == email)).one()
            user.created_at = now - dt.timedelta(days=opened)
            db.execute(
                update(UserSession)
                .where(UserSession.user_id == user.id)
                .values(created_at=now - dt.timedelta(days=seen), last_seen_at=now - dt.timedelta(days=seen))
            )
            db.commit()
    after = reach_of(c)

    def grown(figure: str) -> list[int | None]:
        spans = ("total", "month", "week")
        return [None if after[figure][s] is None else after[figure][s] - before[figure][s] for s in spans]

    assert grown("new_accounts") == [4, 2, 1]
    assert grown("active_accounts") == [None, 3, 2]
    assert grown("returning_accounts") == [None, 1, 1]
    month, week = grown("sign_ins")[1:]
    assert month is not None and week is not None and month > week > 0


def test_family_averages_are_given_only_for_enough_families(
    area_on: None, make_client: Any, usage: Any
) -> None:
    c = admin(make_client)
    today = dt.datetime.now(dt.UTC).date()
    sums = {"people": 120, "members": 30, "active_members": 15, "shared_families": 5, "visited_families": 8}
    usage(today, families=9, **sums)
    assert set(reach_of(c)["families"].values()) == {None}
    usage(today, families=10, **sums)
    got = reach_of(c)
    assert got["families"] == {
        "people": 12.0,
        "members": 3.0,
        "active_members": 1.5,
        "shared_percent": 50,
        "visited_percent": 80,
    }
    assert got["families_counted_on"] == today.isoformat()


def test_days_per_person_waits_for_a_whole_month(area_on: None, make_client: Any, usage: Any) -> None:
    c = admin(make_client)
    today = dt.datetime.now(dt.UTC).date()
    for i in range(29):
        usage(today - dt.timedelta(days=i), accounts_in_a_day=10)
    assert reach_of(c)["days_per_person"] is None
    usage(today - dt.timedelta(days=29), accounts_in_a_day=10)
    got = reach_of(c)
    assert got["days_per_person"] == round(300 / got["active_accounts"]["month"], 1)


def test_the_daily_count_sums_up_families_without_naming_one(
    area_on: None, owner: ApiClient, tree: dict[str, Any], usage: Any
) -> None:
    def counted() -> dict[str, int]:
        maintenance.main(["count-tables"])
        with owner_session() as db:
            rows = db.scalars(select(UsageCount)).all()
            assert {type(r.amount) for r in rows} == {int}
            return {r.measure: r.amount for r in rows}

    first = counted()  # a family without people does not count
    for given in ("Ram", "Sita"):
        r = owner.post(f"/trees/{tree['id']}/people", json={"names": [{"given_name": given}]})
        assert r.status_code == 201, r.text
    then = counted()
    grown = {k: then[k] - first[k] for k in then}
    assert grown == {
        "families": 1,
        "people": 2,
        "members": 1,
        "active_members": 1,
        "shared_families": 0,
        "visited_families": 1,
        "accounts_in_a_day": 0,
    }


def test_visitors_are_read_as_totals_and_never_as_a_false_zero(
    area_on: None, make_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = admin(make_client)
    got = reach_of(c)
    assert got["visitors_counted"] is False
    assert got["visitors"] == {"total": None, "month": None, "week": None}
    monkeypatch.setattr(get_settings(), "visitor_stats_enabled", True)
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    got = reach_of(c)
    assert got["visitors_counted"] is True and got["visitors"]["month"] is None


# ------------------------------------------------------------------ suggestion lists
def test_the_lists_show_terms_and_status_but_nothing_a_family_added(
    area_on: None, make_client: Any, owner: ApiClient, tree: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    r = owner.post(f"/trees/{tree['id']}/vocabularies/gotra/terms", json={"label": "Ramdhari own gotra"})
    assert r.status_code in (200, 201), r.text
    with owner_session() as db:
        db.add(VocabularyTerm(vocabulary_key="gotra", code="zz_old", labels={"en": "Old"}, status="retired"))
        db.add(VocabularyTerm(vocabulary_key="gotra", code="zz_ok", labels={"en": "Ok"}, status="reviewed"))
        db.commit()
    c = admin(make_client)
    try:
        got = c.get(f"{P}/lists").json()
        gotra = next(x for x in got["items"] if x["key"] == "gotra")
        r = c.get(f"{P}/lists/gotra")
        one = r.json()
        assert got["suggestions_on"] is True and one["suggestions_on"] is True
        assert gotra["retired"] == 1 and gotra["reviewed"] >= 1
        assert len(one["terms"]) == gotra["reviewed"] + gotra["draft"] + gotra["retired"]
        kashyapa = next(t for t in one["terms"] if t["code"] == "kashyapa")
        assert kashyapa["labels"]["hi"] == "कश्यप" and "Kashyap" in kashyapa["aliases"]
        assert set(kashyapa) == {"code", "labels", "aliases", "parent", "source_url", "status"}
        assert "Ramdhari" not in r.text
        assert c.get(f"{P}/lists/no-such-list").status_code == 404
        # with suggestions switched off the administrator still sees the lists, and that they are off
        monkeypatch.setattr(get_settings(), "masterdata_enabled", False)
        assert c.get(f"{P}/lists").json()["suggestions_on"] is False
    finally:
        with owner_session() as db:
            db.execute(text("DELETE FROM vocabulary_term WHERE code IN ('zz_old', 'zz_ok')"))
            db.commit()


def test_a_list_holder_needs_two_steps_too(make_client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "masterdata_console_enabled", True)
    c = admin(make_client, PlatformCapability.MASTER_DATA_ADMIN)
    with owner_session() as db:
        db.execute(update(UserSession).values(mfa_verified_at=None))
        db.commit()
    for url in LISTS:
        r = c.get(url)
        assert r.status_code == 403 and r.json()["error"]["code"] == "admin_mfa_required"


# ------------------------------------------------------------------ boundaries
def test_the_module_imports_no_family_code() -> None:
    import app.models as models
    from app.models.base import TreeScopedMixin

    files = sorted((ROOT / "app" / "modules" / "sysadmin").glob("*.py"))
    assert len(files) >= 4
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module:
                parts = node.module.split(".")
                if node.module.startswith("app.modules."):
                    assert parts[2] in ALLOWED_APP_MODULES | {"sysadmin"}, node.module
                assert node.module != "app.authz.context"
                for a in node.names:
                    obj = getattr(models, a.name, None) if node.module.startswith("app.models") else None
                    assert not (isinstance(obj, type) and issubclass(obj, TreeScopedMixin)), a.name
            if isinstance(node, ast.Name | ast.Attribute):
                assert (node.id if isinstance(node, ast.Name) else node.attr) != "bind_tree"


def test_an_administrator_still_cannot_open_a_family(
    area_on: None, make_client: Any, tree: dict[str, Any]
) -> None:
    c = admin(make_client)
    for path in ("", "/people", "/audit", "/documents", f"/people/{uuid.uuid4()}"):
        assert c.get(f"/trees/{tree['id']}{path}").status_code == 404
