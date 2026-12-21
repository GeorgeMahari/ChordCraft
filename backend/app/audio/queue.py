"""The analysis queue, kept in the `analysis_jobs` table (API server side).

Life of a job:

    queued ──claim──> processing ──complete──> done
      ^                   │  └──fail──────────> failed
      └── lease expired ──┘      (cancel, too many attempts, waited too long: failed too)

- The API never runs analyses. Workers (any number, on any machine) ask for work over HTTPS
  and take one job at a time with a *lease*: they must renew it while they work.
- A worker that disappears (machine off, network lost, crash) stops renewing; when its lease
  expires the job goes back to the queue, up to `job_max_attempts` times.
- Nothing is lost when the API restarts: the queue lives in the database, the audio in the
  private audio store.
- A job nobody picked up within `queue_ttl_hours` fails with an explanation; its audio is
  deleted. So are the audio files of every job that ends.

Claiming is a conditional UPDATE (`... WHERE status = 'queued'`): of two workers trying to take
the same job, only one row update succeeds, on SQLite and PostgreSQL alike.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.audio.pipeline import PIPELINE_VERSION, PipelineOptions
from app.audio.store import get_store
from app.core.config import get_settings
from app.db.models import AnalysisJob, AnalysisWorker, AuthSession

logger = logging.getLogger("chordcraft.queue")

# The status column only knows queued/processing/done/failed, so a cancelled job is stored as
# status "failed" with this stage.
CANCELLED = "cancelled"
CANCELLED_MESSAGE = "Analiza a fost anulată."
WAITED_TOO_LONG = "Niciun worker de analiză nu a fost disponibil în {hours} de ore. Încarcă înregistrarea din nou."
TOO_MANY_ATTEMPTS = "Workerul de analiză s-a oprit de {attempts} ori în timpul acestei analize. Încearcă din nou mai târziu."


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime | None) -> datetime | None:
    # SQLite returns naive datetimes; values are always written in UTC.
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class LeaseLost(Exception):
    """The job is no longer this worker's: cancelled, finished, or given to another worker."""


# ----------------------------------------------------------------------------- submitting


def cache_key(audio_sha256: str, method: str, options: PipelineOptions, max_seconds: int) -> str:
    """Identity of an analysis: same recording, method, options and pipeline give the same result."""
    material = "|".join((audio_sha256, method, options.cache_token(), str(max_seconds), PIPELINE_VERSION))
    return hashlib.sha256(material.encode()).hexdigest()


def find_reusable(db: Session, user_id: int, key: str) -> AnalysisJob | None:
    """An identical analysis of the same user that is finished, waiting or running."""
    return db.scalar(
        select(AnalysisJob)
        .where(
            AnalysisJob.user_id == user_id,
            AnalysisJob.cache_key == key,
            AnalysisJob.status.in_(("queued", "processing", "done")),
            AnalysisJob.cancel_requested.is_(False),
        )
        .order_by(AnalysisJob.created_at.desc())
        .limit(1)
    )


def pending_count(db: Session, user_id: int) -> int:
    return db.scalar(
        select(func.count(AnalysisJob.id)).where(AnalysisJob.user_id == user_id, AnalysisJob.status.in_(("queued", "processing")))
    ) or 0


def queue_position(db: Session, job: AnalysisJob) -> int | None:
    """1 for the next job to be taken; None if the job is not waiting."""
    if job.status != "queued":
        return None
    ahead = db.scalar(
        select(func.count(AnalysisJob.id)).where(AnalysisJob.status == "queued", AnalysisJob.created_at < job.created_at)
    ) or 0
    return ahead + 1


def finish_values(**values: Any) -> dict[str, Any]:
    return {"finished_at": now(), "lease_expires_at": None, "audio_key": None, **values}


