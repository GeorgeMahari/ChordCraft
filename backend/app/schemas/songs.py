from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel, StrictInput


class SongCreate(StrictInput):
    title: str = Field(min_length=1, max_length=200)
    artist: str = Field(min_length=1, max_length=200)


class SongUpdate(StrictInput):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    artist: str | None = Field(default=None, min_length=1, max_length=200)


class MediaCreate(StrictInput):
    url: str = Field(min_length=5, max_length=500)


class MediaOut(ORMModel):
    id: int
    provider: str
    external_id: str
    title: str | None
    channel: str | None
    added_by_id: int | None
    created_at: datetime


class SongSummary(BaseModel):
    id: int
    title: str
    artist: str
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    arrangement_count: int
    keys: list[str]
    difficulties: list[str]
    arrangement_types: list[str]
    total_views: int
    has_video: bool


class SongDetail(SongSummary):
    created_by_id: int | None
    media: list[MediaOut]
