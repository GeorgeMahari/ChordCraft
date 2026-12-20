"""Arrangements, revisions, proposals, chord events, ratings, reports and corrections."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession, Moderator, OptionalUser
from app.core.errors import AppError, bad_request, conflict, forbidden, not_found
from app.core.ratelimit import rate_limit
from app.db.models import Arrangement, ChordEvent, Correction, Proposal, Rating, Report, Revision
from app.schemas.arrangements import (
    ArrangementCreate,
    ArrangementDetail,
    ArrangementSummary,
    ArrangementUpdate,
    ChordEventInput,
    ChordEventOut,
    ChordEventUpdate,
    ContributorOut,
    CorrectionCreate,
    CorrectionOut,
    ProposalCreate,
    ProposalOut,
    RatingInput,
    ReportInput,
    ReportOut,
    ReviewDecision,
    RevisionOut,
    ValidationInput,
)
from app.schemas.common import Message, NamingOption, Page, SpellingOption, StrictInput
from app.schemas.users import PublicUser
from app.services import arrangements as svc
from app.services import songs as song_service

router = APIRouter(prefix="/api", tags=["arrangements"])


def _detail(db: DbSession, arrangement: Arrangement, user, semitones=0, spelling="auto", naming="standard") -> ArrangementDetail:  # type: ignore[no-untyped-def]
    db.refresh(arrangement)
    return svc.detail(db, arrangement, user, semitones, spelling, naming)


def _check_publishable(status: str, rights: bool, content: str, events: int) -> None:
    if status != "published":
        return
    if not rights:
        raise bad_request(
            "rights_not_confirmed",
            "Pentru publicare trebuie să confirmi că ai dreptul să publici conținutul (inclusiv eventualele versuri).",
        )
    if not content.strip() and events == 0:
        raise bad_request("empty_arrangement", "Aranjamentul publicat trebuie să conțină tabulatură, acorduri sau evenimente de acord.")


# ----------------------------------------------------------------------------- listing / detail


@router.get("/arrangements", response_model=Page[ArrangementSummary])
def list_arrangements(
    db: DbSession,
    sort: str = Query("newest", pattern="^(newest|updated|popular)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
) -> Page[ArrangementSummary]:
    query = select(Arrangement).where(Arrangement.status == "published")
    order = {
        "newest": Arrangement.created_at.desc(),
        "updated": Arrangement.updated_at.desc(),
        "popular": Arrangement.view_count.desc(),
    }[sort]
    total = len(db.scalars(query.with_only_columns(Arrangement.id)).all())
    items = list(db.scalars(query.order_by(order, Arrangement.id.desc()).offset((page - 1) * page_size).limit(page_size)))
    return Page(items=svc.summaries(db, items), total=total, page=page, page_size=page_size, pages=song_service.pages(total, page_size))


@router.get("/arrangements/{arrangement_id}", response_model=ArrangementDetail)
def get_arrangement(
    arrangement_id: int,
    db: DbSession,
    user: OptionalUser,
    semitones: int = Query(0, ge=-48, le=48, description="Transpunere (vizualizare; datele originale nu se modifică)"),
    spelling: SpellingOption = "auto",
    naming: NamingOption = "standard",
    count_view: bool = False,
) -> ArrangementDetail:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    if count_view and arrangement.status == "published" and (user is None or user.id != arrangement.contributor_id):
        arrangement.view_count += 1
        db.commit()
    return svc.detail(db, arrangement, user, semitones, spelling, naming)


# ----------------------------------------------------------------------------- create / update


@router.post("/arrangements", response_model=ArrangementDetail, status_code=201, dependencies=[Depends(rate_limit("arrangements", 30, 600))])
def create_arrangement(payload: ArrangementCreate, db: DbSession, user: CurrentUser) -> ArrangementDetail:
    if payload.song_id is not None:
        song = song_service.get_song(db, payload.song_id)
    else:
        assert payload.new_song is not None
        song = song_service.create_song(db, payload.new_song.title, payload.new_song.artist, user, reuse_existing=True)

    source_type, method, version = "user", None, None
    if payload.analysis_job_id:
        job = svc.require_job_for_user(db, payload.analysis_job_id, user)
        events, method_info = svc.events_from_analysis(job, payload.chord_events)
        source_type = "analysis_model" if method_info.get("kind") == "model" else "analysis_baseline"
        method, version = method_info.get("name"), method_info.get("version")
        if payload.status == "published":
            raise bad_request(
                "analysis_requires_review",
                "Rezultatele analizei automate se salvează mai întâi ca ciornă; publică după verificare.",
            )
    else:
        events = svc.manual_events(payload.chord_events)

    _check_publishable(payload.status, payload.lyrics_rights_confirmed, payload.tablature_content, len(events))
    fields = payload.model_dump(include=set(svc.CONTENT_FIELDS))
    svc.ensure_not_duplicate(db, song.id, user.id, svc.content_hash(fields, events))

    arrangement = Arrangement(
        song_id=song.id,
        contributor_id=user.id,
        status=payload.status,
        lyrics_rights_confirmed=payload.lyrics_rights_confirmed,
        source_type=source_type,
        analysis_method=method,
        analysis_version=version,
        content_hash="",
    )
    svc.apply_content(arrangement, fields, events)
    db.add(arrangement)
    try:
        db.flush()
        svc.record_revision(db, arrangement, user, "Versiune inițială")
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("duplicate_arrangement", "Aranjamentul există deja.") from exc
    return _detail(db, arrangement, user)


@router.patch("/arrangements/{arrangement_id}", response_model=ArrangementDetail)
def update_arrangement(arrangement_id: int, payload: ArrangementUpdate, db: DbSession, user: CurrentUser) -> ArrangementDetail:
    """Owner-only edit with optimistic locking (`expected_version`). Records a revision."""
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    svc.require_owner(arrangement, user)
    svc.check_version(arrangement, payload.expected_version)

    status = payload.status or arrangement.status
    rights = arrangement.lyrics_rights_confirmed if payload.lyrics_rights_confirmed is None else payload.lyrics_rights_confirmed
    events = svc.preserve_existing_sources(arrangement, payload.chord_events)
    _check_publishable(status, rights, payload.tablature_content, len(events))

    svc.apply_content(arrangement, payload.model_dump(include=set(svc.CONTENT_FIELDS)), events)
    arrangement.status = status
    arrangement.lyrics_rights_confirmed = rights
    svc.commit_new_version(db, arrangement, user, payload.change_summary)
    return _detail(db, arrangement, user)


@router.delete("/arrangements/{arrangement_id}", response_model=Message)
def delete_arrangement(arrangement_id: int, db: DbSession, user: CurrentUser) -> Message:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    if arrangement.contributor_id != user.id and user.role != "moderator":
        raise forbidden()
    db.delete(arrangement)
    db.commit()
    return Message(message="Aranjament șters.")


# ----------------------------------------------------------------------------- revisions


def _revision_out(revision: Revision) -> RevisionOut:
    return RevisionOut(
        id=revision.id,
        revision_number=revision.revision_number,
        change_summary=revision.change_summary,
        user=PublicUser.model_validate(revision.user) if revision.user else None,
        created_at=revision.created_at,
        snapshot=json.loads(revision.snapshot_json),
    )


@router.get("/arrangements/{arrangement_id}/revisions", response_model=list[RevisionOut])
def list_revisions(arrangement_id: int, db: DbSession, user: OptionalUser) -> list[RevisionOut]:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    return [_revision_out(r) for r in reversed(arrangement.revisions)]


@router.post("/arrangements/{arrangement_id}/revisions/{revision_number}/restore", response_model=ArrangementDetail)
def restore_revision(arrangement_id: int, revision_number: int, db: DbSession, user: CurrentUser) -> ArrangementDetail:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    svc.require_owner(arrangement, user)
    revision = next((r for r in arrangement.revisions if r.revision_number == revision_number), None)
    if revision is None:
        raise not_found("Revizia")
    data = json.loads(revision.snapshot_json)
    svc.apply_content(arrangement, data, svc.resolved_from_snapshot(data))
    svc.commit_new_version(db, arrangement, user, f"Restaurare la versiunea {revision_number}")
    return _detail(db, arrangement, user)


# ----------------------------------------------------------------------------- proposals


def _proposal_out(proposal: Proposal) -> ProposalOut:
    return ProposalOut(
        id=proposal.id,
        arrangement_id=proposal.arrangement_id,
        base_version=proposal.base_version,
        change_summary=proposal.change_summary,
        status=proposal.status,
        user=ContributorOut.model_validate(proposal.user),
        created_at=proposal.created_at,
        reviewed_at=proposal.reviewed_at,
        snapshot=json.loads(proposal.snapshot_json),
    )


@router.post(
    "/arrangements/{arrangement_id}/proposals",
    response_model=ProposalOut,
    status_code=201,
    dependencies=[Depends(rate_limit("proposals", 20, 600))],
)
def create_proposal(arrangement_id: int, payload: ProposalCreate, db: DbSession, user: CurrentUser) -> ProposalOut:
    """Submit an improvement to someone else's arrangement. The owner decides."""
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    if arrangement.contributor_id == user.id:
        raise bad_request("own_arrangement", "Poți edita direct propriul aranjament.")
    if arrangement.status != "published":
        raise bad_request("not_published", "Propunerile se pot trimite doar pentru aranjamente publicate.")
    events = svc.manual_events(payload.chord_events)
    data = svc.content_snapshot(payload, events)
    digest = svc.content_hash(data, events)
    if digest == arrangement.content_hash:
        raise bad_request("no_changes", "Propunerea nu conține nicio modificare față de versiunea curentă.")
    proposal = Proposal(
        arrangement_id=arrangement.id,
        user_id=user.id,
        base_version=payload.base_version,
        change_summary=payload.change_summary,
        snapshot_json=json.dumps(data, ensure_ascii=False),
        content_hash=digest,
    )
    db.add(proposal)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("duplicate_proposal", "Ai trimis deja această propunere.") from exc
    return _proposal_out(proposal)


