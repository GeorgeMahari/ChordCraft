"""Favorites, user profiles, personal data export and the home feed."""

from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession
from app.core.errors import conflict, not_found
from app.db.models import Arrangement, Correction, Favorite, Proposal, Rating, Revision, Song, User
from app.schemas.arrangements import ArrangementSummary
from app.schemas.common import Message, StrictInput
from app.schemas.songs import SongSummary
from app.schemas.users import PrivateUser, ProfileUpdate, PublicUser
from app.services import arrangements as svc
from app.services import songs as song_service

router = APIRouter(prefix="/api", tags=["community"])


# ----------------------------------------------------------------------------- favorites


class FavoriteCreate(StrictInput):
    song_id: int | None = None
    arrangement_id: int | None = None

    @model_validator(mode="after")
    def _one(self) -> FavoriteCreate:
        if (self.song_id is None) == (self.arrangement_id is None):
            raise ValueError("Specifică fie song_id, fie arrangement_id.")
        return self


class FavoriteOut(BaseModel):
    id: int
    created_at: datetime
    song: SongSummary | None
    arrangement: ArrangementSummary | None


@router.get("/favorites", response_model=list[FavoriteOut])
def list_favorites(db: DbSession, user: CurrentUser) -> list[FavoriteOut]:
    favorites = list(db.scalars(select(Favorite).where(Favorite.user_id == user.id).order_by(Favorite.created_at.desc())))
    result = []
    for favorite in favorites:
        song = arrangement = None
        if favorite.song_id:
            found = db.get(Song, favorite.song_id)
            song = song_service.song_summaries(db, [found])[0] if found else None
        if favorite.arrangement_id:
            found_arr = db.get(Arrangement, favorite.arrangement_id)
            if found_arr and svc.can_view(found_arr, user):
                arrangement = svc.summaries(db, [found_arr])[0]
        if song or arrangement:
            result.append(FavoriteOut(id=favorite.id, created_at=favorite.created_at, song=song, arrangement=arrangement))
    return result


@router.post("/favorites", response_model=FavoriteOut, status_code=201)
def add_favorite(payload: FavoriteCreate, db: DbSession, user: CurrentUser) -> FavoriteOut:
    song = arrangement = None
    if payload.song_id is not None:
        song = song_service.song_summaries(db, [song_service.get_song(db, payload.song_id)])[0]
    else:
        assert payload.arrangement_id is not None
        arrangement = svc.summaries(db, [svc.get_visible_arrangement(db, payload.arrangement_id, user)])[0]
    favorite = Favorite(user_id=user.id, song_id=payload.song_id, arrangement_id=payload.arrangement_id)
    db.add(favorite)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("duplicate_favorite", "Este deja la favorite.") from exc
    return FavoriteOut(id=favorite.id, created_at=favorite.created_at, song=song, arrangement=arrangement)


@router.delete("/favorites/{favorite_id}", response_model=Message)
def delete_favorite(favorite_id: int, db: DbSession, user: CurrentUser) -> Message:
    favorite = db.get(Favorite, favorite_id)
    if favorite is None or favorite.user_id != user.id:
        raise not_found("Favoritul")
    db.delete(favorite)
    db.commit()
    return Message(message="Eliminat de la favorite.")


# ----------------------------------------------------------------------------- users


class ActivityItem(BaseModel):
    kind: str  # revision | proposal | correction
    arrangement_id: int
    song_id: int
    arrangement_title: str
    song_title: str
    summary: str
    status: str | None
    created_at: datetime


class ProfileOut(BaseModel):
    user: PublicUser
    arrangements: list[ArrangementSummary]
    stats: dict[str, int]


@router.patch("/users/me", response_model=PrivateUser)
def update_profile(payload: ProfileUpdate, db: DbSession, user: CurrentUser) -> User:
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, value or None)
    db.commit()
    return user


@router.get("/users/me/arrangements", response_model=list[ArrangementSummary])
def my_arrangements(db: DbSession, user: CurrentUser, order: str = "updated") -> list[ArrangementSummary]:
    column = Arrangement.updated_at if order == "updated" else Arrangement.created_at
    items = list(db.scalars(select(Arrangement).where(Arrangement.contributor_id == user.id).order_by(column.desc())))
    return svc.summaries(db, items)


