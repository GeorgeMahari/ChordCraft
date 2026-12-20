"""Arrangement domain logic: content application, revisions, proposals and views.

Rules enforced here (not only in the UI):
- Only the owner edits an arrangement directly; edits need the current version
  (optimistic locking), so nobody silently overwrites newer changes.
- Every applied change produces a Revision with a full snapshot.
- Others contribute through Proposals and Corrections that the owner accepts or rejects.
- Analysis provenance is decided server-side from the stored job result.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, forbidden, not_found
from app.db.models import AnalysisJob, Arrangement, ChordEvent, Correction, Proposal, Rating, Revision, SongSection, User
from app.music import sheet as sheet_mod
from app.music.theory import NO_CHORD_LABELS, NamingSystem, Spelling, key_label, render_chord, target_key, try_transpose
from app.schemas.arrangements import (
    ArrangementContent,
    ArrangementDetail,
    ArrangementSummary,
    ChordEventInput,
    ChordEventOut,
    ContributorOut,
    SectionOut,
)
from app.schemas.music import SectionOut as SheetSectionOut
from app.schemas.music import SegmentOut, SheetLineOut, SheetView

CONTENT_FIELDS = ("title", "arrangement_type", "original_key", "tempo_bpm", "tuning", "capo_fret", "difficulty", "tablature_content")
# Tolerance when matching submitted events to analysis output (seconds).
_ANALYSIS_MATCH_TOLERANCE = 0.05


@dataclass
class ResolvedEvent:
    chord_name: str
    start_time_seconds: float | None
    duration_seconds: float | None
    section_title: str | None
    source_type: str
    confidence_score: float | None


# ----------------------------------------------------------------------------- helpers


def get_arrangement(db: Session, arrangement_id: int) -> Arrangement:
    arrangement = db.get(Arrangement, arrangement_id)
    if arrangement is None:
        raise not_found("Aranjamentul")
    return arrangement


def can_view(arrangement: Arrangement, user: User | None) -> bool:
    if arrangement.status == "published":
        return True
    return user is not None and (user.id == arrangement.contributor_id or user.role == "moderator")


def get_visible_arrangement(db: Session, arrangement_id: int, user: User | None) -> Arrangement:
    arrangement = get_arrangement(db, arrangement_id)
    if not can_view(arrangement, user):
        raise not_found("Aranjamentul")  # do not reveal private drafts
    return arrangement


def require_owner(arrangement: Arrangement, user: User) -> None:
    if arrangement.contributor_id != user.id:
        raise forbidden("Doar autorul poate modifica direct acest aranjament. Trimite o propunere de îmbunătățire.")


def _events_payload(events: list[ResolvedEvent]) -> list[dict[str, Any]]:
    return [
        {
            "chord_name": e.chord_name,
            "start_time_seconds": e.start_time_seconds,
            "duration_seconds": e.duration_seconds,
            "section_title": e.section_title,
            "source_type": e.source_type,
            "confidence_score": e.confidence_score,
        }
        for e in events
    ]


def content_hash(fields: dict[str, Any], events: list[ResolvedEvent]) -> str:
    material = {k: fields.get(k) for k in CONTENT_FIELDS if k != "title"}
    material["events"] = [(e.chord_name, e.start_time_seconds, e.duration_seconds) for e in events]
    return hashlib.sha256(json.dumps(material, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def snapshot(arrangement: Arrangement) -> dict[str, Any]:
    data: dict[str, Any] = {field: getattr(arrangement, field) for field in CONTENT_FIELDS}
    data["chord_events"] = [
        {
            "chord_name": e.chord_name,
            "start_time_seconds": e.start_time_seconds,
            "duration_seconds": e.duration_seconds,
            "section_title": e.section_title,
            "source_type": e.source_type,
            "confidence_score": e.confidence_score,
        }
        for e in sorted(arrangement.chord_events, key=lambda ev: ev.event_order)
    ]
    return data


def content_snapshot(content: ArrangementContent, events: list[ResolvedEvent]) -> dict[str, Any]:
    data: dict[str, Any] = {field: getattr(content, field) for field in CONTENT_FIELDS}
    data["chord_events"] = _events_payload(events)
    return data


def manual_events(events: list[ChordEventInput]) -> list[ResolvedEvent]:
    return [
        ResolvedEvent(e.chord_name, e.start_time_seconds, e.duration_seconds, e.section_title, "manual", None)
        for e in events
    ]


def preserve_existing_sources(arrangement: Arrangement, events: list[ChordEventInput]) -> list[ResolvedEvent]:
    """Keep analysis provenance for events the owner left unchanged; edited ones become corrections."""
    previous = [
        (e.chord_name, e.start_time_seconds, e.source_type, e.confidence_score)
        for e in sorted(arrangement.chord_events, key=lambda ev: ev.event_order)
    ]
    resolved: list[ResolvedEvent] = []
    for event in events:
        source, confidence = "manual", None
        for chord, start, prev_source, prev_conf in previous:
            same_time = (
                start is not None
                and event.start_time_seconds is not None
                and abs(start - event.start_time_seconds) <= _ANALYSIS_MATCH_TOLERANCE
            )
            if same_time:
                if chord == event.chord_name:
                    source, confidence = prev_source, prev_conf
                elif prev_source in ("analysis_baseline", "analysis_model", "corrected"):
                    source = "corrected"
                break
        resolved.append(
            ResolvedEvent(event.chord_name, event.start_time_seconds, event.duration_seconds, event.section_title, source, confidence)
        )
    return resolved


def events_from_analysis(job: AnalysisJob, events: list[ChordEventInput]) -> tuple[list[ResolvedEvent], dict[str, Any]]:
    """Mark submitted events as analysis output only if they match the stored job result."""
    result = json.loads(job.result_json or "{}")
    method = result.get("method", {})
    source = "analysis_model" if method.get("kind") == "model" else "analysis_baseline"
    detected = result.get("events", [])
    resolved: list[ResolvedEvent] = []
    for event in events:
        match = next(
            (
                d
                for d in detected
                if event.start_time_seconds is not None
                and abs(d["start"] - event.start_time_seconds) <= _ANALYSIS_MATCH_TOLERANCE
            ),
            None,
        )
        if match and match["chord"] == event.chord_name:
            resolved.append(
                ResolvedEvent(event.chord_name, event.start_time_seconds, event.duration_seconds, event.section_title, source, match.get("confidence"))
            )
        elif match:
            resolved.append(
                ResolvedEvent(event.chord_name, event.start_time_seconds, event.duration_seconds, event.section_title, "corrected", None)
            )
        else:
            resolved.append(
                ResolvedEvent(event.chord_name, event.start_time_seconds, event.duration_seconds, event.section_title, "manual", None)
            )
    return resolved, method


# ----------------------------------------------------------------------------- mutation


def set_events(arrangement: Arrangement, events: list[ResolvedEvent]) -> None:
    """Write the timeline, reusing existing rows by position so event IDs (and corrections) survive."""
    existing = sorted(arrangement.chord_events, key=lambda ev: ev.event_order)
    for order, event in enumerate(events):
        row = existing[order] if order < len(existing) else ChordEvent()
        row.chord_name = event.chord_name
        row.start_time_seconds = event.start_time_seconds
        row.duration_seconds = event.duration_seconds
        row.section_title = event.section_title
        row.event_order = order
        row.confidence_score = event.confidence_score
        row.source_type = event.source_type
        if order >= len(existing):
            arrangement.chord_events.append(row)
    for row in existing[len(events):]:
        arrangement.chord_events.remove(row)


def update_sheet_chords(arrangement: Arrangement, events: list[ResolvedEvent]) -> None:
    """Carry chords corrected on the timeline into the sheet text.

    Only when sheet and timeline were in step (same chords, same order) and still have the same
    number of chords; otherwise the text is the author's own layout and is left alone.
    """
    before = [e.chord_name for e in current_events(arrangement) if e.chord_name not in NO_CHORD_LABELS]
    after = [e.chord_name for e in events if e.chord_name not in NO_CHORD_LABELS]
    if before != after and len(before) == len(after) and sheet_mod.extract_chords(arrangement.tablature_content) == before:
        arrangement.tablature_content = sheet_mod.replace_chords(arrangement.tablature_content, after)


def current_events(arrangement: Arrangement) -> list[ResolvedEvent]:
    return [
        ResolvedEvent(e.chord_name, e.start_time_seconds, e.duration_seconds, e.section_title, e.source_type, e.confidence_score)
        for e in sorted(arrangement.chord_events, key=lambda ev: ev.event_order)
    ]


def refresh_derived(arrangement: Arrangement) -> None:
    """Re-derive sections, chord search index and duplicate hash from the current content."""
    arrangement.sections.clear()
    for order, span in enumerate(sheet_mod.find_sections(arrangement.tablature_content)):
        arrangement.sections.append(
            SongSection(title=span.title[:80], section_order=order, start_line=span.start_line, line_count=span.line_count)
        )
    events = current_events(arrangement)
    labels = sheet_mod.extract_chords(arrangement.tablature_content) + [e.chord_name for e in events]
    arrangement.chord_index = sheet_mod.chord_index(labels)
    arrangement.content_hash = content_hash({f: getattr(arrangement, f) for f in CONTENT_FIELDS}, events)


def apply_content(arrangement: Arrangement, fields: dict[str, Any], events: list[ResolvedEvent]) -> None:
    """Write content fields and events, then re-derive sections, chord index and hash."""
    for field in CONTENT_FIELDS:
        setattr(arrangement, field, fields[field])
    set_events(arrangement, events)
    refresh_derived(arrangement)


def ensure_not_duplicate(db: Session, song_id: int, contributor_id: int, digest: str, exclude_id: int | None = None) -> None:
    query = select(Arrangement.id).where(
        Arrangement.song_id == song_id,
        Arrangement.contributor_id == contributor_id,
        Arrangement.content_hash == digest,
    )
    if exclude_id is not None:
        query = query.where(Arrangement.id != exclude_id)
    existing = db.scalar(query)
    if existing is not None:
        raise conflict("duplicate_arrangement", "Ai publicat deja un aranjament identic pentru această melodie.", {"arrangement_id": existing})


def record_revision(db: Session, arrangement: Arrangement, user: User | None, summary: str) -> Revision:
    revision = Revision(
        arrangement_id=arrangement.id,
        user_id=user.id if user else None,
        revision_number=arrangement.version,
        change_summary=summary[:300],
        snapshot_json=json.dumps(snapshot(arrangement), ensure_ascii=False),
    )
    db.add(revision)
    return revision


def check_version(arrangement: Arrangement, expected_version: int) -> None:
    if arrangement.version != expected_version:
        raise conflict(
            "version_conflict",
            "Aranjamentul a fost modificat între timp. Reîncarcă pagina pentru a vedea ultima versiune.",
            {"current_version": arrangement.version},
        )


def commit_new_version(db: Session, arrangement: Arrangement, user: User | None, summary: str) -> None:
    """Bump the version, record a revision and commit."""
    digest_conflict = db.scalar(
        select(Arrangement.id).where(
            Arrangement.song_id == arrangement.song_id,
            Arrangement.contributor_id == arrangement.contributor_id,
            Arrangement.content_hash == arrangement.content_hash,
            Arrangement.id != arrangement.id,
        )
    )
    if digest_conflict is not None:
        db.rollback()
        raise conflict("duplicate_arrangement", "Conținutul este identic cu un alt aranjament al tău.", {"arrangement_id": digest_conflict})
    arrangement.version += 1
    db.flush()
    record_revision(db, arrangement, user, summary)
    db.commit()


def resolved_from_snapshot(data: dict[str, Any]) -> list[ResolvedEvent]:
    return [
        ResolvedEvent(
            e["chord_name"],
            e.get("start_time_seconds"),
            e.get("duration_seconds"),
            e.get("section_title"),
            e.get("source_type", "manual"),
            e.get("confidence_score"),
        )
        for e in data.get("chord_events", [])
    ]


# ----------------------------------------------------------------------------- views


def _rating_stats(db: Session, arrangement_ids: list[int]) -> dict[int, tuple[float, int]]:
    if not arrangement_ids:
        return {}
    rows = db.execute(
        select(Rating.arrangement_id, func.avg(Rating.value), func.count(Rating.id))
        .where(Rating.arrangement_id.in_(arrangement_ids))
        .group_by(Rating.arrangement_id)
    ).all()
    return {row[0]: (round(float(row[1]), 2), int(row[2])) for row in rows}


def summaries(db: Session, arrangements: list[Arrangement]) -> list[ArrangementSummary]:
    stats = _rating_stats(db, [a.id for a in arrangements])
    return [_summary(a, stats.get(a.id)) for a in arrangements]


def _summary(arrangement: Arrangement, stats: tuple[float, int] | None) -> ArrangementSummary:
    return ArrangementSummary(
        id=arrangement.id,
        song_id=arrangement.song_id,
        song_title=arrangement.song.title,
        song_artist=arrangement.song.artist,
        title=arrangement.title,
        arrangement_type=arrangement.arrangement_type,
        original_key=arrangement.original_key,
        capo_fret=arrangement.capo_fret,
        tuning=arrangement.tuning,
        difficulty=arrangement.difficulty,
        status=arrangement.status,
        validation_status=arrangement.validation_status,
        source_type=arrangement.source_type,
        contributor=ContributorOut.model_validate(arrangement.contributor),
        version=arrangement.version,
        view_count=arrangement.view_count,
        rating_average=stats[0] if stats else None,
        rating_count=stats[1] if stats else 0,
        is_demo=arrangement.is_demo,
        created_at=arrangement.created_at,
        updated_at=arrangement.updated_at,
    )


def build_sheet_view(
    text: str, semitones: int, spelling: str, naming: str, key_text: str | None, extra_chords: list[str] | None = None
) -> SheetView:
    lines, key = sheet_mod.render_sheet(text, semitones, spelling, naming, key_text)
    labels = sheet_mod.extract_chords(text) + (extra_chords or [])
    # Unique chords as they will be displayed (transposed), plus unsupported originals.
    seen: list[str] = []
    unsupported: list[str] = []
    for label in sheet_mod.unique_chords(labels):
        if label in NO_CHORD_LABELS:
            continue
        outcome = try_transpose(label, semitones, spelling, key)
        if not outcome.supported:
            unsupported.append(label)
            continue
        if outcome.result not in seen:
            seen.append(outcome.result)
    # Only an explicitly entered key is shown; the inferred one is used for spelling only.
    shown_key = None
    if key_text:
        explicit = target_key(key_text, [], semitones)
        shown_key = key_label(explicit, spelling) if explicit else key_text
    return SheetView(
        semitones=semitones,
        key=render_chord(shown_key, naming) if shown_key else None,
        lines=[
            SheetLineOut(kind=l.kind, text=l.text, segments=[SegmentOut(text=s.text, chord=s.chord, value=s.value) for s in l.segments], section=l.section, time=l.time)
            for l in lines
        ],
        sections=[SheetSectionOut(title=s.title, start_line=s.start_line, line_count=s.line_count) for s in sheet_mod.find_sections(text)],
        chords=seen,
        chords_display=[render_chord(c, naming) for c in seen],
        unsupported_chords=unsupported,
    )


def event_labels(arrangement: Arrangement, semitones: int, spelling: str, naming: str) -> tuple[list[str], list[str]]:
    """Transposed timeline labels: (display in the chosen naming system, standard names)."""
    labels = [e.chord_name for e in sorted(arrangement.chord_events, key=lambda ev: ev.event_order)]
    key = None
    if Spelling(spelling) is Spelling.AUTO:
        key = target_key(arrangement.original_key, sheet_mod.extract_chords(arrangement.tablature_content) + labels, semitones)
    display, standard = [], []
    for label in labels:
        outcome = try_transpose(label, semitones, spelling, key)
        standard.append(outcome.result)
        display.append(render_chord(outcome.result, NamingSystem(naming)) if outcome.supported else label)
    return display, standard


def detail(
    db: Session, arrangement: Arrangement, user: User | None, semitones: int = 0, spelling: str = "auto", naming: str = "standard"
) -> ArrangementDetail:
    stats = _rating_stats(db, [arrangement.id]).get(arrangement.id)
    base = _summary(arrangement, stats)
    pending_proposals = db.scalar(
        select(func.count(Proposal.id)).where(Proposal.arrangement_id == arrangement.id, Proposal.status == "pending")
    ) or 0
    pending_corrections = db.scalar(
        select(func.count(Correction.id)).where(Correction.arrangement_id == arrangement.id, Correction.review_status == "pending")
    ) or 0
    my_rating = None
    if user is not None:
        my_rating = db.scalar(select(Rating.value).where(Rating.arrangement_id == arrangement.id, Rating.user_id == user.id))
    events = sorted(arrangement.chord_events, key=lambda ev: ev.event_order)
    display, standard = event_labels(arrangement, semitones, spelling, naming)
    return ArrangementDetail(
        **base.model_dump(),
        tempo_bpm=arrangement.tempo_bpm,
        tablature_content=arrangement.tablature_content,
        lyrics_rights_confirmed=arrangement.lyrics_rights_confirmed,
        analysis_method=arrangement.analysis_method,
        analysis_version=arrangement.analysis_version,
        sections=[SectionOut.model_validate(s) for s in arrangement.sections],
        chord_events=[ChordEventOut.model_validate(e) for e in events],
        pending_proposals=pending_proposals,
        pending_corrections=pending_corrections,
        my_rating=my_rating,
        view=build_sheet_view(
            arrangement.tablature_content, semitones, spelling, naming, arrangement.original_key, [e.chord_name for e in events]
        ),
        event_display=display,
        event_chords=standard,
    )


def require_job_for_user(db: Session, job_id: str, user: User) -> AnalysisJob:
    job = db.get(AnalysisJob, job_id)
    if job is None or job.user_id != user.id:
        raise not_found("Analiza")
    if job.status != "done":
        raise AppError(400, "analysis_not_ready", "Analiza nu este finalizată.")
    return job
