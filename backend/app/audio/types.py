"""Stable data types for the audio-analysis subsystem.

Any analyzer (the classical baseline today, a pretrained model later) implements the
`Analyzer` protocol and returns an `AnalysisResult`, so the rest of the application does
not change when a better model is introduced.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Literal, Protocol

ProgressCallback = Callable[[str, float], None]


@dataclass
class AnalysisMethod:
    name: str
    version: str
    kind: Literal["model", "baseline"]
    description: str
    confidence_meaning: str | None  # what the confidence numbers represent (None = no scores)


@dataclass
class EstimatedChord:
    chord: str  # chord label, or "N" for no chord
    start: float
    end: float
    confidence: float | None
    # True when sound is present but the recognizer could not name a chord reliably.
    uncertain: bool = False
    # The likeliest chord of an uncertain segment: offered for review, never shown as a result.
    guess: str | None = None
    # Bar and beat (1-based) where the chord starts, when downbeats are known.
    bar: int | None = None
    beat: int | None = None


@dataclass
class Beat:
    time: float
    bar: int | None = None
    position: int | None = None  # 1 = downbeat


@dataclass
class TempoChange:
    start: float
    bpm: float


@dataclass
class Rhythm:
    tempo_bpm: float | None
    beats_per_bar: int | None  # None when no metre clearly dominates
    beats: list[Beat]
    tempo_changes: list[TempoChange]
    tracker: str


@dataclass
class LyricWord:
    text: str
    start: float
    end: float
    probability: float | None = None


@dataclass
class LyricLine:
    text: str
    start: float
    end: float
    words: list[LyricWord] = field(default_factory=list)


@dataclass
class Lyrics:
    language: str | None
    language_probability: float | None  # None when the user chose the language
    lines: list[LyricLine]
    transcriber: str


@dataclass
class ChordComparison:
    """The same recognizer run on the other audio source, for checking one against the other."""

    source: str
    events: list[EstimatedChord]
    agreement: float  # share of the time where both sources give the same chord


@dataclass
class AnalysisResult:
    method: AnalysisMethod
    duration_seconds: float
    events: list[EstimatedChord]
    key: str | None = None
    key_confidence: float | None = None
    tempo_bpm: float | None = None
    warnings: list[str] = field(default_factory=list)
    rhythm: Rhythm | None = None
    lyrics: Lyrics | None = None
    chord_source: str = "mix"  # "mix" or "instrumental"
    comparison: ChordComparison | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AnalyzerUnavailable(RuntimeError):
    """The analyzer's dependencies are not installed or cannot run here."""


class AudioDecodeError(ValueError):
    """The file could not be decoded as audio."""


class ChordRecognizer(Protocol):
    """Names the chords of one audio file. Beats, key and spelling are added by the pipeline."""

    method: AnalysisMethod

    def available(self) -> tuple[bool, str | None]: ...

    def recognize(self, audio_path: str, duration: float) -> list[EstimatedChord]: ...


class Analyzer(Protocol):
    """A self-contained method that produces a whole result on its own."""

    method: AnalysisMethod

    def available(self) -> tuple[bool, str | None]: ...

    def analyze(self, audio_path: str, progress: ProgressCallback | None = None, max_seconds: float | None = None) -> AnalysisResult: ...
