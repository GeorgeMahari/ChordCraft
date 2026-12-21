"""YouTube metadata endpoints and system information."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app import __version__
from app.api.deps import DbSession
from app.audio import queue
from app.core.config import get_settings, load_branding
from app.core.errors import AppError
from app.services.youtube import YouTubeApiError, YouTubeNotConfigured, fetch_oembed, fetch_video_metadata, parse_video_id, search_videos

router = APIRouter(prefix="/api", tags=["system"])
APP_VERSION = __version__


class VideoOut(BaseModel):
    video_id: str
    title: str | None = None
    channel: str | None = None
    thumbnail_url: str | None = None
    duration_iso: str | None = None
    embeddable: bool | None = None
    metadata_available: bool


class ParsedUrl(BaseModel):
    video_id: str | None
    valid: bool


@router.get("/youtube/parse", response_model=ParsedUrl)
def parse_url(url: str = Query(..., max_length=500)) -> ParsedUrl:
    video_id = parse_video_id(url)
    return ParsedUrl(video_id=video_id, valid=video_id is not None)


@router.get("/youtube/videos/{video_id}", response_model=VideoOut)
def video(video_id: str) -> VideoOut:
    """Video metadata via the official Data API, or oEmbed (title, channel, thumbnail) without a key."""
    if parse_video_id(video_id) != video_id:
        raise AppError(422, "invalid_video_id", "ID video YouTube invalid.")
    try:
        meta = fetch_video_metadata(video_id)
    except YouTubeNotConfigured:
        try:
            basic = fetch_oembed(video_id)
        except YouTubeApiError:
            basic = None  # the video can still be played
        if basic is None:
            return VideoOut(video_id=video_id, metadata_available=False)
        return VideoOut(**basic.__dict__, metadata_available=True)
    except YouTubeApiError as exc:
        raise AppError(502, "youtube_error", str(exc)) from exc
    if meta is None:
        raise AppError(404, "video_not_found", "Videoclipul nu a fost găsit.")
    return VideoOut(**meta.__dict__, metadata_available=True)


@router.get("/youtube/search", response_model=list[VideoOut])
def youtube_search(q: str = Query(..., min_length=2, max_length=120)) -> list[VideoOut]:
    try:
        results = search_videos(q)
    except YouTubeNotConfigured as exc:
        raise AppError(503, "youtube_not_configured", "Căutarea YouTube necesită YOUTUBE_API_KEY în fișierul .env. Poți lipi direct un link.") from exc
    except YouTubeApiError as exc:
        raise AppError(502, "youtube_error", str(exc)) from exc
    return [VideoOut(**r.__dict__, metadata_available=True) for r in results]


def _size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    if path.is_dir():
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return 0


@router.get("/system/info")
def system_info(db: DbSession) -> dict:
    settings = get_settings()
    report, worker_online = queue.known_capabilities(db)
    analyzers = [
        {"name": m["name"], "kind": m["kind"], "available": m["available"], "reason": m["unavailable_reason"]}
        for m in (report or {}).get("methods", [])
    ]
    info: dict = {
        "app": load_branding(),
        "version": APP_VERSION,
        "environment": settings.env,
        "youtube_metadata_configured": settings.youtube_configured,
        "analyzers": analyzers,
        "analysis_worker_online": worker_online,
        "max_upload_mb": settings.max_upload_mb,
        "max_analysis_seconds": settings.max_analysis_seconds,
    }
    if settings.expose_system_info and not settings.is_production:
        db_url = settings.sqlalchemy_url
        db_path = Path(db_url.removeprefix("sqlite:///")) if db_url.startswith("sqlite:///") else None
        info["storage"] = {
            "data_dir": str(settings.resolved_data_dir),
            "database": str(db_path) if db_path else "(extern)",
            "database_bytes": _size(db_path) if db_path else None,
            "temp_dir": str(settings.tmp_dir),
            "temp_bytes": _size(settings.tmp_dir),
            "backup_dir": str(settings.backup_dir),
        }
    return info
