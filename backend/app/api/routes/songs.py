from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession, OptionalUser
from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.ratelimit import rate_limit
from app.db.models import Arrangement, MediaReference
from app.schemas.arrangements import ArrangementSummary
from app.schemas.common import ArrangementType, Difficulty, Message, Page
from app.schemas.songs import MediaCreate, MediaOut, SongCreate, SongDetail, SongSummary, SongUpdate
from app.services import arrangements as arrangement_service
from app.services import songs as song_service
from app.services.text import normalize
from app.services.youtube import YouTubeApiError, YouTubeNotConfigured, fetch_oembed, fetch_video_metadata, parse_video_id

router = APIRouter(prefix="/api", tags=["songs"])


@router.get("/songs", response_model=Page[SongSummary])
def list_songs(
    db: DbSession,
    q: str | None = Query(None, max_length=200, description="Titlu sau artist"),
    title: str | None = Query(None, max_length=200),
    artist: str | None = Query(None, max_length=200),
    chord: str | None = Query(None, max_length=24, description="Melodii care conțin acest acord"),
    key: str | None = Query(None, max_length=8),
    difficulty: Difficulty | None = None,
    arrangement_type: ArrangementType | None = None,
    sort: Literal["relevance", "newest", "popular", "title"] = "relevance",
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=50),
) -> Page[SongSummary]:
    search = song_service.SongSearch(q, title, artist, chord, key, difficulty, arrangement_type, sort, page, page_size)
    songs, total = song_service.search_songs(db, search)
    return Page(
        items=song_service.song_summaries(db, songs),
        total=total,
        page=page,
        page_size=page_size,
        pages=song_service.pages(total, page_size),
    )


@router.get("/songs/check", response_model=SongSummary | None)
def check_song(db: DbSession, title: str = Query(..., max_length=200), artist: str = Query(..., max_length=200)) -> SongSummary | None:
    """Find an existing song by normalized title and artist (used to avoid duplicates)."""
    song = song_service.find_song(db, title, artist)
    return song_service.song_summaries(db, [song])[0] if song else None


@router.get("/songs/{song_id}", response_model=SongDetail)
def get_song(song_id: int, db: DbSession) -> SongDetail:
    return song_service.song_detail(db, song_service.get_song(db, song_id))


@router.post("/songs", response_model=SongDetail, status_code=201, dependencies=[Depends(rate_limit("songs", 30, 600))])
def create_song(payload: SongCreate, db: DbSession, user: CurrentUser) -> SongDetail:
    song = song_service.create_song(db, payload.title, payload.artist, user)
    db.commit()
    return song_service.song_detail(db, song)


@router.patch("/songs/{song_id}", response_model=SongDetail)
def update_song(song_id: int, payload: SongUpdate, db: DbSession, user: CurrentUser) -> SongDetail:
    song = song_service.get_song(db, song_id)
    if song.created_by_id != user.id and user.role != "moderator":
        raise forbidden("Doar cine a adăugat melodia sau un moderator o poate redenumi.")
    title = payload.title or song.title
    artist = payload.artist or song.artist
    other = song_service.find_song(db, title, artist)
    if other is not None and other.id != song.id:
        raise conflict("duplicate_song", "Există deja o melodie cu acest titlu și artist.", {"song_id": other.id})
    song.title, song.artist = title, artist
    song.normalized_title, song.normalized_artist = normalize(title), normalize(artist)
    db.commit()
    return song_service.song_detail(db, song)


@router.get("/songs/{song_id}/arrangements", response_model=list[ArrangementSummary])
def song_arrangements(song_id: int, db: DbSession, user: OptionalUser) -> list[ArrangementSummary]:
    song_service.get_song(db, song_id)
    query = select(Arrangement).where(Arrangement.song_id == song_id)
    items = [a for a in db.scalars(query.order_by(Arrangement.created_at)) if arrangement_service.can_view(a, user)]
    return arrangement_service.summaries(db, items)


@router.post("/songs/{song_id}/media", response_model=MediaOut, status_code=201, dependencies=[Depends(rate_limit("media", 30, 600))])
def add_media(song_id: int, payload: MediaCreate, db: DbSession, user: CurrentUser) -> MediaReference:
    """Associate a YouTube video with a song. Title and channel are stored when YouTube provides them."""
    song = song_service.get_song(db, song_id)
    video_id = parse_video_id(payload.url)
    if video_id is None:
        raise AppError(422, "invalid_youtube_url", "Link YouTube invalid. Exemple: youtube.com/watch?v=…, youtu.be/…")
    media = MediaReference(song_id=song.id, provider="youtube", external_id=video_id, added_by_id=user.id)
    try:
        metadata = fetch_video_metadata(video_id)
        if metadata is None:
            raise AppError(404, "video_not_found", "Videoclipul nu a fost găsit pe YouTube.")
        if not metadata.embeddable:
            raise AppError(422, "video_not_embeddable", "Proprietarul videoclipului nu permite redarea încorporată.")
        media.title, media.channel = metadata.title[:300], metadata.channel[:200]
    except YouTubeNotConfigured:
        try:
            basic = fetch_oembed(video_id)
        except YouTubeApiError:
            basic = None
        if basic is not None:
            media.title, media.channel = basic.title[:300], basic.channel[:200]
    except YouTubeApiError:
        pass  # metadata is optional; the embed still works
    db.add(media)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("duplicate_media", "Acest videoclip este deja asociat melodiei.") from exc
    return media


@router.delete("/media/{media_id}", response_model=Message)
def delete_media(media_id: int, db: DbSession, user: CurrentUser) -> Message:
    media = db.get(MediaReference, media_id)
    if media is None:
        raise not_found("Videoclipul")
    if media.added_by_id != user.id and user.role != "moderator":
        raise forbidden()
    db.delete(media)
    db.commit()
    return Message(message="Videoclip eliminat.")
