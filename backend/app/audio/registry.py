"""Registry of analysis methods and the stable `analyze_audio` entry point.

A method is either a self-contained `Analyzer` or a `ChordRecognizer`, which is run inside the
full pipeline. To add a model, implement `ChordRecognizer` (see types.py) in a new module and
register it here; the API, the UI and the stored provenance pick it up automatically.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.audio import ingest, pipeline
from app.audio.baseline import ChromaTemplateAnalyzer
from app.audio.chords_btc import BtcChordRecognizer
from app.audio.chords_lv import LvChordiaRecognizer
from app.audio.types import AnalysisResult, Analyzer, AnalyzerUnavailable, ChordRecognizer, ProgressCallback

RECOGNIZERS: dict[str, ChordRecognizer] = {r.method.name: r for r in (LvChordiaRecognizer(), BtcChordRecognizer())}
ANALYZERS: dict[str, Analyzer | ChordRecognizer] = {
    **RECOGNIZERS,
    ChromaTemplateAnalyzer.method.name: ChromaTemplateAnalyzer(),
}


def default_method() -> str:
    """The most accurate method that is actually installed."""
    return next((name for name, analyzer in ANALYZERS.items() if analyzer.available()[0]), ChromaTemplateAnalyzer.method.name)


def get_analyzer(name: str | None = None) -> Analyzer | ChordRecognizer:
    analyzer = ANALYZERS.get(name or default_method())
    if analyzer is None:
        raise AnalyzerUnavailable(f"Metoda de analiză „{name}” nu există.")
    return analyzer


def analyze_audio(
    audio_path: str,
    method: str | None = None,
    progress: ProgressCallback | None = None,
    max_seconds: float | None = None,
    options: pipeline.PipelineOptions | None = None,
    workdir: Path | None = None,
) -> AnalysisResult:
    """Analyze an audio file the user is entitled to process and return estimated chords."""
    analyzer = get_analyzer(method)
    if isinstance(analyzer, ChromaTemplateAnalyzer):
        if workdir is not None and ingest.ffmpeg_available():  # also accept formats libsndfile cannot read
            audio = ingest.ingest(Path(audio_path), workdir / "mix.wav", max_seconds)
            result = analyzer.analyze(str(audio.path), progress=progress)
            if audio.truncated:
                result.warnings.append(f"Au fost analizate doar primele {int(audio.duration_seconds)} secunde din {int(audio.source_duration_seconds)}.")
            return result
        return analyzer.analyze(audio_path, progress=progress, max_seconds=max_seconds)
    ok, reason = analyzer.available()
    if not ok:
        raise AnalyzerUnavailable(reason)
    options = options or pipeline.PipelineOptions()
    if workdir is not None:
        return pipeline.run(analyzer, Path(audio_path), workdir, options, progress, max_seconds)  # type: ignore[arg-type]
    with tempfile.TemporaryDirectory() as folder:
        return pipeline.run(analyzer, Path(audio_path), Path(folder), options, progress, max_seconds)  # type: ignore[arg-type]