@router.get("/arrangements/{arrangement_id}/proposals", response_model=list[ProposalOut])
def list_proposals(arrangement_id: int, db: DbSession, user: OptionalUser) -> list[ProposalOut]:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    proposals = db.scalars(select(Proposal).where(Proposal.arrangement_id == arrangement.id).order_by(Proposal.created_at.desc()))
    return [_proposal_out(p) for p in proposals]


@router.post("/proposals/{proposal_id}/review", response_model=ProposalOut)
def review_proposal(proposal_id: int, payload: ReviewDecision, db: DbSession, user: CurrentUser) -> ProposalOut:
    proposal = db.get(Proposal, proposal_id)
    if proposal is None:
        raise not_found("Propunerea")
    arrangement = svc.get_arrangement(db, proposal.arrangement_id)
    svc.require_owner(arrangement, user)
    if proposal.status != "pending":
        raise bad_request("already_reviewed", "Propunerea a fost deja evaluată.")
    if payload.decision == "accept":
        if proposal.base_version != arrangement.version:
            raise conflict(
                "proposal_outdated",
                "Propunerea se bazează pe o versiune mai veche. Respinge-o sau cere autorului o propunere actualizată.",
                {"base_version": proposal.base_version, "current_version": arrangement.version},
            )
        data = json.loads(proposal.snapshot_json)
        svc.apply_content(arrangement, data, svc.resolved_from_snapshot(data))
        proposal.status = "accepted"
        proposal.reviewed_by_id, proposal.reviewed_at = user.id, datetime.now(timezone.utc)
        svc.commit_new_version(db, arrangement, proposal.user, f"Propunere acceptată: {proposal.change_summary}")
    else:
        proposal.status = "rejected"
        proposal.reviewed_by_id, proposal.reviewed_at = user.id, datetime.now(timezone.utc)
        db.commit()
    return _proposal_out(proposal)


