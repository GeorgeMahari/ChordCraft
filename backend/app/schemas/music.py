from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import NamingOption, SpellingOption, StrictInput


class TransposeRequest(StrictInput):
    chords: list[str] = Field(min_length=1, max_length=500)
    semitones: int = Field(ge=-48, le=48)
    spelling: SpellingOption = "auto"
    naming: NamingOption = "standard"
    key: str | None = Field(default=None, max_length=16)


class TransposedChord(BaseModel):
    original: str
    result: str
    display: str
    supported: bool
    error: str | None = None


class TransposeResponse(BaseModel):
    results: list[TransposedChord]
    key: str | None


class RenderSheetRequest(StrictInput):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    text: str = Field(max_length=100_000)
    semitones: int = Field(default=0, ge=-48, le=48)
    spelling: SpellingOption = "auto"
    naming: NamingOption = "standard"
    key: str | None = Field(default=None, max_length=16)


class SegmentOut(BaseModel):
    text: str
    chord: bool = False
    value: str | None = None


class SheetLineOut(BaseModel):
    kind: str
    text: str
    segments: list[SegmentOut]
    section: str | None
    time: float | None = None


class SectionOut(BaseModel):
    title: str
    start_line: int
    line_count: int


class SheetView(BaseModel):
    semitones: int
    key: str | None
    lines: list[SheetLineOut]
    sections: list[SectionOut]
    chords: list[str]
    chords_display: list[str]
    unsupported_chords: list[str]


class VoicingOut(BaseModel):
    frets: list[int]
    fingers: list[int] | None
    base_fret: int
    barre_fret: int | None
    source: str
    shape: str


class ChordInfoOut(BaseModel):
    name: str
    display: str
    root: str
    quality: str
    quality_label: str
    notes: list[str]
    intervals: list[int]
    bass: str | None
    voicings: list[VoicingOut]


class DictionaryEntry(BaseModel):
    name: str
    quality: str
    quality_label: str
    voicing_count: int


class DictionaryResponse(BaseModel):
    roots: list[str]
    qualities: list[DictionaryEntry]
    entries: list[DictionaryEntry]
