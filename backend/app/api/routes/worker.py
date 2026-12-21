"""API for analysis workers (not for browsers).

A worker authenticates with `Authorization: Bearer <token>`. The API server knows only the
token's SHA-256 hash (CHORDCRAFT_WORKER_TOKEN_HASHES), and the worker's name comes from that
configuration, so a worker cannot pretend to be another. Workers only make outgoing HTTPS
requests: a machine behind a home router needs no open port.

    POST /api/worker/register             at start: capabilities; its old jobs are requeued
    POST /api/worker/claim                take the next job (204: nothing to do)
    GET  /api/worker/jobs/{id}/audio      the job's audio (only for the worker holding it)
    POST /api/worker/jobs/{id}/progress   progress + lease renewal (409: stop, job not yours)
    POST /api/worker/jobs/{id}/complete   the result
    POST /api/worker/jobs/{id}/fail       an error, possibly retryable
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import DbSession
from app.audio import queue
from app.audio.store import get_store
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import client_ip, limiter

router = APIRouter(prefix="/api/worker", tags=["worker"], include_in_schema=False)


def worker_name(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() == "bearer" and token:
        digest = hashlib.sha256(token.strip().encode()).hexdigest()
        for known, name in get_settings().worker_tokens.items():
            if hmac.compare_digest(known, digest):
                return name
    limiter.check(f"worker-auth:{client_ip(request)}", 20, 300)
    raise AppError(401, "unauthorized", "Token de worker lipsă sau invalid.")


WorkerName = Annotated[str, Depends(worker_name)]


class RegisterIn(BaseModel):
    version: str = Field(max_length=32)
    capabilities: dict[str, Any]


class RegisterOut(BaseModel):
    worker: str
    lease_seconds: int
    released: int


class ClaimIn(BaseModel):
    methods: list[str] | None = Field(default=None, max_length=50)


class ClaimOut(BaseModel):
    job_id: str
    method: str | None
    options: dict[str, Any]
    audio_extension: str
    attempt: int
    lease_seconds: int


class ProgressIn(BaseModel):
    stage: str = Field(max_length=32)
    progress: float = Field(ge=0, le=1)


class ProgressOut(BaseModel):
    ok: bool = True


class CompleteIn(BaseModel):
    result: dict[str, Any]


class FailIn(BaseModel):
    error: str = Field(max_length=500)
    retry: bool = False


def _lost() -> AppError:
    return AppError(409, "lease_lost", "Jobul nu mai este al acestui worker (anulat, terminat sau preluat de altul).")


@router.post("/register", response_model=RegisterOut)
def register(payload: RegisterIn, db: DbSession, name: WorkerName) -> RegisterOut:
    released = queue.release_worker_jobs(db, name)
    queue.record_worker(db, name, version=payload.version, capabilities=payload.capabilities, current_job_id=None)
    return RegisterOut(worker=name, lease_seconds=get_settings().job_lease_seconds, released=released)


@router.post("/claim", response_model=ClaimOut, responses={204: {"description": "Nicio analiză în așteptare"}})
def claim(payload: ClaimIn, db: DbSession, name: WorkerName) -> Any:
    job = queue.claim(db, name, set(payload.methods) if payload.methods is not None else None)
    queue.record_worker(db, name, current_job_id=job.id if job else None)
    if job is None:
        return Response(status_code=204)
    return ClaimOut(
        job_id=job.id, method=job.method, options=json.loads(job.options_json or "{}"),
        audio_extension=(job.audio_key or ".").rsplit(".", 1)[-1], attempt=job.attempts, lease_seconds=get_settings().job_lease_seconds,
    )


@router.get("/jobs/{job_id}/audio")
def audio(job_id: str, db: DbSession, name: WorkerName) -> FileResponse:
    try:
        job = queue.held_job(db, job_id, name)
    except queue.LeaseLost:
        raise _lost() from None
    path = get_store().path(job.audio_key) if job.audio_key else None
    if path is None:
        raise AppError(410, "audio_missing", "Înregistrarea nu mai există pe server.")
    return FileResponse(path, media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@router.post("/jobs/{job_id}/progress", response_model=ProgressOut)
def progress(job_id: str, payload: ProgressIn, db: DbSession, name: WorkerName) -> ProgressOut:
    try:
        queue.renew(db, job_id, name, payload.stage, payload.progress)
    except queue.LeaseLost:
        raise _lost() from None
    queue.record_worker(db, name, current_job_id=job_id)
    return ProgressOut()


@router.post("/jobs/{job_id}/complete", response_model=ProgressOut)
def complete(job_id: str, payload: CompleteIn, db: DbSession, name: WorkerName) -> ProgressOut:
    if not isinstance(payload.result.get("events"), list) or not isinstance(payload.result.get("method"), dict):
        raise AppError(422, "invalid_result", "Rezultatul analizei nu are forma așteptată.")
    try:
        queue.complete(db, job_id, name, payload.result)
    except queue.LeaseLost:
        raise _lost() from None
    queue.record_worker(db, name, current_job_id=None)
    return ProgressOut()


@router.post("/jobs/{job_id}/fail", response_model=ProgressOut)
def fail(job_id: str, payload: FailIn, db: DbSession, name: WorkerName) -> ProgressOut:
    try:
        queue.fail(db, job_id, name, payload.error, payload.retry)
    except queue.LeaseLost:
        raise _lost() from None
    queue.record_worker(db, name, current_job_id=None)
    return ProgressOut()