# ----------------------------------------------------------------------------- chord events


class ChordEventsReplace(StrictInput):
    expected_version: int = Field(ge=1)
    chord_events: list[ChordEventInput] = Field(max_length=2_000)
    change_summary: str = Field(default="Cronologie acorduri actualizată", max_length=300)


class ChordEventCreate(ChordEventInput):
    event_order: int | None = Field(default=None, ge=0)


def _owned_event(db: DbSession, event_id: int, user) -> tuple[ChordEvent, Arrangement]:  # type: ignore[no-untyped-def]
    event = db.get(ChordEvent, event_id)
    if event is None:
        raise not_found("Evenimentul de acord")
    arrangement = svc.get_visible_arrangement(db, event.arrangement_id, user)
    svc.require_owner(arrangement, user)
    return event, arrangement


def _reindex(arrangement: Arrangement) -> None:
    for index, event in enumerate(sorted(arrangement.chord_events, key=lambda e: e.event_order)):
        event.event_order = index


@router.put("/arrangements/{arrangement_id}/chord-events", response_model=ArrangementDetail)
def replace_chord_events(arrangement_id: int, payload: ChordEventsReplace, db: DbSession, user: CurrentUser) -> ArrangementDetail:
    """Replace the whole timeline in one revision (used by the player's timeline editor)."""
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    svc.require_owner(arrangement, user)
    svc.check_version(arrangement, payload.expected_version)
    events = svc.preserve_existing_sources(arrangement, payload.chord_events)
    svc.update_sheet_chords(arrangement, events)
    svc.set_events(arrangement, events)
    svc.refresh_derived(arrangement)
    svc.commit_new_version(db, arrangement, user, payload.change_summary)
    return _detail(db, arrangement, user)


