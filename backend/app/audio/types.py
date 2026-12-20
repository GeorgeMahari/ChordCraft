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


@dataclass
class AnalysisResult:
    method: AnalysisMethod
    duration_seconds: float
    events: list[EstimatedChord]
    key: str | None = None
    key_confidence: float | None = None
    tempo_bpm: float | None = None
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AnalyzerUnavailable(RuntimeError):
    """The analyzer's dependencies are not installed or cannot run here."""


class AudioDecodeError(ValueError):
    """The file could not be decoded as audio."""


class Analyzer(Protocol):
    method: AnalysisMethod

    def available(self) -> tuple[bool, str | None]: ...

    def analyze(self, audio_path: str, progress: ProgressCallback | None = None, max_seconds: float | None = None) -> AnalysisResult: ...
