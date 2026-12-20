"""Analyzer registry and the stable `analyze_audio` entry point.

To add a pretrained model later, implement the `Analyzer` protocol (see types.py) in a new
module, register it in `ANALYZERS`, and it becomes selectable without other changes.
"""

from __future__ import annotations

from app.audio.baseline import ChromaTemplateAnalyzer
from app.audio.types import AnalysisResult, Analyzer, AnalyzerUnavailable, ProgressCallback

ANALYZERS: dict[str, Analyzer] = {
    ChromaTemplateAnalyzer.method.name: ChromaTemplateAnalyzer(),
}
DEFAULT_ANALYZER = ChromaTemplateAnalyzer.method.name


def get_analyzer(name: str | None = None) -> Analyzer:
    analyzer = ANALYZERS.get(name or DEFAULT_ANALYZER)
    if analyzer is None:
        raise AnalyzerUnavailable(f"Metoda de analiză „{name}” nu există.")
    return analyzer


def analyze_audio(
    audio_path: str, method: str | None = None, progress: ProgressCallback | None = None, max_seconds: float | None = None
) -> AnalysisResult:
    """Analyze an audio file the user is entitled to process and return estimated chords."""
    return get_analyzer(method).analyze(audio_path, progress=progress, max_seconds=max_seconds)
