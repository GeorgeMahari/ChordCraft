"""SQLAlchemy ORM models.

Design notes:
- A Song is a single logical work; multiple Arrangements (by different users) hang off it.
- Arrangement content is a monospaced text sheet. Sections are derived from `[Header]`
  lines on every save, so the text is the single source of truth for layout.
- ChordEvents form the (optionally timed) chord timeline used by the player.
- Revisions store full JSON snapshots, so any version can be inspected or restored.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(64))
    bio: Mapped[str | None] = mapped_column(String(500))
    role: Mapped[str] = mapped_column(String(16), default="user", nullable=False)

    __table_args__ = (CheckConstraint("role IN ('user', 'moderator')", name="ck_users_role"),)


class AuthSession(TimestampMixin, Base):
    """Server-side session. Only a SHA-256 hash of the cookie token is stored."""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)

    user: Mapped[User] = relationship()


class Song(TimestampMixin, Base):
    __tablename__ = "songs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    artist: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_title: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    normalized_artist: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    arrangements: Mapped[list[Arrangement]] = relationship(back_populates="song", cascade="all, delete-orphan")
    media: Mapped[list[MediaReference]] = relationship(back_populates="song", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("normalized_title", "normalized_artist", name="uq_songs_identity"),)


class MediaReference(TimestampMixin, Base):
    """External media (currently YouTube videos) linked to a song."""

    __tablename__ = "media_references"

    id: Mapped[int] = mapped_column(primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str | None] = mapped_column(String(300))
    channel: Mapped[str | None] = mapped_column(String(200))
    added_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    song: Mapped[Song] = relationship(back_populates="media")

    __table_args__ = (
        UniqueConstraint("song_id", "provider", "external_id", name="uq_media_song_external"),
        CheckConstraint("provider IN ('youtube')", name="ck_media_provider"),
    )


class Arrangement(TimestampMixin, Base):
    __tablename__ = "arrangements"

    id: Mapped[int] = mapped_column(primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    contributor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    arrangement_type: Mapped[str] = mapped_column(String(24), nullable=False)
    original_key: Mapped[str | None] = mapped_column(String(8))
    tempo_bpm: Mapped[float | None] = mapped_column(Float)
    tuning: Mapped[str] = mapped_column(String(64), default="E A D G B E", nullable=False)
    capo_fret: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    tablature_content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    lyrics_rights_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    validation_status: Mapped[str] = mapped_column(String(24), default="unreviewed", nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), default="user", nullable=False)
    analysis_method: Mapped[str | None] = mapped_column(String(64))
    analysis_version: Mapped[str | None] = mapped_column(String(32))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Canonical chord tokens (" 9:m 5: 0: 7: ") used for search-by-chord independent of spelling.
    chord_index: Mapped[str] = mapped_column(Text, default="", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    song: Mapped[Song] = relationship(back_populates="arrangements")
    contributor: Mapped[User] = relationship()
    sections: Mapped[list[SongSection]] = relationship(
        back_populates="arrangement", cascade="all, delete-orphan", order_by="SongSection.section_order"
    )
    chord_events: Mapped[list[ChordEvent]] = relationship(
        back_populates="arrangement", cascade="all, delete-orphan", order_by="ChordEvent.event_order"
    )
    revisions: Mapped[list[Revision]] = relationship(
        back_populates="arrangement", cascade="all, delete-orphan", order_by="Revision.revision_number"
    )

    __table_args__ = (
        UniqueConstraint("song_id", "contributor_id", "content_hash", name="uq_arrangement_duplicate"),
        CheckConstraint("capo_fret >= 0 AND capo_fret <= 12", name="ck_arrangement_capo"),
        CheckConstraint("status IN ('draft', 'published')", name="ck_arrangement_status"),
        CheckConstraint(
            "validation_status IN ('unreviewed', 'community_verified', 'disputed')",
            name="ck_arrangement_validation",
        ),
        CheckConstraint(
            "source_type IN ('user', 'analysis_baseline', 'analysis_model')", name="ck_arrangement_source"
        ),
        CheckConstraint("difficulty IN ('beginner', 'intermediate', 'advanced')", name="ck_arrangement_difficulty"),
        Index("ix_arrangements_status_created", "status", "created_at"),
    )


class SongSection(Base):
    __tablename__ = "song_sections"

    id: Mapped[int] = mapped_column(primary_key=True)
    arrangement_id: Mapped[int] = mapped_column(ForeignKey("arrangements.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    section_order: Mapped[int] = mapped_column(Integer, nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    line_count: Mapped[int] = mapped_column(Integer, nullable=False)

    arrangement: Mapped[Arrangement] = relationship(back_populates="sections")


class ChordEvent(TimestampMixin, Base):
    __tablename__ = "chord_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    arrangement_id: Mapped[int] = mapped_column(ForeignKey("arrangements.id", ondelete="CASCADE"), index=True)
    section_title: Mapped[str | None] = mapped_column(String(80))
    chord_name: Mapped[str] = mapped_column(String(32), nullable=False)
    start_time_seconds: Mapped[float | None] = mapped_column(Float)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    event_order: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence_score: Mapped[float | None] = mapped_column(Float)
    source_type: Mapped[str] = mapped_column(String(24), default="manual", nullable=False)

    arrangement: Mapped[Arrangement] = relationship(back_populates="chord_events")

    __table_args__ = (
        CheckConstraint(
            "source_type IN ('manual', 'analysis_baseline', 'analysis_model', 'corrected')",
            name="ck_chord_event_source",
        ),
        CheckConstraint("start_time_seconds IS NULL OR start_time_seconds >= 0", name="ck_chord_event_start"),
    )


class Revision(TimestampMixin, Base):
    __tablename__ = "revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    arrangement_id: Mapped[int] = mapped_column(ForeignKey("arrangements.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    change_summary: Mapped[str] = mapped_column(String(300), nullable=False)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)

    arrangement: Mapped[Arrangement] = relationship(back_populates="revisions")
    user: Mapped[User | None] = relationship()

    __table_args__ = (UniqueConstraint("arrangement_id", "revision_number", name="uq_revision_number"),)


class Proposal(TimestampMixin, Base):
    """An improvement submitted by someone who does not own the arrangement."""

    __tablename__ = "proposals"

    id: Mapped[int] = mapped_column(primary_key=True)
    arrangement_id: Mapped[int] = mapped_column(ForeignKey("arrangements.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    base_version: Mapped[int] = mapped_column(Integer, nullable=False)
    change_summary: Mapped[str] = mapped_column(String(300), nullable=False)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(foreign_keys=[user_id])

    __table_args__ = (
        CheckConstraint("status IN ('pending', 'accepted', 'rejected')", name="ck_proposal_status"),
        UniqueConstraint("arrangement_id", "user_id", "content_hash", name="uq_proposal_duplicate"),
    )


class Favorite(TimestampMixin, Base):
    __tablename__ = "favorites"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    song_id: Mapped[int | None] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"))
    arrangement_id: Mapped[int | None] = mapped_column(ForeignKey("arrangements.id", ondelete="CASCADE"))

    __table_args__ = (
        UniqueConstraint("user_id", "song_id", name="uq_favorite_song"),
        UniqueConstraint("user_id", "arrangement_id", name="uq_favorite_arrangement"),
        CheckConstraint(
            "(song_id IS NULL) <> (arrangement_id IS NULL)", name="ck_favorite_exactly_one_target"
        ),
    )


class Correction(TimestampMixin, Base):
    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    chord_event_id: Mapped[int] = mapped_column(ForeignKey("chord_events.id", ondelete="CASCADE"), index=True)
    arrangement_id: Mapped[int] = mapped_column(ForeignKey("arrangements.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    original_chord: Mapped[str] = mapped_column(String(32), nullable=False)
    proposed_chord: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(String(500))
    review_status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    user: Mapped[User] = relationship(foreign_keys=[user_id])

    __table_args__ = (
        CheckConstraint("review_status IN ('pending', 'accepted', 'rejected')", name="ck_correction_status"),
    )


class Rating(TimestampMixin, Base):
    __tablename__ = "ratings"

    id: Mapped[int] = mapped_column(primary_key=True)
    arrangement_id: Mapped[int] = mapped_column(ForeignKey("arrangements.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    value: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        UniqueConstraint("arrangement_id", "user_id", name="uq_rating_user"),
        CheckConstraint("value >= 1 AND value <= 5", name="ck_rating_value"),
    )


class Report(TimestampMixin, Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    arrangement_id: Mapped[int] = mapped_column(ForeignKey("arrangements.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    details: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)

    __table_args__ = (
        CheckConstraint("reason IN ('copyright', 'abuse', 'incorrect', 'other')", name="ck_report_reason"),
        CheckConstraint("status IN ('open', 'resolved', 'dismissed')", name="ck_report_status"),
    )


class AnalysisJob(TimestampMixin, Base):
    """Audio-analysis job, also the queue the analysis workers take work from.

    A job waits as `queued` (with its audio in the private audio store) until a worker claims
    it. The claim is a lease: the worker must renew it while it works; if it stops (machine
    off, network lost) the lease expires and the job goes back to the queue. The audio is
    deleted as soon as the job ends, whatever the outcome.
    """

    __tablename__ = "analysis_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False)
    stage: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    display_filename: Mapped[str] = mapped_column(String(120), nullable=False)
    method: Mapped[str | None] = mapped_column(String(64))
    result_json: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(String(500))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Same recording + method + options + pipeline version: lets a finished analysis be reused.
    cache_key: Mapped[str | None] = mapped_column(String(64), index=True)
    # What the worker must run: method, pipeline options and duration limit (JSON).
    options_json: Mapped[str | None] = mapped_column(Text)
    # Name of the uploaded audio in the private audio store while the job is not finished.
    audio_key: Mapped[str | None] = mapped_column(String(64))
    worker_id: Mapped[str | None] = mapped_column(String(64))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("status IN ('queued', 'processing', 'done', 'failed')", name="ck_job_status"),
        Index("ix_analysis_jobs_status_created", "status", "created_at"),
    )


class AnalysisWorker(TimestampMixin, Base):
    """A machine that runs analyses, as it last reported itself.

    Workers authenticate with a token whose hash is configured on the API server
    (CHORDCRAFT_WORKER_TOKEN_HASHES); this table only records when each was last seen and
    what it can do, so the site can say whether analysis is currently available.
    """

    __tablename__ = "analysis_workers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str | None] = mapped_column(String(32))
    capabilities_json: Mapped[str | None] = mapped_column(Text)
    current_job_id: Mapped[str | None] = mapped_column(String(36))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
