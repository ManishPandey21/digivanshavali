"""Operational event counters shared by the API and the background worker.

The worker has no HTTP endpoint, so what happens there (job outcomes and durations, email delivery
failures, OCR failures, storage read errors) is counted in Redis when jobs run through RQ, and every
API replica exposes the shared totals in ``/metrics`` (aggregate them with ``max``, not ``sum``).
Without Redis (``JOB_MODE=sync``) the counters live in the process.

Only fixed, low-cardinality names are recorded: never user input, IDs or addresses. Recording never
raises: telemetry must not fail a job or a request.
"""

from __future__ import annotations

import functools
import logging
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, ParamSpec, TypeVar

from app.core.config import get_settings

log = logging.getLogger(__name__)

_KEY = "vsh:metrics:v1"
_LAST_KEY = "vsh:health:v1:last"
_HOUR_KEY = "vsh:health:v1:hour:"
_lock = threading.Lock()
_local: dict[str, float] = defaultdict(float)
_local_last: dict[str, float] = {}
_local_hours: dict[int, dict[str, int]] = {}
_quiet_until: dict[str, float] = {}
_redis: Any = None


def _client() -> Any:
    global _redis
    if get_settings().job_mode != "rq":
        return None
    if _redis is None:
        import redis

        _redis = redis.Redis.from_url(get_settings().redis_url, socket_timeout=1)
    return _redis


def _add(fields: dict[str, float]) -> None:
    try:
        r = _client()
        if r is None:
            with _lock:
                for k, v in fields.items():
                    _local[k] += v
            return
        pipe = r.pipeline(transaction=False)
        for k, v in fields.items():
            pipe.hincrbyfloat(_KEY, k, v)
        pipe.execute()
    except Exception as exc:  # pragma: no cover - telemetry must never break the caller
        log.warning("could not record metric: %s", type(exc).__name__)


def record(event: str) -> None:
    """Count one occurrence of a named operational event (e.g. ``mail_delivery_failed``)."""
    _add({f"event|{event}": 1})


def record_job(job: str, outcome: str, seconds: float) -> None:
    _add({f"job|{job}|{outcome}": 1, f"jobsec|{job}": seconds, f"jobcount|{job}": 1})


# ---------------------------------------------------------------- what the System health screen reads
# The counters above have no times. These say when a part of the system last worked, and how often and
# why it failed in the last day (ADR-0057). Parts and reasons are fixed names from the code.
P = ParamSpec("P")
T = TypeVar("T")
Part = Literal["web", "jobs", "films", "email", "sms", "whatsapp", "files", "storage"]
HOURS = 25  # the current hour and the 24 before it, so nothing of the last 24 hours is missed


@dataclass
class PartRecord:
    last_ok: float | None = None
    last_failed: float | None = None
    failed: dict[str, int] = field(default_factory=dict)  # by reason, last 24 hours


def outcome(part: Part, reason: str | None = None, *, every: float = 0) -> None:
    """One success of ``part``, or with ``reason`` one failure. Successes within ``every`` seconds of
    the last one this process wrote are not written again (for very frequent work)."""
    now = time.time()
    if reason is None:
        with _lock:
            if now < _quiet_until.get(part, 0):
                return
            _quiet_until[part] = now + every
    else:
        _quiet_until.pop(part, None)  # the next success must be seen
    hour = int(now // 3600)
    # a refused address is the recipient's fault: it is counted, but the part itself did its work
    last = None if reason == "address_refused" else f"{part}|{'ok' if reason is None else 'failed'}"
    try:
        r = _client()
        if r is None:
            with _lock:
                if last is not None:
                    _local_last[last] = now
                if reason is not None:
                    counts = _local_hours.setdefault(hour, {})
                    counts[f"{part}|{reason}"] = counts.get(f"{part}|{reason}", 0) + 1
                for old in [h for h in _local_hours if h <= hour - HOURS]:
                    del _local_hours[old]
            return
        pipe = r.pipeline(transaction=False)
        if last is not None:
            pipe.hset(_LAST_KEY, last, now)
        if reason is not None:
            pipe.hincrby(f"{_HOUR_KEY}{hour}", f"{part}|{reason}", 1)
            pipe.expire(f"{_HOUR_KEY}{hour}", (HOURS + 1) * 3600)
        pipe.execute()
    except Exception as exc:
        log.warning("could not record an outcome: %s", type(exc).__name__)


def outcomes() -> dict[str, PartRecord] | None:
    """What is known of each part, or None when the record itself cannot be read."""
    hour = int(time.time() // 3600)
    hours: list[dict[str, int]]
    try:
        r = _client()
        if r is None:
            with _lock:
                last = dict(_local_last)
                hours = [dict(c) for h, c in _local_hours.items() if h > hour - HOURS]
        else:
            pipe = r.pipeline(transaction=False)
            pipe.hgetall(_LAST_KEY)
            for h in range(hour - HOURS + 1, hour + 1):
                pipe.hgetall(f"{_HOUR_KEY}{h}")
            first, *rest = pipe.execute()
            last = {k.decode(): float(v) for k, v in first.items()}
            hours = [{k.decode(): int(v) for k, v in c.items()} for c in rest]
    except Exception as exc:
        log.warning("could not read the outcomes: %s", type(exc).__name__)
        return None
    out: dict[str, PartRecord] = defaultdict(PartRecord)
    for key, at in last.items():
        part, _, what = key.partition("|")
        setattr(out[part], "last_ok" if what == "ok" else "last_failed", at)
    for counts in hours:
        for key, n in counts.items():
            part, _, reason = key.partition("|")
            out[part].failed[reason] = out[part].failed.get(reason, 0) + n
    return dict(out)


def watched(part: Part, reason: str) -> Callable[[Callable[P, T]], Callable[P, T]]:
    """Record each run of a function: a success, or a failure unless the app refused on purpose."""

    def wrap(fn: Callable[P, T]) -> Callable[P, T]:
        @functools.wraps(fn)
        def run(*args: P.args, **kwargs: P.kwargs) -> T:
            from app.core.errors import ApiError

            try:
                result = fn(*args, **kwargs)
            except ApiError:
                raise
            except Exception:
                outcome(part, reason)
                raise
            outcome(part)
            return result

        return run

    return wrap


def snapshot() -> dict[str, float]:
    """All counters, from Redis when jobs use RQ, otherwise from this process."""
    try:
        r = _client()
        if r is None:
            with _lock:
                return dict(_local)
        return {k.decode(): float(v) for k, v in r.hgetall(_KEY).items()}
    except Exception as exc:
        log.warning("could not read shared metrics: %s", type(exc).__name__)
        return {}


def reset_local() -> None:
    """Tests only."""
    with _lock:
        _local.clear()
        _local_last.clear()
        _local_hours.clear()
        _quiet_until.clear()