@router.post("/arrangements/{arrangement_id}/chord-events", response_model=ChordEventOut, status_code=201)
def add_chord_event(arrangement_id: int, payload: ChordEventCreate, db: DbSession, user: CurrentUser) -> ChordEvent:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    svc.require_owner(arrangement, user)
    order = len(arrangement.chord_events) if payload.event_order is None else payload.event_order
    for event in arrangement.chord_events:
        if event.event_order >= order:
            event.event_order += 1
    event = ChordEvent(
        chord_name=payload.chord_name,
        start_time_seconds=payload.start_time_seconds,
        duration_seconds=payload.duration_seconds,
        section_title=payload.section_title,
        event_order=order,
        source_type="manual",
    )
    arrangement.chord_events.append(event)
    _reindex(arrangement)
    svc.refresh_derived(arrangement)
    svc.commit_new_version(db, arrangement, user, f"Acord adăugat: {payload.chord_name}")
    return event


@router.patch("/chord-events/{event_id}", response_model=ChordEventOut)
def update_chord_event(event_id: int, payload: ChordEventUpdate, db: DbSession, user: CurrentUser) -> ChordEvent:
    event, arrangement = _owned_event(db, event_id, user)
    changes = payload.model_dump(exclude_unset=True, exclude={"clear_timing", "event_order"})
    if "chord_name" in changes and changes["chord_name"] != event.chord_name:
        if event.source_type in ("analysis_baseline", "analysis_model"):
            event.source_type = "corrected"
            event.confidence_score = None
    for field, value in changes.items():
        if value is not None or field == "section_title":
            setattr(event, field, value)
    if payload.clear_timing:
        event.start_time_seconds = None
        event.duration_seconds = None
    if payload.event_order is not None and payload.event_order != event.event_order:
        others = [e for e in sorted(arrangement.chord_events, key=lambda e: e.event_order) if e.id != event.id]
        others.insert(min(payload.event_order, len(others)), event)
        for index, item in enumerate(others):
            item.event_order = index
    svc.refresh_derived(arrangement)
    svc.commit_new_version(db, arrangement, user, "Eveniment de acord modificat")
    return event


@router.delete("/chord-events/{event_id}", response_model=Message)
def delete_chord_event(event_id: int, db: DbSession, user: CurrentUser) -> Message:
    event, arrangement = _owned_event(db, event_id, user)
    arrangement.chord_events.remove(event)
    _reindex(arrangement)
    svc.refresh_derived(arrangement)
    svc.commit_new_version(db, arrangement, user, f"Acord eliminat: {event.chord_name}")
    return Message(message="Eveniment șters.")


# ----------------------------------------------------------------------------- ratings / reports / moderation


@router.put("/arrangements/{arrangement_id}/rating", response_model=Message)
def rate(arrangement_id: int, payload: RatingInput, db: DbSession, user: CurrentUser) -> Message:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    if arrangement.contributor_id == user.id:
        raise bad_request("own_arrangement", "Nu îți poți evalua propriul aranjament.")
    rating = db.scalar(select(Rating).where(Rating.arrangement_id == arrangement.id, Rating.user_id == user.id))
    if rating is None:
        db.add(Rating(arrangement_id=arrangement.id, user_id=user.id, value=payload.value))
    else:
        rating.value = payload.value
    db.commit()
    return Message(message="Mulțumim pentru evaluare.")


@router.post(
    "/arrangements/{arrangement_id}/reports",
    response_model=ReportOut,
    status_code=201,
    dependencies=[Depends(rate_limit("reports", 10, 600))],
)
def report(arrangement_id: int, payload: ReportInput, db: DbSession, user: CurrentUser) -> Report:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    existing = db.scalar(
        select(Report).where(Report.arrangement_id == arrangement.id, Report.user_id == user.id, Report.status == "open")
    )
    if existing is not None:
        raise conflict("duplicate_report", "Ai raportat deja acest aranjament; raportarea este în curs de evaluare.")
    item = Report(arrangement_id=arrangement.id, user_id=user.id, reason=payload.reason, details=payload.details)
    db.add(item)
    db.commit()
    return item


