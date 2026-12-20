"""Authorized audio upload and background chord analysis."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.audio import jobs
from app.audio.registry import ANALYZERS, DEFAULT_ANALYZER
from app.audio.validation import internal_path, safe_display_name, validate_upload
from app.core.config import get_settings
from app.core.errors import AppError, bad_request, not_found
from app.core.ratelimit import limiter
from app.db.models import AnalysisJob

router = APIRouter(prefix="/api/audio", tags=["audio"])

CHUNK = 1024 * 1024


class MethodOut(BaseModel):
    name: str
    version: str
    kind: str
    description: str
    confidence_meaning: str | None
    available: bool
    unavailable_reason: str | None
    default: bool


class JobOut(BaseModel):
    id: str
    status: str
    stage: str
    progress: float
    display_filename: str
    method: str | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    result: dict[str, Any] | None


def _job_out(job: AnalysisJob) -> JobOut:
    return JobOut(
        id=job.id,
        status=job.status,
        stage=job.stage,
        progress=job.progress,
        display_filename=job.display_filename,
        method=job.method,
        error=job.error,
        created_at=job.created_at,
        finished_at=job.finished_at,
        result=json.loads(job.result_json) if job.result_json else None,
    )


@router.get("/methods", response_model=list[MethodOut])
def methods() -> list[MethodOut]:
    result = []
    for name, analyzer in ANALYZERS.items():
        ok, reason = analyzer.available()
        m = analyzer.method
        result.append(
            MethodOut(
                name=name, version=m.version, kind=m.kind, description=m.description, confidence_meaning=m.confidence_meaning,
                available=ok, unavailable_reason=reason, default=name == DEFAULT_ANALYZER,
            )
        )
    return result


@router.post("/analyze", response_model=JobOut, status_code=202)
async def analyze(
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
    rights_confirmed: bool = Form(False),
    method: str | None = Form(None),
) -> JobOut:
    """Upload an audio file you have the right to process; analysis runs in the background.

    The file is stored under a random name in the private temporary directory and deleted
    as soon as the analysis finishes. It is never served or shared.
    """
    if not rights_confirmed:
        raise bad_request("rights_not_confirmed", "Confirmă că ai dreptul să încarci și să procesezi această înregistrare.")
    limiter.check(f"audio:{user.id}", 10, 3600)
    analyzer_name = method or DEFAULT_ANALYZER
    analyzer = ANALYZERS.get(analyzer_name)
    if analyzer is None:
        raise bad_request("unknown_method", "Metodă de analiză necunoscută.")
    ok, reason = analyzer.available()
    if not ok:
        raise AppError(503, "analyzer_unavailable", reason or "Analiza audio nu este disponibilă.")

    settings = get_settings()
    settings.ensure_dirs()
    head = await file.read(64)
    try:
        detected = validate_upload(file.filename or "", head)
    except ValueError as exc:
        raise AppError(415, "unsupported_audio", str(exc)) from exc

    path = internal_path(settings.tmp_dir, detected)
    limit = settings.max_upload_mb * 1024 * 1024
    size = len(head)
    try:
        with path.open("wb") as out:
            out.write(head)
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise AppError(413, "payload_too_large", f"Fișierul depășește limita de {settings.max_upload_mb} MB.")
                out.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise

    job = AnalysisJob(
        id=jobs.new_job_id(),
        user_id=user.id,
        display_filename=safe_display_name(file.filename or "audio"),
        method=analyzer_name,
    )
    db.add(job)
    db.commit()
    jobs.submit(job.id, path, analyzer_name)
    return _job_out(job)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: DbSession, user: CurrentUser) -> JobOut:
    job = db.get(AnalysisJob, job_id)
    if job is None or job.user_id != user.id:
        raise not_found("Analiza")
    db.refresh(job)
    return _job_out(job)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(db: DbSession, user: CurrentUser) -> list[JobOut]:
    items = db.scalars(select(AnalysisJob).where(AnalysisJob.user_id == user.id).order_by(AnalysisJob.created_at.desc()).limit(20))
    return [_job_out(j) for j in items]
