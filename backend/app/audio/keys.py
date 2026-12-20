"""Key estimation from the recognised chords, and enharmonic spelling that fits the key."""

from __future__ import annotations

from app.audio.baseline import _estimate_key
from app.audio.types import EstimatedChord
from app.music.theory import Key, Spelling, _names_for, chord_pitch_classes, key_label, parse_chord


def estimate_key(events: list[EstimatedChord]) -> tuple[Key | None, float | None]:
    """Correlate a duration-weighted chord-tone histogram with the Krumhansl key profiles."""
    import numpy as np

    histogram = np.zeros(12)
    for event in events:
        if event.chord == "N":
            continue
        seconds = event.end - event.start
        for pitch_class in chord_pitch_classes(event.chord):
            histogram[pitch_class] += seconds
        histogram[parse_chord(event.chord).root] += seconds
    if np.count_nonzero(histogram) < 4 or np.ptp(histogram) == 0:
        return None, None
    key, correlation = _estimate_key(np, histogram[:, None])
    return key, round(correlation, 3)


def spell(label: str, key: Key | None) -> str:
    """Rewrite a sharp-spelled label with the note names of the key (D#m in Bb minor -> Ebm)."""
    if label == "N":
        return label
    chord = parse_chord(label)
    names = _names_for(Spelling.AUTO, key, None)
    return names[chord.root] + chord.suffix + (f"/{names[chord.bass]}" if chord.bass is not None else "")


def label(key: Key | None) -> str | None:
    return key_label(key) if key else None
