from __future__ import annotations

from fastapi import APIRouter, Query

from app.core.errors import AppError
from app.music.dictionary import DICTIONARY_QUALITIES, DICTIONARY_ROOTS, chord_info, dictionary_entries
from app.music.theory import QUALITY_LABELS_RO, ChordParseError, NamingSystem, render_chord, transpose_progression, transpose_key
from app.schemas.common import NamingOption
from app.schemas.music import (
    ChordInfoOut,
    DictionaryEntry,
    DictionaryResponse,
    RenderSheetRequest,
    SheetView,
    TransposedChord,
    TransposeRequest,
    TransposeResponse,
    VoicingOut,
)
from app.services.arrangements import build_sheet_view

router = APIRouter(prefix="/api/chords", tags=["chords"])


@router.post("/transpose", response_model=TransposeResponse)
def transpose(payload: TransposeRequest) -> TransposeResponse:
    """Transpose a list of chords consistently. Unsupported labels are returned unchanged and flagged."""
    outcomes = transpose_progression(payload.chords, payload.semitones, payload.spelling, payload.key)
    key = None
    if payload.key:
        try:
            key = render_chord(transpose_key(payload.key, payload.semitones, payload.spelling), payload.naming)
        except ChordParseError as exc:
            raise AppError(422, "invalid_key", f"Tonalitate invalidă: {exc.label}") from exc
    return TransposeResponse(
        results=[
            TransposedChord(
                original=o.original,
                result=o.result,
                display=render_chord(o.result, payload.naming) if o.supported else o.result,
                supported=o.supported,
                error=o.error,
            )
            for o in outcomes
        ],
        key=key,
    )


@router.post("/render-sheet", response_model=SheetView)
def render_sheet(payload: RenderSheetRequest) -> SheetView:
    """Classify and (optionally) transpose a text sheet; used by the editor preview."""
    return build_sheet_view(payload.text, payload.semitones, payload.spelling, payload.naming, payload.key)


@router.get("", response_model=DictionaryResponse)
def dictionary() -> DictionaryResponse:
    entries = [
        DictionaryEntry(name=name, quality=quality, quality_label=QUALITY_LABELS_RO[quality], voicing_count=count)
        for name, quality, count in dictionary_entries()
    ]
    qualities = [DictionaryEntry(name=q, quality=q, quality_label=QUALITY_LABELS_RO[q], voicing_count=0) for q in DICTIONARY_QUALITIES]
    return DictionaryResponse(roots=list(DICTIONARY_ROOTS), qualities=qualities, entries=entries)


@router.get("/{chord_name:path}", response_model=ChordInfoOut)
def get_chord(chord_name: str, naming: NamingOption = Query("standard")) -> ChordInfoOut:
    try:
        info = chord_info(chord_name)
    except ChordParseError as exc:
        raise AppError(404, "unsupported_chord", f"Acord nesuportat: {exc.reason}.", {"label": chord_name}) from exc
    system = NamingSystem(naming)
    return ChordInfoOut(
        name=info.name,
        display=render_chord(info.name, system),
        root=info.root,
        quality=info.quality,
        quality_label=info.quality_label,
        notes=info.notes,
        intervals=info.intervals,
        bass=info.bass,
        voicings=[
            VoicingOut(
                frets=list(v.frets),
                fingers=list(v.fingers) if v.fingers else None,
                base_fret=v.base_fret,
                barre_fret=v.barre_fret,
                source=v.source,
                shape=v.shape,
            )
            for v in info.voicings
        ],
    )
