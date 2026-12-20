"""The full analysis: ingest -> separate -> beats -> chords -> lyrics.

Stages are independent and talk through the dataclasses in `types.py`. To replace a model,
register another recognizer in `registry.py`, or pass a different `Separator`/`Transcriber`.
A stage that is missing or fails costs only its own output; the reason is added to the
result's warnings. Only ingestion and chord recognition are mandatory.
"""

from __future__ import annotations

import gc
import logging
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from app.audio import ingest as ingest_mod
from app.audio import keys, rhythm
from app.audio.lyrics import Transcriber, WhisperTranscriber
from app.audio.separation import DemucsSeparator, Separator, Stems
from app.audio.types import (
    AnalysisResult,
    AnalyzerUnavailable,
    AudioDecodeError,
    ChordComparison,
    ChordRecognizer,
    EstimatedChord,
    Lyrics,
    ProgressCallback,
    Rhythm,
)

logger = logging.getLogger("chordcraft.audio")

# Bump when results would change, so stored analyses are not reused.
PIPELINE_VERSION = "1"


@dataclass
class PipelineOptions:
    separate: bool = True  # isolate the voice first; lyrics are far better with it
    lyrics: bool = True
    lyrics_model: str = "small"
    language: str | None = None  # ISO 639-1; None = detect
    # "mix" or "instrumental". Removing the voice did not improve chords in our measurements.
    chord_source: str = "mix"
    compare: bool = False  # also recognise chords on the other source

    @property
    def needs_stems(self) -> bool:
        return self.separate and (self.lyrics or self.compare or self.chord_source == "instrumental")

    def cache_token(self) -> str:
        return ";".join(f"{k}={v}" for k, v in sorted(asdict(self).items()))


class _Progress:
    """Maps each stage's own 0..1 progress onto its share of the whole job."""

    # Relative cost per stage, from timings on a 6-core laptop CPU (docs/AUDIO_ENGINE.md).
    WEIGHTS = {"decoding": 2, "separating": 68, "tempo": 5, "chords": 9, "comparing": 9, "lyrics": 18}

    def __init__(self, stages: list[str], callback: ProgressCallback | None) -> None:
        self.stages, self.callback = stages, callback
        self.total = sum(self.WEIGHTS[s] for s in stages)

    def __call__(self, stage: str, fraction: float = 0.0) -> None:
        if self.callback and stage in self.stages:
            done = sum(self.WEIGHTS[s] for s in self.stages[: self.stages.index(stage)])
            self.callback(stage, min(0.99, (done + self.WEIGHTS[stage] * fraction) / self.total))


def agreement(a: list[EstimatedChord], b: list[EstimatedChord], duration: float) -> float:
    """Share of the recording where both chord lists say the same thing."""
    shared, j = 0.0, 0
    for event in a:
        while j < len(b) and b[j].end <= event.start:
            j += 1
        k = j
        while k < len(b) and b[k].start < event.end:
            if b[k].chord == event.chord:
                shared += min(event.end, b[k].end) - max(event.start, b[k].start)
            k += 1
    return round(max(0.0, min(1.0, shared / max(duration, 1e-9))), 3)


def _respell(events: list[EstimatedChord], key: keys.Key | None) -> None:
    for event in events:
        event.chord = keys.spell(event.chord, key)
        event.guess = keys.spell(event.guess, key) if event.guess else None


