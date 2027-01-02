"""Reading the anonymous visitor estimate (ADR-0032). The landing page records it; see
``app.modules.public.site_impact``. Only totals can be read: nothing here knows a browser."""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

import redis

from app.core.config import get_settings

log = logging.getLogger(__name__)
KEY_PREFIX = "vsh:impact:unique:"
TOTAL_KEY = "vsh:impact:total"  # how many browsers were counted for the first time; a number only


@dataclass
class VisitorCounts:
    total: int
    month: int
    week: int


def day_keys(days: int) -> list[str]:
    today = dt.datetime.now(dt.UTC).date()
    return [f"{KEY_PREFIX}{(today - dt.timedelta(days=i)).isoformat()}" for i in range(days)]


def visitor_counts() -> VisitorCounts | None:
    """None while visitors are not counted or the store does not answer: never a false zero."""
    s = get_settings()
    if not s.visitor_stats_enabled:
        return None
    try:
        r = redis.Redis.from_url(s.redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
        month, week = int(r.pfcount(*day_keys(30))), int(r.pfcount(*day_keys(7)))
        # the 30-day figure is an estimate and may be a little above an exact total
        return VisitorCounts(max(int(r.get(TOTAL_KEY) or 0), month), month, week)
    except (redis.RedisError, OSError) as exc:
        log.warning("the visitor counts could not be read: %s", type(exc).__name__)
        return None
