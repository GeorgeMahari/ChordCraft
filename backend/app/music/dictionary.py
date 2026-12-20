"""Guitar chord dictionary: chord tones and fingerings for standard tuning.

Voicings come from two sources, both labeled in the API:
- "curated": standard open-position shapes with conventional finger suggestions.
- "movable": barre shapes (E-shape rooted on the 6th string, A-shape on the 5th)
  transposed along the neck.

Every voicing is checked by `voicing_matches()` — the sounding notes must be chord tones,
include the root, and omit at most the fifth — and the test suite asserts this for the
whole dictionary. Chords with no voicing return their notes and an empty voicing list,
so the UI can say a fingering has not been provided yet rather than inventing one.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.music.theory import (
    QUALITY_INTERVALS,
    QUALITY_LABELS_RO,
    SHARP_NAMES,
    ParsedChord,
    chord_pitch_classes,
    parse_chord,
    spell_chord,
)

STANDARD_TUNING = (4, 9, 2, 7, 11, 4)  # E A D G B E (low to high)
MUTED = -1

# Qualities listed in the browsable dictionary.
DICTIONARY_QUALITIES = ("", "m", "7", "maj7", "m7", "sus2", "sus4", "7sus4", "dim", "dim7", "m7b5", "aug", "add9", "6", "m6", "9", "5")
DICTIONARY_ROOTS = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")


@dataclass(frozen=True)
class Voicing:
    frets: tuple[int, ...]  # low E -> high e; -1 = muted, 0 = open
    fingers: tuple[int, ...] | None  # 0 = no finger; None = no suggestion available
    source: str  # "curated" | "movable"
    shape: str
    barre_fret: int | None = None

    @property
    def base_fret(self) -> int:
        fretted = [f for f in self.frets if f > 0]
        if not fretted or max(fretted) <= 4:
            return 1
        return min(fretted)


# Open-position shapes, keyed by canonical label (root spelled with sharps).
_CURATED: dict[str, list[tuple[tuple[int, ...], tuple[int, ...] | None]]] = {
    "C": [((-1, 3, 2, 0, 1, 0), (0, 3, 2, 0, 1, 0))],
    "D": [((-1, -1, 0, 2, 3, 2), (0, 0, 0, 1, 3, 2))],
    "E": [((0, 2, 2, 1, 0, 0), (0, 2, 3, 1, 0, 0))],
    "G": [((3, 2, 0, 0, 0, 3), (2, 1, 0, 0, 0, 3)), ((3, 2, 0, 0, 3, 3), (2, 1, 0, 0, 3, 4))],
    "A": [((-1, 0, 2, 2, 2, 0), (0, 0, 1, 2, 3, 0))],
    "Am": [((-1, 0, 2, 2, 1, 0), (0, 0, 2, 3, 1, 0))],
    "Em": [((0, 2, 2, 0, 0, 0), (0, 2, 3, 0, 0, 0))],
    "Dm": [((-1, -1, 0, 2, 3, 1), (0, 0, 0, 2, 3, 1))],
    "C7": [((-1, 3, 2, 3, 1, 0), (0, 3, 2, 4, 1, 0))],
    "D7": [((-1, -1, 0, 2, 1, 2), (0, 0, 0, 2, 1, 3))],
    "E7": [((0, 2, 0, 1, 0, 0), (0, 2, 0, 1, 0, 0))],
    "G7": [((3, 2, 0, 0, 0, 1), (3, 2, 0, 0, 0, 1))],
    "A7": [((-1, 0, 2, 0, 2, 0), (0, 0, 2, 0, 3, 0))],
    "B7": [((-1, 2, 1, 2, 0, 2), (0, 2, 1, 3, 0, 4))],
    "Am7": [((-1, 0, 2, 0, 1, 0), (0, 0, 2, 0, 1, 0))],
    "Em7": [((0, 2, 0, 0, 0, 0), (0, 2, 0, 0, 0, 0))],
    "Dm7": [((-1, -1, 0, 2, 1, 1), (0, 0, 0, 2, 1, 1))],
    "Cmaj7": [((-1, 3, 2, 0, 0, 0), (0, 3, 2, 0, 0, 0))],
    "Dmaj7": [((-1, -1, 0, 2, 2, 2), (0, 0, 0, 1, 1, 1))],
    "Emaj7": [((0, 2, 1, 1, 0, 0), (0, 3, 1, 2, 0, 0))],
    "Fmaj7": [((-1, -1, 3, 2, 1, 0), (0, 0, 3, 2, 1, 0))],
    "Gmaj7": [((3, 2, 0, 0, 0, 2), (3, 2, 0, 0, 0, 1))],
    "Amaj7": [((-1, 0, 2, 1, 2, 0), (0, 0, 2, 1, 3, 0))],
    "Dsus2": [((-1, -1, 0, 2, 3, 0), (0, 0, 0, 1, 3, 0))],
    "Dsus4": [((-1, -1, 0, 2, 3, 3), (0, 0, 0, 1, 3, 4))],
    "Asus2": [((-1, 0, 2, 2, 0, 0), (0, 0, 1, 2, 0, 0))],
    "Asus4": [((-1, 0, 2, 2, 3, 0), (0, 0, 1, 2, 3, 0))],
    "Esus4": [((0, 2, 2, 2, 0, 0), (0, 2, 3, 4, 0, 0))],
    "Cadd9": [((-1, 3, 2, 0, 3, 0), (0, 2, 1, 0, 3, 0))],
    "Bdim": [((-1, 2, 3, 4, 3, -1), (0, 1, 2, 4, 3, 0))],
    "Caug": [((-1, 3, 2, 1, 1, 0), None)],
    # Common slash chords (bass note on the lowest sounding string).
    "C/G": [((3, 3, 2, 0, 1, 0), (3, 4, 2, 0, 1, 0))],
    "C/E": [((0, 3, 2, 0, 1, 0), (0, 3, 2, 0, 1, 0))],
    "D/F#": [((2, 0, 0, 2, 3, 2), (1, 0, 0, 2, 4, 3))],
    "G/B": [((-1, 2, 0, 0, 0, 3), (0, 1, 0, 0, 0, 3))],
    "Am/G": [((3, 0, 2, 2, 1, 0), (4, 0, 2, 3, 1, 0))],
}

# Movable shapes: (relative frets, fingers or None). Relative fret 0 = barre fret.
_E_SHAPES: dict[str, tuple[tuple[int, ...], tuple[int, ...] | None]] = {
    "": ((0, 2, 2, 1, 0, 0), (1, 3, 4, 2, 1, 1)),
    "m": ((0, 2, 2, 0, 0, 0), (1, 3, 4, 1, 1, 1)),
    "7": ((0, 2, 0, 1, 0, 0), (1, 3, 1, 2, 1, 1)),
    "m7": ((0, 2, 0, 0, 0, 0), (1, 3, 1, 1, 1, 1)),
    "maj7": ((0, 2, 1, 1, 0, 0), (1, 4, 2, 3, 1, 1)),
    "sus4": ((0, 2, 2, 2, 0, 0), (1, 2, 3, 4, 1, 1)),
    "5": ((0, 2, 2, -1, -1, -1), (1, 3, 4, 0, 0, 0)),
}
_A_SHAPES: dict[str, tuple[tuple[int, ...], tuple[int, ...] | None]] = {
    "": ((-1, 0, 2, 2, 2, 0), (0, 1, 3, 3, 3, 1)),
    "m": ((-1, 0, 2, 2, 1, 0), (0, 1, 3, 4, 2, 1)),
    "7": ((-1, 0, 2, 0, 2, 0), (0, 1, 3, 1, 4, 1)),
    "m7": ((-1, 0, 2, 0, 1, 0), (0, 1, 3, 1, 2, 1)),
    "maj7": ((-1, 0, 2, 1, 2, 0), (0, 1, 3, 2, 4, 1)),
    "sus2": ((-1, 0, 2, 2, 0, 0), (0, 1, 3, 4, 1, 1)),
    "sus4": ((-1, 0, 2, 2, 3, 0), (0, 1, 2, 3, 4, 1)),
    "m7b5": ((-1, 0, 1, 0, 1, -1), (0, 1, 3, 2, 4, 0)),
    "dim7": ((-1, 0, 1, 2, 1, 2), None),
    "5": ((-1, 0, 2, 2, -1, -1), (0, 1, 3, 4, 0, 0)),
}


def sounding_pitch_classes(frets: tuple[int, ...], tuning: tuple[int, ...] = STANDARD_TUNING) -> list[int]:
    return [(open_pc + fret) % 12 for open_pc, fret in zip(tuning, frets) if fret >= 0]


def voicing_matches(chord: ParsedChord, frets: tuple[int, ...]) -> bool:
    """True if the voicing plays only chord tones, includes the root, and omits at most the fifth."""
    sounding = set(sounding_pitch_classes(frets))
    tones = set(chord_pitch_classes(chord))
    if not sounding or not sounding <= tones or chord.root not in sounding:
        return False
    missing = tones - sounding
    fifth = (chord.root + 7) % 12
    return not missing or missing == {fifth}


def _movable(chord: ParsedChord) -> list[Voicing]:
    voicings: list[Voicing] = []
    for shape_name, shapes, string_pc in (("E", _E_SHAPES, 4), ("A", _A_SHAPES, 9)):
        if chord.quality not in shapes:
            continue
        relative, fingers = shapes[chord.quality]
        barre = (chord.root - string_pc) % 12
        if barre == 0:
            continue  # the open shape itself; covered by curated voicings
        frets = tuple(MUTED if f < 0 else f + barre for f in relative)
        voicings.append(Voicing(frets, fingers, "movable", f"Formă {shape_name} (barré)", barre))
    return voicings


def voicings_for(label: str) -> list[Voicing]:
    """Verified voicings for a chord (slash chords: only voicings with the bass lowest)."""
    chord = parse_chord(label)
    key = f"{SHARP_NAMES[chord.root]}{chord.quality}"
    if chord.bass is not None:
        key += f"/{SHARP_NAMES[chord.bass]}"
    candidates = [Voicing(frets, fingers, "curated", "Poziție deschisă") for frets, fingers in _CURATED.get(key, [])]
    candidates += _movable(chord)
    result: list[Voicing] = []
    for voicing in candidates:
        if not voicing_matches(chord, voicing.frets):
            continue
        if chord.bass is not None:
            lowest = next(((p + f) % 12 for p, f in zip(STANDARD_TUNING, voicing.frets) if f >= 0), None)
            if lowest != chord.bass:
                continue
        result.append(voicing)
    return result


@dataclass(frozen=True)
class ChordInfo:
    name: str
    root: str
    quality: str
    quality_label: str
    notes: list[str]
    intervals: list[int]
    voicings: list[Voicing]
    bass: str | None


def chord_info(label: str) -> ChordInfo:
    chord = parse_chord(label)
    notes = spell_chord(chord)
    return ChordInfo(
        name=chord.label(),
        root=chord.root_text,
        quality=chord.quality,
        quality_label=QUALITY_LABELS_RO.get(chord.quality, chord.quality),
        notes=notes,
        intervals=list(QUALITY_INTERVALS[chord.quality]),
        voicings=voicings_for(label),
        bass=chord.bass_text,
    )


def dictionary_entries() -> list[tuple[str, str, int]]:
    """(name, canonical quality, voicing count) for every browsable dictionary chord."""
    entries = []
    for root in DICTIONARY_ROOTS:
        for quality in DICTIONARY_QUALITIES:
            name = f"{root}{quality}"
            entries.append((name, quality, len(voicings_for(name))))
    return entries

