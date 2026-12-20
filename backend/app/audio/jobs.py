"""Lightweight background job runner for audio analysis (local MVP).

Jobs run in a small thread pool so long analyses never block API requests. Job state is
persisted in the `analysis_jobs` table; the uploaded file is always deleted when the job
ends (success or failure). A distributed queue is intentionally not used.
"""

from __future__ import annotations

import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import update

from app.audio.registry import analyze_audio
from app.audio.types import AnalyzerUnavailable, AudioDecodeError
from app.core.config import get_settings
from app.db.models import AnalysisJob
from app.db.session import session_factory

logger = logging.getLogger("chordcraft.audio")

_executor: ThreadPoolExecutor | None = None


def executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=max(1, get_settings().analysis_workers), thread_name_prefix="analysis")
    return _executor


def shutdown() -> None:
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None


def _set(job_id: str, **values: object) -> None:
    with session_factory()() as db:
        db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(**values))
        db.commit()


def run_job(job_id: str, audio_path: Path, method: str | None) -> None:
    """Execute one analysis job synchronously (called from the pool, or directly in tests)."""
    settings = get_settings()
    try:
        _set(job_id, status="processing", stage="decoding", progress=0.05)
        result = analyze_audio(
            str(audio_path),
            method=method,
            progress=lambda stage, value: _set(job_id, stage=stage, progress=round(value, 2)),
            max_seconds=settings.max_analysis_seconds,
        )
        _set(
            job_id,
            status="done",
            stage="done",
            progress=1.0,
            method=result.method.name,
            result_json=json.dumps(result.to_dict(), ensure_ascii=False),
            finished_at=datetime.now(timezone.utc),
        )
    except (AudioDecodeError, AnalyzerUnavailable) as exc:
        _set(job_id, status="failed", stage="failed", error=str(exc)[:500], finished_at=datetime.now(timezone.utc))
    except Exception:  # never leave a job stuck in "processing"
        logger.exception("Analysis job %s failed", job_id)
        _set(job_id, status="failed", stage="failed", error="Eroare internă în timpul analizei.", finished_at=datetime.now(timezone.utc))
    finally:
        try:
            audio_path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not delete temporary file for job %s", job_id)


def new_job_id() -> str:
    return str(uuid.uuid4())


def submit(job_id: str, audio_path: Path, method: str | None) -> None:
    executor().submit(run_job, job_id, audio_path, method)


def cleanup_stale(tmp_dir: Path) -> int:
    """Remove leftover temporary audio (e.g. after a crash) and fail orphaned jobs. Called at startup."""
    removed = 0
    for path in tmp_dir.glob("*"):
        if path.is_file():
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
    with session_factory()() as db:
        db.execute(
            update(AnalysisJob)
            .where(AnalysisJob.status.in_(("queued", "processing")))
            .values(status="failed", stage="failed", error="Analiza a fost întreruptă de repornirea serverului.")
        )
        db.commit()
    return removed