@router.get("/reports", response_model=list[ReportOut])
def list_reports(db: DbSession, _: Moderator, status: str = Query("open", pattern="^(open|resolved|dismissed)$")) -> list[Report]:
    return list(db.scalars(select(Report).where(Report.status == status).order_by(Report.created_at.desc())))


class ReportStatusInput(StrictInput):
    status: str = Field(pattern="^(open|resolved|dismissed)$")


@router.patch("/reports/{report_id}", response_model=ReportOut)
def update_report(report_id: int, payload: ReportStatusInput, db: DbSession, _: Moderator) -> Report:
    item = db.get(Report, report_id)
    if item is None:
        raise not_found("Raportarea")
    item.status = payload.status
    db.commit()
    return item


@router.patch("/arrangements/{arrangement_id}/validation", response_model=ArrangementSummary)
def set_validation(arrangement_id: int, payload: ValidationInput, db: DbSession, moderator: Moderator) -> ArrangementSummary:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, moderator)
    arrangement.validation_status = payload.validation_status
    db.commit()
    return svc.summaries(db, [arrangement])[0]


# ----------------------------------------------------------------------------- corrections


def _correction_out(correction: Correction) -> CorrectionOut:
    return CorrectionOut(
        id=correction.id,
        chord_event_id=correction.chord_event_id,
        arrangement_id=correction.arrangement_id,
        original_chord=correction.original_chord,
        proposed_chord=correction.proposed_chord,
        comment=correction.comment,
        review_status=correction.review_status,
        user=ContributorOut.model_validate(correction.user),
        created_at=correction.created_at,
    )


@router.post("/corrections", response_model=CorrectionOut, status_code=201, dependencies=[Depends(rate_limit("corrections", 30, 600))])
def create_correction(payload: CorrectionCreate, db: DbSession, user: CurrentUser) -> CorrectionOut:
    """Suggest a different chord for one timeline event (e.g. a wrong automatic detection)."""
    event = db.get(ChordEvent, payload.chord_event_id)
    if event is None:
        raise not_found("Evenimentul de acord")
    arrangement = svc.get_visible_arrangement(db, event.arrangement_id, user)
    if payload.proposed_chord == event.chord_name:
        raise bad_request("no_changes", "Acordul propus este identic cu cel existent.")
    duplicate = db.scalar(
        select(Correction).where(
            Correction.chord_event_id == event.id,
            Correction.user_id == user.id,
            Correction.proposed_chord == payload.proposed_chord,
            Correction.review_status == "pending",
        )
    )
    if duplicate is not None:
        raise conflict("duplicate_correction", "Ai propus deja această corecție.")
    correction = Correction(
        chord_event_id=event.id,
        arrangement_id=arrangement.id,
        user_id=user.id,
        original_chord=event.chord_name,
        proposed_chord=payload.proposed_chord,
        comment=payload.comment,
    )
    db.add(correction)
    db.commit()
    return _correction_out(correction)


@router.get("/arrangements/{arrangement_id}/corrections", response_model=list[CorrectionOut])
def list_corrections(arrangement_id: int, db: DbSession, user: OptionalUser) -> list[CorrectionOut]:
    arrangement = svc.get_visible_arrangement(db, arrangement_id, user)
    items = db.scalars(select(Correction).where(Correction.arrangement_id == arrangement.id).order_by(Correction.created_at.desc()))
    return [_correction_out(c) for c in items]


@router.post("/corrections/{correction_id}/review", response_model=CorrectionOut)
def review_correction(correction_id: int, payload: ReviewDecision, db: DbSession, user: CurrentUser) -> CorrectionOut:
    correction = db.get(Correction, correction_id)
    if correction is None:
        raise not_found("Corecția")
    arrangement = svc.get_arrangement(db, correction.arrangement_id)
    svc.require_owner(arrangement, user)
    if correction.review_status != "pending":
        raise bad_request("already_reviewed", "Corecția a fost deja evaluată.")
    correction.reviewed_by_id = user.id
    if payload.decision == "accept":
        event = db.get(ChordEvent, correction.chord_event_id)
        if event is None:
            raise not_found("Evenimentul de acord")
        event.chord_name = correction.proposed_chord
        event.source_type = "corrected"
        event.confidence_score = None
        correction.review_status = "accepted"
        svc.refresh_derived(arrangement)
        svc.commit_new_version(db, arrangement, correction.user, f"Corecție acceptată: {correction.original_chord} → {correction.proposed_chord}")
    else:
        correction.review_status = "rejected"
        db.commit()
    return _correction_out(correction)
