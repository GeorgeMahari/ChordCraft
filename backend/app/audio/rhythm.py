"""Beats, downbeats, tempo and time signature.

`beat_this` (Foscarin et al., ISMIR 2024, MIT) is used when installed; librosa's beat tracker
is the fallback. On GuitarSet the former is much more accurate, see docs/AUDIO_ENGINE.md.
"""

from __future__ import annotations

import bisect
from dataclasses import replace
import importlib.util
import statistics
from collections import Counter

from app.audio.types import Beat, EstimatedChord, Rhythm, TempoChange

# Move a chord boundary onto a beat only when it is already this close (seconds).
MAX_BEAT_DISTANCE = 1.0
SNAP_SECONDS = 0.12
TEMPO_WINDOW_BEATS = 8
TEMPO_CHANGE_RATIO = 0.08


def track(audio_path: str) -> Rhythm:
    if importlib.util.find_spec("beat_this") is not None:
        from app.audio.models import configure_model_cache

        configure_model_cache()
        from beat_this.inference import File2Beats

        import torch

        device = "cuda" if torch.cuda.is_available() else "cpu"
        beats, downbeats = File2Beats("final0", device, False)(audio_path)
        return build(list(map(float, beats)), list(map(float, downbeats)), "beat_this")
    import librosa

    y, sr = librosa.load(audio_path, sr=22050, mono=True)
    _, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    return build(list(map(float, beats)), [], "librosa")


def build(times: list[float], downbeats: list[float], tracker: str) -> Rhythm:
    """Derive bar positions, metre and tempo from raw beat times."""
    starts = sorted({min(range(len(times)), key=lambda i: abs(times[i] - d)) for d in downbeats}) if times else []
    lengths = Counter(b - a for a, b in zip(starts, starts[1:]))
    metre = None
    if lengths:
        common, count = lengths.most_common(1)[0]
        # Report a metre only if it clearly dominates; otherwise it is unknown, not "4/4 by default".
        if 2 <= common <= 12 and count >= 3 and count / sum(lengths.values()) >= 0.7:
            metre = common
    beats: list[Beat] = []
    bar, position = 0, 0
    is_start = set(starts)
    for index, time in enumerate(times):
        if index in is_start:
            bar, position = bar + 1, 1
        elif position:
            position += 1
        beats.append(Beat(round(time, 3), bar or None, position or None))
    intervals = [b - a for a, b in zip(times, times[1:]) if b > a]
    tempo = round(60 / statistics.median(intervals), 1) if len(intervals) >= 4 else None
    return Rhythm(tempo, metre, beats, _tempo_changes(times, tempo), tracker)


def _tempo_changes(times: list[float], tempo: float | None) -> list[TempoChange]:
    """Sustained tempo sections. A single entry means the tempo is stable throughout."""
    size = TEMPO_WINDOW_BEATS
    if len(times) < size + 1 or tempo is None:
        return []
    changes: list[TempoChange] = []
    for start in range(0, len(times) - size, size):
        window = [b - a for a, b in zip(times[start : start + size], times[start + 1 : start + size + 1]) if b > a]
        if not window:
            continue
        bpm = 60 / statistics.median(window)
        # Counting the same pulse twice as fast or slow is not a tempo change.
        bpm = min((bpm, bpm * 2, bpm / 2), key=lambda value: abs(value - (changes[-1].bpm if changes else tempo)))
        if not changes or abs(bpm / changes[-1].bpm - 1) > TEMPO_CHANGE_RATIO:
            changes.append(TempoChange(round(times[start], 3), round(bpm, 1)))
    return changes


def align_chords(events: list[EstimatedChord], rhythm: Rhythm) -> list[EstimatedChord]:
    """Snap chord boundaries to nearby beats and note the bar/beat where each chord starts."""
    times = [b.time for b in rhythm.beats]
    if not times:
        return events

    def nearest(time: float) -> int:
        i = bisect.bisect_left(times, time)
        return min((j for j in (i - 1, i) if 0 <= j < len(times)), key=lambda j: abs(times[j] - time))

    def snap(time: float) -> float:
        beat = times[nearest(time)]
        return beat if abs(beat - time) <= SNAP_SECONDS else time

    result: list[EstimatedChord] = []
    for index, event in enumerate(events):
        start = event.start if index == 0 else snap(event.start)
        end = event.end if index == len(events) - 1 else snap(event.end)
        if end - start <= 0.05:
            continue
        beat = rhythm.beats[nearest(start)]
        # Where no beat was heard (free intro, pause) the chord has no position in a bar.
        bar, position = (beat.bar, beat.position) if abs(beat.time - start) <= MAX_BEAT_DISTANCE else (None, None)
        result.append(replace(event, start=round(start, 3), end=round(end, 3), bar=bar, beat=position))
    return result