@router.get("/users/me/activity", response_model=list[ActivityItem])
def my_activity(db: DbSession, user: CurrentUser, limit: int = 50) -> list[ActivityItem]:
    limit = max(1, min(limit, 200))
    items: list[ActivityItem] = []
    for revision in db.scalars(select(Revision).where(Revision.user_id == user.id).order_by(Revision.created_at.desc()).limit(limit)):
        arr = revision.arrangement
        items.append(ActivityItem(kind="revision", arrangement_id=arr.id, song_id=arr.song_id, arrangement_title=arr.title, song_title=arr.song.title,
                                  summary=f"v{revision.revision_number}: {revision.change_summary}", status=None, created_at=revision.created_at))
    for proposal in db.scalars(select(Proposal).where(Proposal.user_id == user.id).order_by(Proposal.created_at.desc()).limit(limit)):
        arr = db.get(Arrangement, proposal.arrangement_id)
        if arr:
            items.append(ActivityItem(kind="proposal", arrangement_id=arr.id, song_id=arr.song_id, arrangement_title=arr.title, song_title=arr.song.title,
                                      summary=proposal.change_summary, status=proposal.status, created_at=proposal.created_at))
    for correction in db.scalars(select(Correction).where(Correction.user_id == user.id).order_by(Correction.created_at.desc()).limit(limit)):
        arr = db.get(Arrangement, correction.arrangement_id)
        if arr:
            items.append(ActivityItem(kind="correction", arrangement_id=arr.id, song_id=arr.song_id, arrangement_title=arr.title, song_title=arr.song.title,
                                      summary=f"{correction.original_chord} → {correction.proposed_chord}", status=correction.review_status,
                                      created_at=correction.created_at))
    items.sort(key=lambda i: i.created_at, reverse=True)
    return items[:limit]


@router.get("/users/me/export")
def export_my_data(db: DbSession, user: CurrentUser) -> dict:
    """Download all of the current user's contributions as JSON (no password hash)."""
    arrangements = db.scalars(select(Arrangement).where(Arrangement.contributor_id == user.id)).all()
    favorites = db.scalars(select(Favorite).where(Favorite.user_id == user.id)).all()
    return {
        "user": PrivateUser.model_validate(user).model_dump(mode="json"),
        "arrangements": [
            {
                "id": a.id,
                "song": {"title": a.song.title, "artist": a.song.artist},
                "status": a.status,
                "version": a.version,
                "content": svc.snapshot(a),
                "revisions": [
                    {"number": r.revision_number, "summary": r.change_summary, "created_at": r.created_at.isoformat(), "snapshot": json.loads(r.snapshot_json)}
                    for r in a.revisions
                ],
            }
            for a in arrangements
        ],
        "favorites": [{"song_id": f.song_id, "arrangement_id": f.arrangement_id} for f in favorites],
    }


@router.get("/users/{username}", response_model=ProfileOut)
def public_profile(username: str, db: DbSession) -> ProfileOut:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        raise not_found("Utilizatorul")
    items = list(
        db.scalars(
            select(Arrangement)
            .where(Arrangement.contributor_id == user.id, Arrangement.status == "published")
            .order_by(Arrangement.updated_at.desc())
        )
    )
    accepted = db.scalar(select(func.count(Proposal.id)).where(Proposal.user_id == user.id, Proposal.status == "accepted")) or 0
    ratings = db.scalar(select(func.count(Rating.id)).where(Rating.user_id == user.id)) or 0
    return ProfileOut(
        user=PublicUser.model_validate(user),
        arrangements=svc.summaries(db, items),
        stats={"published": len(items), "accepted_proposals": accepted, "ratings_given": ratings},
    )


# ----------------------------------------------------------------------------- home


class HomeFeed(BaseModel):
    popular: list[SongSummary]
    recent_songs: list[SongSummary]
    recent_arrangements: list[ArrangementSummary]
    beginner_friendly: list[SongSummary]
    total_published: int


@router.get("/home", response_model=HomeFeed)
def home(db: DbSession) -> HomeFeed:
    """Home page data. Popularity uses real local view counts only (empty if nobody viewed anything)."""
    popular, _ = song_service.search_songs(db, song_service.SongSearch(sort="popular", page_size=8))
    popular_summaries = [s for s in song_service.song_summaries(db, popular) if s.total_views > 0]
    recent, _ = song_service.search_songs(db, song_service.SongSearch(sort="newest", page_size=8))
    beginner, _ = song_service.search_songs(db, song_service.SongSearch(difficulty="beginner", sort="popular", page_size=8))
    recent_arrangements = list(
        db.scalars(select(Arrangement).where(Arrangement.status == "published").order_by(Arrangement.created_at.desc()).limit(8))
    )
    total = db.scalar(select(func.count(Arrangement.id)).where(Arrangement.status == "published")) or 0
    return HomeFeed(
        popular=popular_summaries,
        recent_songs=song_service.song_summaries(db, recent),
        recent_arrangements=svc.summaries(db, recent_arrangements),
        beginner_friendly=song_service.song_summaries(db, beginner),
        total_published=total,
    )

