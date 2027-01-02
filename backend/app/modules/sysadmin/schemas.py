from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from app.api.schemas import ApiModel

Cell = str | int | float | bool | None


class SystemSessionOut(ApiModel):
    # sign in again with password and authenticator code after this time
    mfa_valid_until: dt.datetime


class TableOut(ApiModel):
    name: str
    group: Literal["reference", "accounts", "family", "audit"]
    # whether its rows may be looked at
    rows_open: bool
    # null with ``few``: between 1 and 9. null without it: not counted yet.
    rows: int | None
    few: bool
    # since 30 days before the count; null when unknown or when it would reveal a small count
    change: int | None


class TableItemOut(TableOut):
    # so that the list can be searched by column as well
    column_names: list[str]


class TableListOut(ApiModel):
    items: list[TableItemOut]
    counted_on: dt.date | None


class ColumnOut(ApiModel):
    name: str
    kind: Literal["text", "number", "yes_no", "date", "datetime", "id", "list", "structured"]
    required: bool
    points_to: str | None
    values: Literal["shown", "masked", "hidden", "never"]


class TableDetailOut(TableOut):
    counted_on: dt.date | None
    columns: list[ColumnOut]
    # for the list of rows: its few columns, those a search looks in, and the yes/no filters
    lead: list[str]
    search: list[str]
    filters: list[str]


class AccountOut(ApiModel):
    """One person's account, for helping them sign in. No name, and no family but how many."""

    email: str
    active: bool
    email_confirmed: bool
    # ways to sign in
    password: bool
    google: bool
    phone: bool
    two_step: bool
    language: str
    joined_on: dt.date
    last_seen_on: dt.date | None
    open_sessions: int
    consent: Literal["given", "due", "required", "withdrawn"]
    consent_on: dt.date | None
    consent_version: str | None
    families: int
    # what most likely stops them, the first that applies
    reason: Literal[
        "switched_off",
        "email_unconfirmed",
        "temporary_password",
        "two_step",
        "no_password",
        "consent",
        "none",
    ]


ActivityAction = Literal[
    "opened", "rows_viewed", "account_opened", "account_not_found", "capability_granted", "capability_revoked"
]


class ActivityOut(ApiModel):
    at: dt.datetime
    # null: an operator, on the server
    who: str | None
    action: ActivityAction
    # the table looked at, or the administrator a permission was given to or taken from
    subject: str | None
    capability: str | None


class AdministratorOut(ApiModel):
    id: uuid.UUID
    name: str


class ActivityPageOut(ApiModel):
    items: list[ActivityOut]
    next_cursor: str | None
    administrators: list[AdministratorOut]


HealthPart = Literal["web", "jobs", "films", "email", "sms", "whatsapp", "files", "storage", "backups"]


class FailureOut(ApiModel):
    reason: Literal[
        "server_error",
        "job",
        "address_refused",
        "message_refused",
        "login_refused",
        "busy",
        "unreachable",
        "not_queued",
        "render_timeout",
        "worker_lost",
        "queue_unavailable",
        "import_failed",
        "export_failed",
        "file_failed",
        "other",
    ]
    # the background task that stopped, for ``job``
    task: str | None
    count: int


class PartOut(ApiModel):
    part: HealthPart
    # not_measured: nothing is known, which is never shown as working
    state: Literal["problem", "attention", "ok", "not_measured", "off"]
    # why it is not ok, the most serious first
    issue: Literal["unreachable", "no_worker", "failing", "waiting", "some_failed"] | None
    last_success: dt.datetime | None
    waiting: int | None
    waiting_since: dt.datetime | None
    failed: int | None
    failures: list[FailureOut]


class HealthOut(ApiModel):
    checked_at: dt.datetime
    parts: list[PartOut]


class SpanOut(ApiModel):
    """One figure over three spans; None where it is not known."""

    total: int | None
    month: int | None  # the last 30 days
    week: int | None  # the last 7 days


class FamilyUseOut(ApiModel):
    """Averages over all families, never about one. None below 10 families."""

    people: float | None
    members: float | None
    active_members: float | None
    shared_percent: int | None
    visited_percent: int | None


class ReachOut(ApiModel):
    visitors_counted: bool
    visitors: SpanOut
    new_accounts: SpanOut
    active_accounts: SpanOut
    returning_accounts: SpanOut
    sign_ins: SpanOut
    # on how many of the last 30 days an active person used the app; None until 30 days are counted
    days_per_person: float | None
    families: FamilyUseOut
    families_counted_on: dt.date | None


class ListOut(ApiModel):
    """One suggestion list: public reference data, nothing of a family."""

    key: str
    description: str
    version: int
    source: str | None
    licence: str | None
    allows_custom: bool
    reviewed: int
    draft: int  # suggested to families as well
    retired: int
    updated_at: dt.datetime


class ListsOut(ApiModel):
    # False when the whole service is switched off: no list is suggested to anyone
    suggestions_on: bool
    items: list[ListOut]


class ListTermOut(ApiModel):
    code: str
    labels: dict[str, str]
    aliases: list[str]
    parent: str | None  # the code of the term it is linked to in another list
    source_url: str | None
    status: Literal["draft", "reviewed", "retired"]


class ListDetailOut(ListOut):
    suggestions_on: bool
    terms: list[ListTermOut]