def cancel(db: Session, job: AnalysisJob) -> None:
    """Stop a job at its owner's request.

    A waiting job ends at once. A running one ends at once too: its worker learns it at its
    next lease renewal (a few seconds) and stops the analysis.
    """
    if job.status not in ("queued", "processing"):
        return
    audio_key = job.audio_key
    for name, value in finish_values(status="failed", stage=CANCELLED, error=CANCELLED_MESSAGE, cancel_requested=True).items():
        setattr(job, name, value)
    db.commit()
    get_store().delete(audio_key)


# ----------------------------------------------------------------------------- workers


_KEEP: Any = object()


def record_worker(db: Session, worker_id: str, *, version: str | None = None, capabilities: dict | None = None,
                  current_job_id: str | None = _KEEP) -> None:
    worker = db.get(AnalysisWorker, worker_id)
    if worker is None:
        worker = AnalysisWorker(id=worker_id, last_seen_at=now())
        db.add(worker)
    worker.last_seen_at = now()
    if version is not None:
        worker.version = version[:32]
    if capabilities is not None:
        worker.capabilities_json = json.dumps(capabilities, ensure_ascii=False)
    if current_job_id is not _KEEP:
        worker.current_job_id = current_job_id
    db.commit()


def release_worker_jobs(db: Session, worker_id: str) -> int:
    """A worker that (re)starts holds no job: its unfinished ones go back to the queue now
    instead of waiting for their leases to expire."""
    result = db.execute(
        update(AnalysisJob)
        .where(AnalysisJob.worker_id == worker_id, AnalysisJob.status == "processing")
        .values(status="queued", stage="queued", progress=0.0, worker_id=None, lease_expires_at=None)
    )
    db.commit()
    return result.rowcount or 0


def online_workers(db: Session) -> list[AnalysisWorker]:
    since = now() - timedelta(seconds=get_settings().worker_online_seconds)
    return list(db.scalars(select(AnalysisWorker).where(AnalysisWorker.last_seen_at >= since)))


def known_capabilities(db: Session) -> tuple[dict[str, Any] | None, bool]:
    """What analysis the site can offer: the report of the most recently seen worker, and
    whether any worker is online now. (None if no worker ever reported.)"""
    latest = db.scalar(
        select(AnalysisWorker).where(AnalysisWorker.capabilities_json.is_not(None)).order_by(AnalysisWorker.last_seen_at.desc()).limit(1)
    )
    if latest is None:
        return None, False
    seen = aware(latest.last_seen_at)
    online = seen is not None and seen >= now() - timedelta(seconds=get_settings().worker_online_seconds)
    return json.loads(latest.capabilities_json or "{}"), online


def claim(db: Session, worker_id: str, methods: set[str] | None = None) -> AnalysisJob | None:
    """Give the oldest waiting job this worker can run to it, or None."""
    settings = get_settings()
    query = (
        select(AnalysisJob.id)
        .where(AnalysisJob.status == "queued", AnalysisJob.cancel_requested.is_(False))
        .order_by(AnalysisJob.created_at)
        .limit(10)
    )
    if methods is not None:
        query = query.where(AnalysisJob.method.in_(methods))
    for job_id in db.scalars(query).all():
        started = now()
        taken = db.execute(
            update(AnalysisJob)
            .where(AnalysisJob.id == job_id, AnalysisJob.status == "queued")
            .values(
                status="processing", stage="downloading", progress=0.0, worker_id=worker_id, started_at=started,
                lease_expires_at=started + timedelta(seconds=settings.job_lease_seconds), attempts=AnalysisJob.attempts + 1,
            )
            .execution_options(synchronize_session=False)
        )
        db.commit()
        if taken.rowcount == 1:
            job = db.get(AnalysisJob, job_id)
            assert job is not None
            db.refresh(job)
            return job
    return None


def held_job(db: Session, job_id: str, worker_id: str) -> AnalysisJob:
    """The job, if this worker still holds its lease."""
    job = db.get(AnalysisJob, job_id)
    if job is not None:
        db.refresh(job)
    if job is None or job.status != "processing" or job.worker_id != worker_id:
        raise LeaseLost
    return job


