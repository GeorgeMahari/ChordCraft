"""Authorized audio upload and queued chord analysis.

The API server only queues analyses: separate analysis workers run them (see audio/queue.py
and api/routes/worker.py). What can be analysed comes from the workers' reports, so this
server needs neither the audio libraries nor the models. Uploads are accepted while every
worker is offline; they wait in the queue until one returns.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.audio import queue
from app.audio.pipeline import PipelineOptions
from app.audio.store import get_store
from app.audio.sync import build_sheet
from app.audio.types import EstimatedChord, LyricLine, LyricWord
from app.audio.validation import safe_display_name, validate_upload
from app.core.config import get_settings
from app.core.errors import AppError, bad_request, not_found
from app.core.ratelimit import limiter
from app.db.models import AnalysisJob
from app.schemas.arrangements import validate_chord_label
from app.schemas.common import NamingOption, SpellingOption, StrictInput
from app.schemas.music import SheetView
from app.services.arrangements import build_sheet_view

router = APIRouter(prefix="/api/audio", tags=["audio"])

CHUNK = 1024 * 1024
LANGUAGES = ("ro", "en", "es", "fr", "it", "de", "pt", "hu", "ru", "uk", "nl", "pl", "tr", "el")


class MethodOut(BaseModel):
    name: str
    version: str
    kind: str
    description: str
    confidence_meaning: str | None
    available: bool
    unavailable_reason: str | None
    default: bool
    pipeline: bool  # supports separation, lyrics and the other stage options


class StageOut(BaseModel):
    available: bool
    reason: str | None


class CapabilitiesOut(BaseModel):
    separation: StageOut
    lyrics: StageOut
    lyrics_models: list[str]
    languages: list[str]
    extensions: list[str]
    # Whether a worker has ever reported (analysis configured at all) and whether one is
    # connected now (otherwise new analyses wait in the queue).
    worker_known: bool
    worker_online: bool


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
    reused: bool = False
    queue_position: int | None = None  # 1 = next to be analysed; only while queued
    worker_online: bool = False


class JobSummaryOut(BaseModel):
    id: str
    status: str
    stage: str
    display_filename: str
    created_at: datetime


class SheetEvent(StrictInput):
    chord: str = Field(min_length=1, max_length=32)
    start: float = Field(ge=0, le=36_000)
    end: float = Field(ge=0, le=36_000)
    bar: int | None = Field(default=None, ge=0, le=100_000)

    @field_validator("chord")
    @classmethod
    def _chord(cls, value: str) -> str:
        return validate_chord_label(value)


class SheetWord(StrictInput):
    text: str = Field(max_length=200)
    start: float = Field(ge=0, le=36_000)
    end: float = Field(ge=0, le=36_000)


class SheetLyricLine(StrictInput):
    text: str = Field(max_length=1_000)
    start: float = Field(ge=0, le=36_000)
    end: float = Field(ge=0, le=36_000)
    words: list[SheetWord] = Field(default_factory=list, max_length=500)


class SheetRequest(StrictInput):
    events: list[SheetEvent] = Field(max_length=2_000)
    lines: list[SheetLyricLine] = Field(default_factory=list, max_length=2_000)
    key: str | None = Field(default=None, max_length=16)
    semitones: int = Field(default=0, ge=-48, le=48)
    naming: NamingOption = "standard"
    spelling: SpellingOption = "auto"


class SheetResponse(BaseModel):
    text: str
    view: SheetView


def _job_out(db: DbSession, job: AnalysisJob, reused: bool = False) -> JobOut:
    _, online = queue.known_capabilities(db)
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
        reused=reused,
        queue_position=queue.queue_position(db, job),
        worker_online=online,
    )


def _own_job(db: DbSession, job_id: str, user: CurrentUser) -> AnalysisJob:
    job = db.get(AnalysisJob, job_id)
    if job is None or job.user_id != user.id:
        raise not_found("Analiza")  # do not reveal other users' jobs
    db.refresh(job)
    return job


NO_WORKER = "Analiza audio nu este configurată: niciun worker de analiză nu s-a conectat încă la server."


def _reported_methods(db: DbSession) -> list[MethodOut]:
    capabilities, _ = queue.known_capabilities(db)
    return [MethodOut.model_validate(m) for m in (capabilities or {}).get("methods", [])]


@router.get("/methods", response_model=list[MethodOut])
def methods(db: DbSession) -> list[MethodOut]:
    """Analysis methods, as the analysis workers reported them."""
    return _reported_methods(db)


@router.get("/capabilities", response_model=CapabilitiesOut)
def capabilities(db: DbSession) -> CapabilitiesOut:
    """Which pipeline stages the analysis workers have installed."""
    report, online = queue.known_capabilities(db)
    if report is None:
        missing = StageOut(available=False, reason=NO_WORKER)
        return CapabilitiesOut(separation=missing, lyrics=missing, lyrics_models=[], languages=list(LANGUAGES), extensions=[],
                               worker_known=False, worker_online=False)
    return CapabilitiesOut(
        separation=StageOut.model_validate(report.get("separation") or {"available": False, "reason": None}),
        lyrics=StageOut.model_validate(report.get("lyrics") or {"available": False, "reason": None}),
        lyrics_models=report.get("lyrics_models", []),
        languages=list(LANGUAGES),
        extensions=report.get("extensions", []),
        worker_known=True,
        worker_online=online,
    )


@router.post("/analyze", response_model=JobOut, status_code=202)
async def analyze(
    db: DbSession,
    user: CurrentUser,
    response: Response,
    file: UploadFile = File(...),
    rights_confirmed: bool = Form(False),
    method: str | None = Form(None, max_length=64),
    lyrics: bool = Form(True),
    lyrics_model: Literal["small", "large-v3-turbo"] = Form("small"),
    language: str | None = Form(None, max_length=8),
    separate: bool = Form(True),
    chord_source: Literal["mix", "instrumental"] = Form("mix"),
    compare: bool = Form(False),
    force: bool = Form(False),
) -> JobOut:
    """Upload an audio file you have the right to process; it is analysed in the background.

    The file is kept under a random name in the server's private audio store until an
    analysis worker has processed it, then deleted. It is never served to anyone but the
    worker. If you already analysed the same recording with the same options, that analysis
    is returned (status 200) unless `force`.
    """
    if not rights_confirmed:
        raise bad_request("rights_not_confirmed", "Confirmă că ai dreptul să încarci și să procesezi această înregistrare.")
    limiter.check(f"audio:{user.id}", 10, 3600)
    if language and language not in LANGUAGES:
        raise bad_request("unknown_language", "Limbă necunoscută.")
    reported = {m.name: m for m in _reported_methods(db)}
    if not reported:
        raise AppError(503, "analyzer_unavailable", NO_WORKER)
    analyzer_name = method or next((m.name for m in reported.values() if m.default), None) or next(iter(reported))
    chosen = reported.get(analyzer_name)
    if chosen is None:
        raise bad_request("unknown_method", "Metodă de analiză necunoscută.")
    if not chosen.available:
        raise AppError(503, "analyzer_unavailable", chosen.unavailable_reason or "Analiza audio nu este disponibilă.")
    options = PipelineOptions(
        separate=separate, lyrics=lyrics, lyrics_model=lyrics_model, language=language or None, chord_source=chord_source, compare=compare
    )

    settings = get_settings()
    head = await file.read(64)
    try:
        detected = validate_upload(file.filename or "", head)
    except ValueError as exc:
        raise AppError(415, "unsupported_audio", str(exc)) from exc

    store = get_store()
    audio_key = store.new_key(detected)
    path = store.path_for_writing(audio_key)
    limit = settings.max_upload_mb * 1024 * 1024
    size = len(head)
    digest = hashlib.sha256(head)
    try:
        with path.open("wb") as out:
            out.write(head)
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise AppError(413, "payload_too_large", f"Fișierul depășește limita de {settings.max_upload_mb} MB.")
                digest.update(chunk)
                out.write(chunk)
        key = queue.cache_key(digest.hexdigest(), analyzer_name, options, settings.max_analysis_seconds)
        existing = None if force else queue.find_reusable(db, user.id, key)
        if existing is not None:
            store.delete(audio_key)
            response.status_code = 200
            return _job_out(db, existing, reused=True)
        if queue.pending_count(db, user.id) >= settings.max_pending_jobs_per_user:
            raise AppError(
                429, "too_many_pending",
                f"Ai deja {settings.max_pending_jobs_per_user} analize în așteptare. Așteaptă să se termine sau anulează una.",
            )
        job = AnalysisJob(
            id=str(uuid.uuid4()),
            user_id=user.id,
            display_filename=safe_display_name(file.filename or "audio"),
            method=analyzer_name,
            cache_key=key,
            audio_key=audio_key,
            options_json=json.dumps({"options": asdict(options), "max_seconds": settings.max_analysis_seconds}),
        )
        db.add(job)
        db.commit()
    except BaseException:
        store.delete(audio_key)
        raise
    return _job_out(db, job)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: DbSession, user: CurrentUser) -> JobOut:
    return _job_out(db, _own_job(db, job_id, user))


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: str, db: DbSession, user: CurrentUser) -> JobOut:
    """Stop a queued or running analysis. Its audio is deleted; a worker running it stops."""
    job = _own_job(db, job_id, user)
    queue.cancel(db, job)
    return _job_out(db, job)


@router.get("/jobs", response_model=list[JobSummaryOut])
def list_jobs(db: DbSession, user: CurrentUser) -> list[JobSummaryOut]:
    rows = db.execute(
        select(AnalysisJob.id, AnalysisJob.status, AnalysisJob.stage, AnalysisJob.display_filename, AnalysisJob.created_at)
        .where(AnalysisJob.user_id == user.id)
        .order_by(AnalysisJob.created_at.desc())
        .limit(20)
    )
    return [JobSummaryOut.model_validate(row._mapping) for row in rows]


@router.post("/sheet", response_model=SheetResponse)
def sheet(payload: SheetRequest, _: CurrentUser) -> SheetResponse:
    """Place timed chords above timed lyrics (both possibly edited) as ChordCraft sheet text."""
    text = build_sheet(
        [EstimatedChord(e.chord, e.start, e.end, None, bar=e.bar) for e in payload.events],
        [LyricLine(line.text, line.start, line.end, [LyricWord(w.text, w.start, w.end) for w in line.words]) for line in payload.lines],
    )
    return SheetResponse(text=text, view=build_sheet_view(text, payload.semitones, payload.spelling, payload.naming, payload.key))
