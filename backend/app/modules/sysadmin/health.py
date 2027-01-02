"""Is every part of the system working? (ADR-0057, System health and Overview.) Reads only.

It reads what the parts recorded about themselves (``app.core.events.outcomes``) and the two job queues.
No family table is asked, so there is no name, file or family to leave out. A part that recorded
nothing is "not measured", never "ok".
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from dataclasses import dataclass
from typing import Any, get_args

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import events
from app.core.config import get_settings
from app.core.events import PartRecord
from app.modules.sysadmin.schemas import FailureOut, HealthOut, HealthPart, PartOut

log = logging.getLogger(__name__)

# Waiting longer than this needs a look. Most jobs start within seconds, most films within minutes.
LONG_WAIT = {"jobs": dt.timedelta(minutes=15), "films": dt.timedelta(minutes=30)}
ORDER = ("problem", "attention", "ok", "not_measured", "off")
REASONS = frozenset(get_args(FailureOut.model_fields["reason"].annotation))
JOB_NAME = re.compile(r"app\.modules\.([a-z_]+)\.(?:[a-z_]+\.)*([a-z_]+)")


@dataclass
class QueueState:
    waiting: int
    since: dt.datetime | None
    workers: int


def read_queue(name: str) -> QueueState | None:
    """How many jobs wait, since when, and who works on them. None when Redis does not answer."""
    try:
        import redis
        from rq import Queue, Worker

        conn = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2, socket_connect_timeout=2)
        q = Queue(name, connection=conn)
        since = None
        for job_id in q.get_job_ids(0, 1):
            first = q.fetch_job(job_id)
            if first is not None and first.enqueued_at is not None:
                at = first.enqueued_at
                since = at if at.tzinfo else at.replace(tzinfo=dt.UTC)
        return QueueState(q.count, since, Worker.count(queue=q))
    except Exception as exc:
        log.warning("the job queue could not be read: %s", type(exc).__name__)
        return None


def _when(at: float | None) -> dt.datetime | None:
    return dt.datetime.fromtimestamp(at, dt.UTC) if at is not None else None


def _failures(record: PartRecord) -> list[FailureOut]:
    """By reason, the most frequent first. Only a known reason or a task's own name is repeated."""
    counts: dict[tuple[str, str | None], int] = {}
    for stored, n in record.failed.items():
        kind, _, name = stored.partition(":")
        task = None
        if kind == "job":
            known = JOB_NAME.fullmatch(name)
            task = f"{known[1]}.{known[2]}" if known else None
        key = (kind if kind in REASONS else "other", task)
        counts[key] = counts.get(key, 0) + n
    found = [{"reason": r, "task": t, "count": n} for (r, t), n in counts.items()]
    found.sort(key=lambda x: (-int(str(x["count"])), str(x["reason"]), str(x["task"])))
    return [FailureOut.model_validate(x) for x in found]


def _part(
    part: HealthPart,
    record: PartRecord | None,
    now: dt.datetime,
    *,
    queue: QueueState | None = None,
    queued: bool = False,
    off: bool = False,
) -> PartOut:
    """``queued``: the part has a queue of its own, so an unreadable one (``queue=None``) is a problem."""
    if off:
        record, queue, queued = None, None, False
    rec = record or PartRecord()
    failures = _failures(rec)
    failed = sum(f.count for f in failures)
    issue: str | None = None
    if queued and queue is None:
        issue = "unreachable"
    elif queue is not None and queue.workers == 0:
        issue = "no_worker"
    elif failed and (rec.last_ok or 0) < (rec.last_failed or 0):
        issue = "failing"
    elif queue is not None and queue.since is not None and now - queue.since > LONG_WAIT[part]:
        issue = "waiting"
    elif failed:
        issue = "some_failed"
    if off:
        state = "off"
    elif issue:
        state = "attention" if issue in ("waiting", "some_failed") else "problem"
    else:
        # a worker that answers with nothing waiting is at work, even before its first job
        state = "ok" if rec.last_ok is not None or queue is not None else "not_measured"
    values: dict[str, Any] = {
        "part": part,
        "state": state,
        "issue": issue,
        "last_success": _when(rec.last_ok),
        "waiting": queue.waiting if queue else None,
        "waiting_since": queue.since if queue else None,
        "failed": failed if record is not None else None,
        "failures": failures,
    }
    return PartOut.model_validate(values)


def health(db: Session) -> HealthOut:
    s = get_settings()
    now = dt.datetime.now(dt.UTC)
    db.execute(text("SELECT 1"))  # without the database nobody would have come this far
    known = events.outcomes()

    def record(part: str) -> PartRecord | None:
        return None if known is None else known.get(part, PartRecord())

    rq = s.job_mode == "rq"
    web = record("web")
    if web is not None:
        web.last_ok = now.timestamp()  # this very answer
    parts = [
        _part("web", web or PartRecord(last_ok=now.timestamp()), now),
        _part("jobs", record("jobs"), now, queued=rq, queue=read_queue(s.job_queue_name) if rq else None),
        _part(
            "films",
            record("films"),
            now,
            off=s.render_backend == "disabled",
            queued=rq,
            queue=read_queue(s.render_queue_name) if rq and s.render_backend != "disabled" else None,
        ),
        _part("email", record("email"), now),
        _part("sms", record("sms"), now, off=s.sms_backend == "disabled"),
        _part("whatsapp", record("whatsapp"), now, off=s.whatsapp_backend == "disabled"),
        _part("files", record("files"), now),
        _part("storage", record("storage"), now),
        # Backups run on the server, outside the app, which cannot see their results (ADR-0057).
        _part("backups", None, now),
    ]
    parts.sort(key=lambda p: ORDER.index(p.state))
    return HealthOut(checked_at=now, parts=parts)
