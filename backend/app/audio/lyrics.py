"""Transcription of the user's own recording into timed lyric lines.

Words come only from the audio that was analysed; nothing is looked up online.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable, Iterable
from typing import Protocol

from app.audio.types import AnalyzerUnavailable, Lyrics, LyricLine, LyricWord

MAX_LINE_CHARS = 52
LINE_GAP_SECONDS = 0.9


class Transcriber(Protocol):
    name: str

    def available(self) -> tuple[bool, str | None]: ...

    def transcribe(self, audio_path: str, duration: float, language: str | None = None, progress: Callable[[float], None] | None = None) -> Lyrics: ...


class WhisperTranscriber:
    """faster-whisper (CTranslate2, MIT) with 8-bit weights on CPU."""

    MODELS = ("small", "large-v3-turbo")  # fast default; slower and more accurate

    def __init__(self, model: str = "small") -> None:
        self.name = f"whisper-{model}"
        self.model = model

    def available(self) -> tuple[bool, str | None]:
        if importlib.util.find_spec("faster_whisper") is None:
            return False, "faster-whisper nu este instalat. Rulează: pip install -r backend/requirements-ml.txt"
        return True, None

    def transcribe(self, audio_path: str, duration: float, language: str | None = None, progress: Callable[[float], None] | None = None) -> Lyrics:
        ok, reason = self.available()
        if not ok:
            raise AnalyzerUnavailable(reason)
        from app.audio.models import configure_model_cache

        configure_model_cache()
        from faster_whisper import WhisperModel

        model = WhisperModel(self.model, device="auto", compute_type="int8")
        segments, info = model.transcribe(
            audio_path,
            language=language,
            beam_size=5,
            word_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 1000, "speech_pad_ms": 400, "threshold": 0.35},
            # Each window is independent: otherwise one mistake can repeat through the whole song.
            condition_on_previous_text=False,
            hallucination_silence_threshold=2.0,
        )
        lines: list[LyricLine] = []
        for segment in segments:
            if progress:
                progress(min(1.0, segment.end / max(duration, 1e-6)))
            if segment.no_speech_prob > 0.8 and segment.avg_logprob < -1.0:
                continue
            words = [
                LyricWord(w.word.strip(), round(float(w.start), 3), round(float(w.end), 3), round(float(w.probability), 3))
                for w in segment.words or [] if w.word.strip()
            ]
            lines.extend(split_lines(words))
        return Lyrics(
            language=info.language,
            language_probability=round(float(info.language_probability), 3) if language is None else None,
            lines=drop_loops(lines),
            transcriber=self.name,
        )


def split_lines(words: Iterable[LyricWord]) -> list[LyricLine]:
    """Break words into singable lines at pauses, sentence ends and a maximum width."""
    lines: list[LyricLine] = []
    current: list[LyricWord] = []

    def flush() -> None:
        if current:
            lines.append(LyricLine(" ".join(w.text for w in current), current[0].start, current[-1].end, list(current)))
            current.clear()

    for word in words:
        if current:
            width = sum(len(w.text) + 1 for w in current)
            pause = word.start - current[-1].end
            sentence_end = current[-1].text[-1] in ".!?…"
            clause_end = current[-1].text[-1] in ",;:" and width > MAX_LINE_CHARS * 0.6
            if pause >= LINE_GAP_SECONDS and len(current) <= 2 and not sentence_end and word.text[0].islower():
                # Whisper often places the first word of a phrase before the pause ("It ... starts
                # with"). Keep the phrase together and move the stray word next to the rest.
                for offset, stray in enumerate(reversed(current), 1):
                    stray.end = max(0.0, round(word.start - 0.2 * (offset - 1), 3))
                    stray.start = max(0.0, round(stray.end - 0.2, 3))
            elif pause >= LINE_GAP_SECONDS or sentence_end or clause_end or width + len(word.text) > MAX_LINE_CHARS:
                flush()
        current.append(word)
    flush()
    return lines


def drop_loops(lines: list[LyricLine], limit: int = 4) -> list[LyricLine]:
    """Cut identical lines repeated back to back beyond `limit`: a typical Whisper failure, not singing."""
    kept: list[LyricLine] = []
    run = 0
    for line in lines:
        run = run + 1 if kept and kept[-1].text.casefold() == line.text.casefold() else 1
        if run <= limit:
            kept.append(line)
    return kept