def renew(db: Session, job_id: str, worker_id: str, stage: str, progress: float) -> AnalysisJob:
    """Progress report from the worker, which also extends its lease."""
    job = held_job(db, job_id, worker_id)
    job.stage = stage[:32]
    job.progress = max(0.0, min(1.0, round(progress, 3)))
    job.lease_expires_at = now() + timedelta(seconds=get_settings().job_lease_seconds)
    db.commit()
    return job


def complete(db: Session, job_id: str, worker_id: str, result: dict[str, Any]) -> AnalysisJob:
    job = held_job(db, job_id, worker_id)
    result.setdefault("metadata", {})["cache_key"] = job.cache_key
    audio_key = job.audio_key
    method = result.get("method", {}).get("name") if isinstance(result.get("method"), dict) else None
    for name, value in finish_values(
        status="done", stage="done", progress=1.0, method=(method or job.method), result_json=json.dumps(result, ensure_ascii=False), error=None
    ).items():
        setattr(job, name, value)
    db.commit()
    get_store().delete(audio_key)
    return job


def fail(db: Session, job_id: str, worker_id: str, message: str, retry: bool) -> AnalysisJob:
    """The worker could not finish. `retry`: it was not the recording's fault (the worker is
    stopping, ran out of memory...), so another attempt may succeed."""
    job = held_job(db, job_id, worker_id)
    if retry and job.attempts < get_settings().job_max_attempts:
        job.status, job.stage, job.progress, job.worker_id, job.lease_expires_at = "queued", "queued", 0.0, None, None
        db.commit()
        return job
    audio_key = job.audio_key
    for name, value in finish_values(status="failed", stage="failed", error=message[:500]).items():
        setattr(job, name, value)
    db.commit()
    get_store().delete(audio_key)
    return job


# ----------------------------------------------------------------------------- housekeeping


def reap(db: Session) -> dict[str, int]:
    """Periodic upkeep, run by the API server. Safe to run from several servers at once."""
    settings = get_settings()
    store = get_store()
    current = now()
    counts = {"requeued": 0, "failed": 0, "expired": 0, "sessions": 0, "orphans": 0}

    # Workers that stopped renewing: back to the queue, or failed after too many attempts.
    stale = db.scalars(
        select(AnalysisJob).where(AnalysisJob.status == "processing", AnalysisJob.lease_expires_at < current)
    ).all()
    for job in stale:
        if job.attempts >= settings.job_max_attempts:
            audio_key = job.audio_key
            for name, value in finish_values(status="failed", stage="failed", error=TOO_MANY_ATTEMPTS.format(attempts=job.attempts)).items():
                setattr(job, name, value)
            store.delete(audio_key)
            counts["failed"] += 1
        else:
            job.status, job.stage, job.progress, job.worker_id, job.lease_expires_at = "queued", "queued", 0.0, None, None
            counts["requeued"] += 1
    db.commit()

    # Waited too long for any worker.
    too_old = db.scalars(
        select(AnalysisJob).where(AnalysisJob.status == "queued", AnalysisJob.created_at < current - timedelta(hours=settings.queue_ttl_hours))
    ).all()
    for job in too_old:
        audio_key = job.audio_key
        for name, value in finish_values(status="failed", stage="failed", error=WAITED_TOO_LONG.format(hours=settings.queue_ttl_hours)).items():
            setattr(job, name, value)
        store.delete(audio_key)
        counts["expired"] += 1
    db.commit()

    counts["sessions"] = db.execute(delete(AuthSession).where(AuthSession.expires_at < current)).rowcount or 0
    db.commit()

    # Audio no unfinished job refers to (an upload interrupted between saving and the database).
    referenced = set(db.scalars(select(AnalysisJob.audio_key).where(AnalysisJob.audio_key.is_not(None))))
    for key in store.keys():
        path = store.path(key)
        if key not in referenced and path is not None and path.stat().st_mtime < current.timestamp() - 3600:
            store.delete(key)
            counts["orphans"] += 1
    if any(counts.values()):
        logger.info("Queue upkeep: %s", counts)
    return counts
