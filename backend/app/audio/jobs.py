"""Background job runner for audio analysis.

A small thread pool supervises one worker process per analysis (see worker.py), so the API
stays responsive. Job state is persisted in the `analysis_jobs` table. Every job has its own
private folder under the temporary directory, deleted when the job ends, whatever the outcome.

To move analysis to another machine (GPU server, cloud), replace `_run_worker`: it receives a
job description and an audio file and returns the result as a dictionary.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.audio.pipeline import PIPELINE_VERSION, PipelineOptions
from app.core.config import PROJECT_ROOT, get_settings
from app.db.models import AnalysisJob
from app.db.session import session_factory

logger = logging.getLogger("chordcraft.audio")

# The database only knows queued/processing/done/failed, so a cancelled job is stored as
# status "failed" with this stage.
CANCELLED = "cancelled"
CANCELLED_MESSAGE = "Analiza a fost anulată."
TIMEOUT_SECONDS = 3600

_executor: ThreadPoolExecutor | None = None
_lock = threading.Lock()
_active: dict[str, _Running] = {}


class JobFailed(Exception):
    """The worker reported an error that can be shown to the user."""


class JobCancelled(Exception):
    pass


class _Running:
    def __init__(self, user_id: int, cache_key: str) -> None:
        self.user_id, self.cache_key = user_id, cache_key
        self.cancelled = threading.Event()
        self.process: subprocess.Popen[str] | None = None


def executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=max(1, get_settings().analysis_workers), thread_name_prefix="analysis")
    return _executor


def shutdown() -> None:
    global _executor
    with _lock:
        running = list(_active.values())
    for job in running:
        _stop(job)
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None


def _stop(job: _Running) -> None:
    job.cancelled.set()
    if job.process is not None and job.process.poll() is None:
        job.process.kill()


def _set(job_id: str, **values: object) -> None:
    with session_factory()() as db:
        db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(**values))
        db.commit()


# ----------------------------------------------------------------------------- reuse


def cache_key(audio_sha256: str, method: str, options: PipelineOptions, max_seconds: int) -> str:
    """Identity of an analysis: same recording, method, options and pipeline give the same result."""
    material = "|".join((audio_sha256, method, options.cache_token(), str(max_seconds), PIPELINE_VERSION))
    return hashlib.sha256(material.encode()).hexdigest()


def find_reusable(db: Session, user_id: int, key: str) -> AnalysisJob | None:
    """An identical analysis of the same user that is finished or still running."""
    with _lock:
        running = next((i for i, j in _active.items() if j.user_id == user_id and j.cache_key == key and not j.cancelled.is_set()), None)
    if running and (job := db.get(AnalysisJob, running)):
        return job
    return db.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.user_id == user_id, AnalysisJob.status == "done", AnalysisJob.result_json.contains(f'"cache_key": "{key}"', autoescape=True))
        .order_by(AnalysisJob.created_at.desc())
        .limit(1)
    )


# ----------------------------------------------------------------------------- running


def _run_worker(job: _Running, description: dict[str, Any], folder: Path, on_progress: Callable[[str, float], None]) -> dict[str, Any]:
    spec = folder / "job.json"
    spec.write_text(json.dumps({**description, "server_pid": os.getpid()}, ensure_ascii=False), encoding="utf-8")
    flags = 0
    if os.name == "nt":  # stay out of the way of the user's other programs
        flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
    with (folder / "worker.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.audio.worker", str(spec)],
            cwd=PROJECT_ROOT / "backend", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log,
            text=True, encoding="utf-8", creationflags=flags, env={**os.environ, "PYTHONUTF8": "1"},
        )
        job.process = process
        if job.cancelled.is_set():  # cancelled while the process was being created
            process.kill()
        timer = threading.Timer(TIMEOUT_SECONDS, process.kill)
        timer.daemon = True
        timer.start()
        outcome: dict[str, Any] = {}
        try:
            assert process.stdout is not None
            for line in process.stdout:
                message = json.loads(line)
                if "stage" in message:
                    on_progress(message["stage"], message["progress"])
                else:
                    outcome = message
            process.wait()
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
                process.wait()
            if process.stdout is not None:
                process.stdout.close()
    if job.cancelled.is_set():
        raise JobCancelled
    if "error" in outcome:
        raise JobFailed(outcome["error"])
    if "result" not in outcome:
        tail = (folder / "worker.log").read_text(encoding="utf-8", errors="replace")[-2000:]
        logger.error("Analysis worker ended with code %s:\n%s", process.returncode, tail)
        raise JobFailed("Analiza s-a oprit neașteptat (posibil memorie insuficientă). Închide alte programe și încearcă din nou.")
    return json.loads((folder / outcome["result"]).read_text(encoding="utf-8"))


def run_job(job_id: str, audio_path: Path, method: str, options: PipelineOptions | None = None, key: str = "") -> None:
    """Supervise one analysis until it ends (called from the pool)."""
    options = options or PipelineOptions()
    with _lock:
        running = _active.setdefault(job_id, _Running(0, key))
    folder = audio_path.parent
    last_write = 0.0

    def on_progress(stage: str, value: float) -> None:
        nonlocal last_write
        now = time.monotonic()
        if now - last_write >= 0.3:  # stages can report many times per second
            last_write = now
            _set(job_id, stage=stage, progress=round(value, 3))

    def finish(**values: object) -> None:
        _set(job_id, finished_at=datetime.now(timezone.utc), **values)

    try:
        if running.cancelled.is_set():
            raise JobCancelled
        _set(job_id, status="processing", stage="decoding", progress=0.01)
        started = time.perf_counter()
        description = {"audio": str(audio_path), "method": method, "max_seconds": get_settings().max_analysis_seconds, "options": asdict(options)}
        result = _run_worker(running, description, folder, on_progress)
        result["metadata"].update(cache_key=key, total_seconds=round(time.perf_counter() - started, 1))
        logger.info("Analysis %s finished in %.1f s", job_id, result["metadata"]["total_seconds"])
        finish(status="done", stage="done", progress=1.0, method=result["method"]["name"], result_json=json.dumps(result, ensure_ascii=False))
    except JobCancelled:
        finish(status="failed", stage=CANCELLED, error=CANCELLED_MESSAGE)
    except JobFailed as exc:
        finish(status="failed", stage="failed", error=str(exc)[:500])
    except Exception:  # never leave a job stuck in "processing"
        logger.exception("Analysis job %s failed", job_id)
        finish(status="failed", stage="failed", error="Eroare internă în timpul analizei.")
    finally:
        _remove_folder(folder)
        with _lock:
            _active.pop(job_id, None)


def _remove_folder(folder: Path) -> None:
    """Delete a job folder. Only direct children of the temporary directory are ever removed."""
    if folder.resolve().parent != get_settings().tmp_dir.resolve():
        logger.error("Refusing to delete %s: not a job folder", folder)
        return
    for _ in range(10):  # Windows may keep a killed worker's files locked for a moment
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.3)
    logger.warning("Could not delete temporary folder %s", folder)


def new_job_id() -> str:
    return str(uuid.uuid4())


def new_folder() -> Path:
    folder = get_settings().tmp_dir / uuid.uuid4().hex
    folder.mkdir(parents=True)
    return folder


def submit(job_id: str, user_id: int, audio_path: Path, method: str, options: PipelineOptions, key: str) -> None:
    with _lock:
        _active[job_id] = _Running(user_id, key)
    executor().submit(run_job, job_id, audio_path, method, options, key)


def cancel(job_id: str) -> bool:
    """Stop a queued or running job. Returns False if it is no longer active."""
    with _lock:
        job = _active.get(job_id)
    if job is None:
        return False
    _stop(job)
    return True


def cleanup_stale(tmp_dir: Path) -> int:
    """Remove leftover temporary audio (e.g. after a crash) and fail orphaned jobs. Called at startup."""
    removed = 0
    for path in tmp_dir.glob("*"):
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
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
