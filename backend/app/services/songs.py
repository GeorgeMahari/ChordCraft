"""Song catalog queries: search, filtering, sorting and summaries."""

from __future__ import annotations

import math
from dataclasses import dataclass

from sqlalchemy import Select, and_, case, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import bad_request, conflict, not_found
from app.db.models import Arrangement, MediaReference, Song, User
from app.music.theory import FLAT_NAMES, SHARP_NAMES, ChordParseError, canonical_token, parse_key
from app.schemas.songs import MediaOut, SongDetail, SongSummary
from app.services.text import like_escape, normalize


@dataclass
class SongSearch:
    q: str | None = None
    title: str | None = None
    artist: str | None = None
    chord: str | None = None
    key: str | None = None
    difficulty: str | None = None
    arrangement_type: str | None = None
    sort: str = "relevance"
    page: int = 1
    page_size: int = 20


def _published_filter(search: SongSearch) -> list:  # type: ignore[type-arg]
    """Conditions an arrangement must satisfy to make its song match."""
    conditions = [Arrangement.song_id == Song.id, Arrangement.status == "published"]
    if search.difficulty:
        conditions.append(Arrangement.difficulty == search.difficulty)
    if search.arrangement_type:
        conditions.append(Arrangement.arrangement_type == search.arrangement_type)
    if search.chord:
        token = canonical_token(search.chord)
        conditions.append(Arrangement.chord_index.like(f"% {like_escape(token)} %", escape="\\"))
    if search.key:
        key = parse_key(search.key)
        # Keys are compared by pitch class so "A#m" finds "Bbm".
        conditions.append(Arrangement.original_key.in_(_key_spellings(key.tonic, key.minor)))
    return conditions


def _key_spellings(tonic: int, minor: bool) -> list[str]:
    suffix = "m" if minor else ""
    return sorted({SHARP_NAMES[tonic] + suffix, FLAT_NAMES[tonic] + suffix})


def search_songs(db: Session, search: SongSearch) -> tuple[list[Song], int]:
    """Return songs with at least one published arrangement matching the filters."""
    try:
        arrangement_match = exists().where(and_(*_published_filter(search)))
    except ChordParseError as exc:
        raise bad_request("invalid_filter", f"Filtru invalid: {exc.reason} ({exc.label}).") from exc
    query: Select = select(Song).where(arrangement_match)  # type: ignore[type-arg]

    q = normalize(search.q) if search.q else ""
    if q:
        pattern = f"%{like_escape(q)}%"
        query = query.where(
            or_(Song.normalized_title.like(pattern, escape="\\"), Song.normalized_artist.like(pattern, escape="\\"))
        )
    if search.title:
        query = query.where(Song.normalized_title.like(f"%{like_escape(normalize(search.title))}%", escape="\\"))
    if search.artist:
        query = query.where(Song.normalized_artist.like(f"%{like_escape(normalize(search.artist))}%", escape="\\"))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    views = (
        select(func.coalesce(func.sum(Arrangement.view_count), 0))
        .where(Arrangement.song_id == Song.id, Arrangement.status == "published")
        .scalar_subquery()
    )
    if search.sort == "newest":
        query = query.order_by(Song.created_at.desc(), Song.id.desc())
    elif search.sort == "popular":
        query = query.order_by(views.desc(), Song.title)
    elif search.sort == "title":
        query = query.order_by(Song.normalized_title, Song.id)
    elif q:
        rank = case(
            (Song.normalized_title == q, 0),
            (Song.normalized_title.like(f"{like_escape(q)}%", escape="\\"), 1),
            (Song.normalized_artist.like(f"{like_escape(q)}%", escape="\\"), 2),
            else_=3,
        )
        query = query.order_by(rank, views.desc(), Song.normalized_title)
    else:
        query = query.order_by(views.desc(), Song.created_at.desc())

    offset = (search.page - 1) * search.page_size
    songs = list(db.scalars(query.offset(offset).limit(search.page_size)))
    return songs, total


def pages(total: int, page_size: int) -> int:
    return max(1, math.ceil(total / page_size))


def song_summaries(db: Session, songs: list[Song]) -> list[SongSummary]:
    if not songs:
        return []
    ids = [s.id for s in songs]
    arrangements = db.scalars(
        select(Arrangement).where(Arrangement.song_id.in_(ids), Arrangement.status == "published")
    ).all()
    video_song_ids = set(db.scalars(select(MediaReference.song_id).where(MediaReference.song_id.in_(ids))))
    by_song: dict[int, list[Arrangement]] = {i: [] for i in ids}
    for arrangement in arrangements:
        by_song[arrangement.song_id].append(arrangement)
    result = []
    for song in songs:
        items = by_song[song.id]
        result.append(
            SongSummary(
                id=song.id,
                title=song.title,
                artist=song.artist,
                is_demo=song.is_demo,
                created_at=song.created_at,
                updated_at=song.updated_at,
                arrangement_count=len(items),
                keys=sorted({a.original_key for a in items if a.original_key}),
                difficulties=sorted({a.difficulty for a in items}),
                arrangement_types=sorted({a.arrangement_type for a in items}),
                total_views=sum(a.view_count for a in items),
                has_video=song.id in video_song_ids,
            )
        )
    return result


def song_detail(db: Session, song: Song) -> SongDetail:
    summary = song_summaries(db, [song])[0]
    return SongDetail(
        **summary.model_dump(),
        created_by_id=song.created_by_id,
        media=[MediaOut.model_validate(m) for m in sorted(song.media, key=lambda m: m.created_at)],
    )


def get_song(db: Session, song_id: int) -> Song:
    song = db.get(Song, song_id)
    if song is None:
        raise not_found("Melodia")
    return song


def find_song(db: Session, title: str, artist: str) -> Song | None:
    return db.scalar(
        select(Song).where(Song.normalized_title == normalize(title), Song.normalized_artist == normalize(artist))
    )


def create_song(db: Session, title: str, artist: str, user: User | None, *, reuse_existing: bool = False) -> Song:
    """Create a song, preventing duplicate logical songs (same normalized title + artist)."""
    if not normalize(title) or not normalize(artist):
        raise bad_request("invalid_song", "Titlul și artistul trebuie să conțină litere sau cifre.")
    existing = find_song(db, title, artist)
    if existing is not None:
        if reuse_existing:
            return existing
        raise conflict("duplicate_song", "Această melodie există deja în catalog.", {"song_id": existing.id})
    song = Song(
        title=title.strip(),
        artist=artist.strip(),
        normalized_title=normalize(title),
        normalized_artist=normalize(artist),
        created_by_id=user.id if user else None,
    )
    db.add(song)
    db.flush()
    return song
