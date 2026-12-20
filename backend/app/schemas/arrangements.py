from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.music.theory import NO_CHORD_LABELS, ChordParseError, parse_chord, parse_key
from app.schemas.common import ArrangementType, Difficulty, ORMModel, StrictInput
from app.schemas.music import SheetView
from app.schemas.songs import SongCreate
from app.schemas.users import PublicUser

TUNING_PATTERN = r"^([A-G][#b]?\s){5}[A-G][#b]?$"


def validate_chord_label(value: str) -> str:
    if value in NO_CHORD_LABELS:
        return value
    try:
        parse_chord(value)
    except ChordParseError as exc:
        raise ValueError(f"Acord nesuportat „{value}”: {exc.reason}") from exc
    return value


class ChordEventInput(StrictInput):
    chord_name: str = Field(min_length=1, max_length=32)
    start_time_seconds: float | None = Field(default=None, ge=0, le=36_000)
    duration_seconds: float | None = Field(default=None, gt=0, le=3_600)
    section_title: str | None = Field(default=None, max_length=80)

    @field_validator("chord_name")
    @classmethod
    def _chord(cls, value: str) -> str:
        return validate_chord_label(value)


class ChordEventUpdate(StrictInput):
    chord_name: str | None = Field(default=None, min_length=1, max_length=32)
    start_time_seconds: float | None = Field(default=None, ge=0, le=36_000)
    duration_seconds: float | None = Field(default=None, gt=0, le=3_600)
    section_title: str | None = Field(default=None, max_length=80)
    event_order: int | None = Field(default=None, ge=0)
    clear_timing: bool = False

    @field_validator("chord_name")
    @classmethod
    def _chord(cls, value: str | None) -> str | None:
        return None if value is None else validate_chord_label(value)


class ChordEventOut(ORMModel):
    id: int
    chord_name: str
    start_time_seconds: float | None
    duration_seconds: float | None
    event_order: int
    confidence_score: float | None
    source_type: str
    section_title: str | None


class ArrangementContent(StrictInput):
    """Editable content shared by create, update and proposal payloads.

    Whitespace stripping is disabled: tablature indentation and blank lines are content.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    title: str = Field(min_length=1, max_length=200)
    arrangement_type: ArrangementType
    original_key: str | None = Field(default=None, max_length=8)
    tempo_bpm: float | None = Field(default=None, ge=20, le=320)
    tuning: str = Field(default="E A D G B E", pattern=TUNING_PATTERN)
    capo_fret: int = Field(default=0, ge=0, le=12)
    difficulty: Difficulty
    tablature_content: str = Field(default="", max_length=100_000)
    chord_events: list[ChordEventInput] = Field(default_factory=list, max_length=2_000)

    @field_validator("title", "tuning", "change_summary", check_fields=False)
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Câmpul nu poate fi gol.")
        return value

    @field_validator("original_key")
    @classmethod
    def _key(cls, value: str | None) -> str | None:
        value = value.strip() if value else value
        if not value:
            return None
        try:
            parse_key(value)
        except ChordParseError as exc:
            raise ValueError("Tonalitate invalidă (exemple: C, Am, F#m, Bb).") from exc
        return value

    @field_validator("tablature_content")
    @classmethod
    def _content(cls, value: str) -> str:
        # Normalize line endings only; all other whitespace is preserved exactly.
        return value.replace("\r\n", "\n").replace("\r", "\n")


class ArrangementCreate(ArrangementContent):
    song_id: int | None = None
    new_song: SongCreate | None = None
    status: Literal["draft", "published"] = "draft"
    lyrics_rights_confirmed: bool = False
    analysis_job_id: str | None = Field(default=None, max_length=36)

    @model_validator(mode="after")
    def _check(self) -> ArrangementCreate:
        if (self.song_id is None) == (self.new_song is None):
            raise ValueError("Alege o melodie existentă sau creează una nouă (exact una dintre opțiuni).")
        return self


class ArrangementUpdate(ArrangementContent):
    expected_version: int = Field(ge=1, description="Versiunea pe care se bazează modificarea")
    change_summary: str = Field(default="Actualizare", min_length=1, max_length=300)
    status: Literal["draft", "published"] | None = None
    lyrics_rights_confirmed: bool | None = None


class ProposalCreate(ArrangementContent):
    base_version: int = Field(ge=1)
    change_summary: str = Field(min_length=3, max_length=300)


class ContributorOut(ORMModel):
    id: int
    username: str
    display_name: str | None


class SectionOut(ORMModel):
    id: int
    title: str
    section_order: int
    start_line: int
    line_count: int


class ArrangementSummary(BaseModel):
    id: int
    song_id: int
    song_title: str
    song_artist: str
    title: str
    arrangement_type: str
    original_key: str | None
    capo_fret: int
    tuning: str
    difficulty: str
    status: str
    validation_status: str
    source_type: str
    contributor: ContributorOut
    version: int
    view_count: int
    rating_average: float | None
    rating_count: int
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class ArrangementDetail(ArrangementSummary):
    tempo_bpm: float | None
    tablature_content: str
    lyrics_rights_confirmed: bool
    analysis_method: str | None
    analysis_version: str | None
    sections: list[SectionOut]
    chord_events: list[ChordEventOut]
    pending_proposals: int
    pending_corrections: int
    my_rating: int | None
    view: SheetView
    event_display: list[str]
    event_chords: list[str]


class RevisionOut(BaseModel):
    id: int
    revision_number: int
    change_summary: str
    user: PublicUser | None
    created_at: datetime
    snapshot: dict


class ProposalOut(BaseModel):
    id: int
    arrangement_id: int
    base_version: int
    change_summary: str
    status: str
    user: ContributorOut
    created_at: datetime
    reviewed_at: datetime | None
    snapshot: dict


class RatingInput(StrictInput):
    value: int = Field(ge=1, le=5)


class ReportInput(StrictInput):
    reason: Literal["copyright", "abuse", "incorrect", "other"]
    details: str | None = Field(default=None, max_length=1000)


class ReportOut(ORMModel):
    id: int
    arrangement_id: int
    reason: str
    details: str | None
    status: str
    created_at: datetime


class ValidationInput(StrictInput):
    validation_status: Literal["unreviewed", "community_verified", "disputed"]


class CorrectionCreate(StrictInput):
    chord_event_id: int
    proposed_chord: str = Field(min_length=1, max_length=32)
    comment: str | None = Field(default=None, max_length=500)

    @field_validator("proposed_chord")
    @classmethod
    def _chord(cls, value: str) -> str:
        return validate_chord_label(value)


class CorrectionOut(BaseModel):
    id: int
    chord_event_id: int
    arrangement_id: int
    original_chord: str
    proposed_chord: str
    comment: str | None
    review_status: str
    user: ContributorOut
    created_at: datetime


class ReviewDecision(StrictInput):
    decision: Literal["accept", "reject"]