def run(
    recognizer: ChordRecognizer,
    source: Path,
    workdir: Path,
    options: PipelineOptions,
    progress: ProgressCallback | None = None,
    max_seconds: float | None = None,
    separator: Separator | None = None,
    transcriber: Transcriber | None = None,
    beat_tracker: Callable[[str], Rhythm] = rhythm.track,
) -> AnalysisResult:
    separator = separator or DemucsSeparator()
    transcriber = transcriber or WhisperTranscriber(options.lyrics_model)
    warnings: list[str] = []
    timings: dict[str, float] = {}
    if not ingest_mod.ffmpeg_available():
        raise AnalyzerUnavailable("FFmpeg nu este instalat sau nu este în PATH. Instalează: winget install Gyan.FFmpeg")

    stages = ["decoding", *(["separating"] if options.needs_stems else []), "tempo", "chords"]
    stages += [*(["comparing"] if options.needs_stems and options.compare else []), *(["lyrics"] if options.lyrics else [])]
    report = _Progress(stages, progress)

    def timed(stage: str, work: Callable[[], object]) -> object:
        report(stage)
        started = time.perf_counter()
        try:
            return work()
        finally:
            timings[stage] = round(time.perf_counter() - started, 1)
            logger.info("Stage %s took %.1f s", stage, timings[stage])
            gc.collect()  # release the stage's model before the next one loads

    def optional(stage: str, message: str, work: Callable[[], object]) -> object | None:
        try:
            return timed(stage, work)
        except AnalyzerUnavailable as exc:
            warnings.append(f"{message} {exc}")
        except Exception as exc:
            logger.exception("Optional stage %s failed", stage)
            warnings.append(f"{message} ({type(exc).__name__})")
        return None

    audio = timed("decoding", lambda: ingest_mod.ingest(source, workdir / "mix.wav", max_seconds))
    assert isinstance(audio, ingest_mod.IngestedAudio)
    duration = audio.duration_seconds
    if audio.truncated:
        warnings.append(f"Au fost analizate doar primele {int(duration)} secunde din {int(audio.source_duration_seconds)}.")

    stems: Stems | None = None
    if options.needs_stems:
        stems = optional(  # type: ignore[assignment]
            "separating", "Separarea vocii nu a reușit; s-a folosit înregistrarea originală.",
            lambda: separator.separate(audio.path, workdir, lambda f: report("separating", f)),
        )
    beats: Rhythm | None = optional("tempo", "Tempo-ul nu a putut fi detectat.", lambda: beat_tracker(str(audio.path)))  # type: ignore[assignment]

    use_stem = stems is not None and options.chord_source == "instrumental"
    tracks = {"mix": audio.path, **({"instrumental": stems.instrumental} if stems else {})}
    main_source = "instrumental" if use_stem else "mix"

    def recognize(name: str) -> list[EstimatedChord]:
        found = recognizer.recognize(str(tracks[name]), duration)
        return rhythm.align_chords(found, beats) if beats else found

    events: list[EstimatedChord] = timed("chords", lambda: recognize(main_source))  # type: ignore[assignment]
    if not events:
        raise AudioDecodeError("Nu s-a putut extrage niciun acord din înregistrare.")
    key, key_confidence = keys.estimate_key(events)
    _respell(events, key)
    comparison = None
    if stems and options.compare:
        other = "mix" if main_source == "instrumental" else "instrumental"
        alternative: list[EstimatedChord] | None = optional("comparing", "Comparația dintre surse nu a reușit.", lambda: recognize(other))  # type: ignore[assignment]
        if alternative is not None:
            _respell(alternative, key)
            comparison = ChordComparison(other, alternative, agreement(events, alternative, duration))

    lyrics: Lyrics | None = None
    if options.lyrics:
        if stems and not stems.has_vocals:
            warnings.append("Nu s-a detectat voce, deci nu s-au transcris versuri.")
        else:
            voice = stems.vocals if stems else audio.path
            lyrics = optional(  # type: ignore[assignment]
                "lyrics", "Versurile nu au putut fi transcrise.",
                lambda: transcriber.transcribe(str(voice), duration, options.language, lambda f: report("lyrics", f)),
            )
            if lyrics and not lyrics.lines:
                warnings.append("Nu s-au putut distinge versuri în înregistrare.")
            elif lyrics:
                warnings.append("Versurile sunt transcrise automat din înregistrare și pot conține greșeli; verifică-le înainte de salvare.")

    uncertain = sum(e.end - e.start for e in events if e.uncertain)
    if uncertain > 0.02 * duration:
        warnings.append(f"Pentru {round(100 * uncertain / duration)}% din durată modelul nu a fost suficient de sigur; acolo nu este afișat niciun acord.")
    return AnalysisResult(
        method=recognizer.method,
        duration_seconds=round(duration, 3),
        events=events,
        key=keys.label(key),
        key_confidence=key_confidence,
        tempo_bpm=beats.tempo_bpm if beats else None,
        warnings=warnings,
        rhythm=beats,
        lyrics=lyrics,
        chord_source=main_source,
        comparison=comparison,
        metadata={
            "pipeline_version": PIPELINE_VERSION,
            "separator": separator.name if stems else None,
            "vocal_ratio": round(stems.vocal_ratio, 3) if stems else None,
            "stage_seconds": timings,
        },
    )
