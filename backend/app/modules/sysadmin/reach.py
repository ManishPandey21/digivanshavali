"""How many people the app reaches and how often they come back (ADR-0057, Reach). Totals only.

Accounts and sign-ins are counted from the records the app keeps anyway. What concerns families comes
from ``platform_usage_count``, sums made once a day by the database itself: this module never sees a
family, and gives averages only when there are enough families that none can be worked out.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.visitors import visitor_counts
from app.models import UsageCount, User, UserSession
from app.modules.sysadmin.schemas import FamilyUseOut, ReachOut, SpanOut

ENOUGH_FAMILIES = 10
MONTH, WEEK = dt.timedelta(days=30), dt.timedelta(days=7)


def _count(db: Session, model: Any, *where: ColumnElement[bool]) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*where)) or 0)


def _active(db: Session, since: dt.datetime, *, opened_before: dt.datetime | None = None) -> int:
    stmt = select(func.count(func.distinct(UserSession.user_id))).where(UserSession.last_seen_at >= since)
    if opened_before is not None:
        stmt = stmt.join(User, User.id == UserSession.user_id).where(User.created_at < opened_before)
    return int(db.scalar(stmt) or 0)


def _usage(db: Session, day: dt.date) -> dict[str, int]:
    return {u.measure: u.amount for u in db.scalars(select(UsageCount).where(UsageCount.day == day))}


def _days_per_person(db: Session, day: dt.date) -> float | None:
    """People on each day, added up, divided by the people of the whole month."""
    n, people_days = db.execute(
        select(func.count(), func.coalesce(func.sum(UsageCount.amount), 0)).where(
            UsageCount.measure == "accounts_in_a_day", UsageCount.day > day - MONTH, UsageCount.day <= day
        )
    ).one()
    people = _active(db, dt.datetime.now(dt.UTC) - MONTH)
    return round(int(people_days) / people, 1) if n == MONTH.days and people else None


def reach(db: Session) -> ReachOut:
    now = dt.datetime.now(dt.UTC)
    month, week = now - MONTH, now - WEEK
    # an account counts once its address or phone number was proven; closed ones were opened as well
    opened = or_(User.email_verified_at.is_not(None), User.email.is_(None))
    visitors = visitor_counts()
    day = db.scalar(select(func.max(UsageCount.day)))
    use = _usage(db, day) if day else {}
    families = use.get("families", 0)

    def average(measure: str) -> float | None:
        return round(use.get(measure, 0) / families, 1) if families >= ENOUGH_FAMILIES else None

    def percent(measure: str) -> int | None:
        return round(100 * use.get(measure, 0) / families) if families >= ENOUGH_FAMILIES else None

    return ReachOut(
        visitors_counted=get_settings().visitor_stats_enabled,
        visitors=SpanOut(
            total=visitors.total if visitors else None,
            month=visitors.month if visitors else None,
            week=visitors.week if visitors else None,
        ),
        new_accounts=SpanOut(
            total=_count(db, User, opened),
            month=_count(db, User, opened, User.created_at >= month),
            week=_count(db, User, opened, User.created_at >= week),
        ),
        active_accounts=SpanOut(total=None, month=_active(db, month), week=_active(db, week)),
        returning_accounts=SpanOut(
            total=None,
            month=_active(db, month, opened_before=month),
            week=_active(db, week, opened_before=week),
        ),
        # sign-in records are deleted after a year, so there is no total
        sign_ins=SpanOut(
            total=None,
            month=_count(db, UserSession, UserSession.created_at >= month),
            week=_count(db, UserSession, UserSession.created_at >= week),
        ),
        days_per_person=_days_per_person(db, day) if day else None,
        families=FamilyUseOut(
            people=average("people"),
            members=average("members"),
            active_members=average("active_members"),
            shared_percent=percent("shared_families"),
            visited_percent=percent("visited_families"),
        ),
        families_counted_on=day,
    )
