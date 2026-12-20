"""Music theory primitives: pitch classes, chord parsing, transposition and naming.

Pitches are represented as integers 0..11 (C=0, C#=1, ... B=11). Transposition always
works on parsed chord structures — never on raw string replacement — and preserves the
original quality/extension text exactly as written (Am7 stays "m7", not "min7").

Public API:
    parse_chord(label) -> ParsedChord              (raises ChordParseError)
    transpose_chord(label, semitones, spelling)    -> str
    try_transpose(label, semitones, spelling)      -> TransposeOutcome (never raises)
    transpose_progression(labels, semitones, ...)  -> list[TransposeOutcome]
    transpose_key(key, semitones, spelling)        -> str
    render_chord(label_or_parsed, system)          -> str   (standard / latin / german names)
    chord_pitch_classes(label)                     -> list[int]
    canonical_token(label)                         -> str   (spelling-independent search token)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import Enum

# --------------------------------------------------------------------------------------
# Pitch classes and spelling
# --------------------------------------------------------------------------------------

NATURAL_PITCH: dict[str, int] = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SHARP_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
FLAT_NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
# Spelling used in the neutral keys (C major / A minor): the most common guitar names.
COMMON_NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")

# Keys conventionally written with flats (by tonic pitch class).
FLAT_MAJOR_KEYS = frozenset({5, 10, 3, 8, 1})  # F Bb Eb Ab Db
FLAT_MINOR_KEYS = frozenset({2, 7, 0, 5, 10, 3})  # Dm Gm Cm Fm Bbm Ebm


class Spelling(str, Enum):
    """How accidentals are written after transposition."""

    AUTO = "auto"  # key-aware (flats in flat keys, sharps in sharp keys)
    SHARP = "sharp"
    FLAT = "flat"


class NamingSystem(str, Enum):
    """Display conventions for note names."""

    STANDARD = "standard"  # C D E F G A B
    LATIN = "latin"  # Do Re Mi Fa Sol La Si (common in Romania)
    GERMAN = "german"  # ... A H, with B meaning B-flat


LATIN_NAMES = {"C": "Do", "D": "Re", "E": "Mi", "F": "Fa", "G": "Sol", "A": "La", "B": "Si"}


def note_name(pitch_class: int, spelling: Spelling | str = Spelling.SHARP) -> str:
    """Return the name of a pitch class (any integer; reduced modulo 12)."""
    spelling = Spelling(spelling)
    pc = pitch_class % 12
    if spelling is Spelling.FLAT:
        return FLAT_NAMES[pc]
    if spelling is Spelling.SHARP:
        return SHARP_NAMES[pc]
    return COMMON_NAMES[pc]


def parse_note(text: str) -> int:
    """Parse a note name such as 'C', 'F#', 'Bb', 'Cb' or 'E#' into a pitch class."""
    normalized = text.replace("♯", "#").replace("♭", "b")
    match = re.fullmatch(r"([A-G])(#{1,2}|b{1,2})?", normalized)
    if not match:
        raise ChordParseError(text, "Notă invalidă")
    pc = NATURAL_PITCH[match.group(1)]
    accidental = match.group(2) or ""
    pc += accidental.count("#") - accidental.count("b")
    return pc % 12


# --------------------------------------------------------------------------------------
# Chord qualities
# --------------------------------------------------------------------------------------

# Canonical quality -> intervals in semitones above the root (extensions reduced mod 12
# when computing pitch classes). This table defines the set of *supported* chords.
QUALITY_INTERVALS: dict[str, tuple[int, ...]] = {
    "": (0, 4, 7),
    "m": (0, 3, 7),
    "5": (0, 7),
    "6": (0, 4, 7, 9),
    "m6": (0, 3, 7, 9),
    "6/9": (0, 4, 7, 9, 14),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "mmaj7": (0, 3, 7, 11),
    "9": (0, 4, 7, 10, 14),
    "maj9": (0, 4, 7, 11, 14),
    "m9": (0, 3, 7, 10, 14),
    "11": (0, 4, 7, 10, 14, 17),
    "m11": (0, 3, 7, 10, 14, 17),
    "13": (0, 4, 7, 10, 14, 21),
    "maj13": (0, 4, 7, 11, 14, 21),
    "m13": (0, 3, 7, 10, 14, 21),
    "add9": (0, 4, 7, 14),
    "madd9": (0, 3, 7, 14),
    "add11": (0, 4, 7, 17),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "7sus4": (0, 5, 7, 10),
    "7sus2": (0, 2, 7, 10),
    "9sus4": (0, 5, 7, 10, 14),
    "dim": (0, 3, 6),
    "dim7": (0, 3, 6, 9),
    "m7b5": (0, 3, 6, 10),
    "aug": (0, 4, 8),
    "7#5": (0, 4, 8, 10),
    "7b5": (0, 4, 6, 10),
    "7b9": (0, 4, 7, 10, 13),
    "7#9": (0, 4, 7, 10, 15),
}

# Accepted alternative spellings of qualities -> canonical quality.
QUALITY_ALIASES: dict[str, str] = {
    "M": "",
    "maj": "",
    "min": "m",
    "-": "m",
    "M7": "maj7",
    "Maj7": "maj7",
    "ma7": "maj7",
    "Δ": "maj7",
    "Δ7": "maj7",
    "j7": "maj7",
    "min7": "m7",
    "-7": "m7",
    "mM7": "mmaj7",
    "m(maj7)": "mmaj7",
    "minmaj7": "mmaj7",
    "M9": "maj9",
    "Maj9": "maj9",
    "min9": "m9",
    "-9": "m9",
    "min6": "m6",
    "69": "6/9",
    "add2": "add9",
    "2": "add9",
    "madd2": "madd9",
    "sus": "sus4",
    "7sus": "7sus4",
    "°": "dim",
    "o": "dim",
    "°7": "dim7",
    "o7": "dim7",
    "ø": "m7b5",
    "ø7": "m7b5",
    "m7(b5)": "m7b5",
    "min7b5": "m7b5",
    "-7b5": "m7b5",
    "+": "aug",
    "+5": "aug",
    "#5": "aug",
    "aug7": "7#5",
    "+7": "7#5",
    "7+": "7#5",
    "7(b9)": "7b9",
    "7(#9)": "7#9",
}

# Human-readable Romanian labels for canonical qualities (used by the chord dictionary).
QUALITY_LABELS_RO: dict[str, str] = {
    "": "Major",
    "m": "Minor",
    "5": "Power chord (fără terță)",
    "6": "Major cu sextă",
    "m6": "Minor cu sextă",
    "6/9": "Major 6/9",
    "7": "Septimă dominantă",
    "maj7": "Septimă mare (maj7)",
    "m7": "Minor cu septimă",
    "mmaj7": "Minor cu septimă mare",
    "9": "Nonă dominantă",
    "maj9": "Nonă mare",
    "m9": "Minor cu nonă",
    "11": "Undecimă",
    "m11": "Minor cu undecimă",
    "13": "Terțdecimă",
    "maj13": "Terțdecimă mare",
    "m13": "Minor cu terțdecimă",
    "add9": "Major cu nonă adăugată",
    "madd9": "Minor cu nonă adăugată",
    "add11": "Major cu undecimă adăugată",
    "sus2": "Suspendat 2",
    "sus4": "Suspendat 4",
    "7sus4": "Septimă suspendat 4",
    "7sus2": "Septimă suspendat 2",
    "9sus4": "Nonă suspendat 4",
    "dim": "Micșorat (diminished)",
    "dim7": "Septimă micșorată",
    "m7b5": "Semi-micșorat (m7b5)",
    "aug": "Mărit (augmented)",
    "7#5": "Septimă cu cvintă mărită",
    "7b5": "Septimă cu cvintă micșorată",
    "7b9": "Septimă cu nonă micșorată",
    "7#9": "Septimă cu nonă mărită",
}

NO_CHORD_LABELS = frozenset({"N", "N.C.", "NC", "N.C"})


class ChordParseError(ValueError):
    """Raised when a chord label cannot be parsed. The original label is preserved."""

    def __init__(self, label: str, reason: str) -> None:
        super().__init__(f"{reason}: {label!r}")
        self.label = label
        self.reason = reason


@dataclass(frozen=True)
class ParsedChord:
    """A structurally parsed chord.

    `root_text` / `bass_text` keep the spelling as written (normalized to ASCII #/b);
    `suffix` keeps the quality text exactly as written; `quality` is its canonical form.
    """

    root: int
    root_text: str
    suffix: str
    quality: str
    bass: int | None = None
    bass_text: str | None = None

    @property
    def is_minor(self) -> bool:
        intervals = QUALITY_INTERVALS[self.quality]
        return 3 in intervals and 4 not in intervals

    def label(self) -> str:
        bass = f"/{self.bass_text}" if self.bass_text else ""
        return f"{self.root_text}{self.suffix}{bass}"


_ROOT_RE = re.compile(r"^([A-G])(#|b)?")


def _normalize_label(label: str) -> str:
    return label.strip().replace("♯", "#").replace("♭", "b")


def _canonical_quality(suffix: str) -> str | None:
    if suffix in QUALITY_INTERVALS:
        return suffix
    if suffix in QUALITY_ALIASES:
        return QUALITY_ALIASES[suffix]
    # Tolerate parenthesised extensions such as "m(add9)" or "(add9)".
    stripped = suffix.replace("(", "").replace(")", "")
    if stripped != suffix:
        return _canonical_quality(stripped)
    return None


def parse_chord(label: str) -> ParsedChord:
    """Parse a chord label such as 'Am7', 'F#m7b5', 'Bbmaj7', 'C/G' or 'Dsus4'.

    Roots must be uppercase letters A–G (lowercase is rejected so lyrics such as
    "a" are never mistaken for chords). Raises ChordParseError for anything unsupported.
    """
    text = _normalize_label(label)
    if not text:
        raise ChordParseError(label, "Acord gol")
    if len(text) > 24:
        raise ChordParseError(label, "Etichetă de acord prea lungă")
    match = _ROOT_RE.match(text)
    if not match:
        raise ChordParseError(label, "Fundamentală lipsă sau invalidă")
    root_text = match.group(0)
    rest = text[match.end() :]

    bass: int | None = None
    bass_text: str | None = None
    # A slash introduces a bass note unless it belongs to the quality ("6/9").
    if "/" in rest:
        head, _, tail = rest.rpartition("/")
        bass_match = re.fullmatch(r"([A-G])(#|b)?", tail)
        if bass_match and _canonical_quality(head) is not None:
            rest = head
            bass_text = tail
            bass = parse_note(tail)
        elif _canonical_quality(rest) is None:
            raise ChordParseError(label, "Notă de bas invalidă")

    quality = _canonical_quality(rest)
    if quality is None:
        raise ChordParseError(label, "Calitate de acord nesuportată")
    return ParsedChord(
        root=parse_note(root_text),
        root_text=root_text,
        suffix=rest,
        quality=quality,
        bass=bass,
        bass_text=bass_text,
    )


def is_chord(label: str) -> bool:
    try:
        parse_chord(label)
    except ChordParseError:
        return False
    return True


def chord_pitch_classes(label: str | ParsedChord) -> list[int]:
    """Pitch classes of the chord tones in interval order (bass note first if present)."""
    chord = parse_chord(label) if isinstance(label, str) else label
    pcs: list[int] = []
    if chord.bass is not None:
        pcs.append(chord.bass)
    for interval in QUALITY_INTERVALS[chord.quality]:
        pc = (chord.root + interval) % 12
        if pc not in pcs:
            pcs.append(pc)
    return pcs


# Interval (semitones, unreduced) -> number of letter steps above the root.
_INTERVAL_DEGREE_STEPS = {0: 0, 1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 4, 7: 4, 8: 4, 9: 5, 10: 6, 11: 6, 13: 1, 14: 1, 15: 1, 17: 3, 21: 5}
_LETTERS = "CDEFGAB"
_ACCIDENTALS = {0: "", 1: "#", 11: "b"}


def _spell(letter: str, pitch_class: int) -> str:
    offset = (pitch_class - NATURAL_PITCH[letter]) % 12
    if offset in _ACCIDENTALS:
        return letter + _ACCIDENTALS[offset]
    # Double accidentals are shown as their simpler enharmonic (e.g. Bbb -> A) for readability.
    return COMMON_NAMES[pitch_class]


def spell_chord(label: str | ParsedChord) -> list[str]:
    """Chord tones spelled by scale degree (C aug -> C E G#, Eb m -> Eb Gb Bb); bass first."""
    chord = parse_chord(label) if isinstance(label, str) else label
    root_letter = chord.root_text[0]
    notes: list[str] = []
    pcs: list[int] = []
    if chord.bass is not None and chord.bass_text:
        notes.append(chord.bass_text)
        pcs.append(chord.bass)
    for interval in QUALITY_INTERVALS[chord.quality]:
        pc = (chord.root + interval) % 12
        if pc in pcs:
            continue
        steps = _INTERVAL_DEGREE_STEPS.get(interval, 0)
        letter = _LETTERS[(_LETTERS.index(root_letter) + steps) % 7]
        notes.append(chord.root_text if interval == 0 else _spell(letter, pc))
        pcs.append(pc)
    return notes


def canonical_token(label: str) -> str:
    """Spelling-independent token, e.g. 'Bbm7' and 'A#min7' -> '10:m7'."""
    chord = parse_chord(label)
    bass = f"/{chord.bass}" if chord.bass is not None else ""
    return f"{chord.root}:{chord.quality}{bass}"


# --------------------------------------------------------------------------------------
# Keys and transposition
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Key:
    tonic: int
    minor: bool

    def prefers_flats(self) -> bool | None:
        """True for flat keys, False for sharp keys, None for neutral (C / Am)."""
        if (not self.minor and self.tonic == 0) or (self.minor and self.tonic == 9):
            return None
        return self.tonic in (FLAT_MINOR_KEYS if self.minor else FLAT_MAJOR_KEYS)


def parse_key(text: str) -> Key:
    """Parse a key such as 'C', 'Am', 'F#m', 'Bb', 'Ebm', 'A minor', 'D major'."""
    normalized = _normalize_label(text)
    normalized = re.sub(r"\s*(major|maj|dur)$", "", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\s*(minor|min|moll)$", "m", normalized, flags=re.IGNORECASE)
    chord = parse_chord(normalized)
    if chord.quality not in ("", "m") or chord.bass is not None:
        raise ChordParseError(text, "Tonalitate invalidă")
    return Key(chord.root, chord.quality == "m")


def _names_for(spelling: Spelling, key: Key | None, original_accidental: str | None) -> tuple[str, ...]:
    if spelling is Spelling.SHARP:
        return SHARP_NAMES
    if spelling is Spelling.FLAT:
        return FLAT_NAMES
    if key is not None:
        preference = key.prefers_flats()
        if preference is True:
            return FLAT_NAMES
        if preference is False:
            return SHARP_NAMES
        return COMMON_NAMES
    if original_accidental == "b":
        return FLAT_NAMES
    if original_accidental == "#":
        return SHARP_NAMES
    return COMMON_NAMES


def _transpose_parsed(chord: ParsedChord, semitones: int, names: tuple[str, ...]) -> ParsedChord:
    root = (chord.root + semitones) % 12
    bass = None if chord.bass is None else (chord.bass + semitones) % 12
    return replace(
        chord,
        root=root,
        root_text=names[root],
        bass=bass,
        bass_text=None if bass is None else names[bass],
    )


def transpose_chord(
    label: str,
    semitones: int,
    spelling: Spelling | str = Spelling.AUTO,
    key: Key | None = None,
) -> str:
    """Transpose one chord by a signed number of semitones.

    `key` (already transposed to the *target* key) drives AUTO spelling. Without a key,
    AUTO keeps the accidental style of the original chord. Raises ChordParseError.

    >>> transpose_chord("Am7", 2)
    'Bm7'
    >>> transpose_chord("C/G", 2)
    'D/A'
    """
    chord = parse_chord(label)
    accidental = chord.root_text[1:] or None
    names = _names_for(Spelling(spelling), key, accidental)
    return _transpose_parsed(chord, semitones, names).label()


@dataclass(frozen=True)
class TransposeOutcome:
    original: str
    result: str
    supported: bool
    error: str | None = None


def try_transpose(
    label: str, semitones: int, spelling: Spelling | str = Spelling.AUTO, key: Key | None = None
) -> TransposeOutcome:
    """Like transpose_chord but never raises: unsupported labels are returned unchanged."""
    if label.strip() in NO_CHORD_LABELS:
        return TransposeOutcome(label, label, True)
    try:
        return TransposeOutcome(label, transpose_chord(label, semitones, spelling, key), True)
    except ChordParseError as exc:
        return TransposeOutcome(label, label, False, exc.reason)


def infer_key(labels: list[str]) -> Key | None:
    """Very simple key guess: the first parseable major/minor-ish chord's root and mode."""
    for label in labels:
        try:
            chord = parse_chord(label)
        except ChordParseError:
            continue
        return Key(chord.root, chord.is_minor)
    return None


def key_label(key: Key, spelling: Spelling | str = Spelling.AUTO) -> str:
    """Name of a key, e.g. Key(7, True) -> 'Gm'."""
    names = _names_for(Spelling(spelling), key, None)
    return names[key.tonic] + ("m" if key.minor else "")


def transpose_key(key_text: str, semitones: int, spelling: Spelling | str = Spelling.AUTO) -> str:
    key = parse_key(key_text)
    return key_label(Key((key.tonic + semitones) % 12, key.minor), spelling)


def target_key(key_text: str | None, labels: list[str], semitones: int) -> Key | None:
    """The key after transposition, from an explicit key or inferred from the chords."""
    key: Key | None = None
    if key_text:
        try:
            key = parse_key(key_text)
        except ChordParseError:
            key = None
    if key is None:
        key = infer_key(labels)
    if key is None:
        return None
    return Key((key.tonic + semitones) % 12, key.minor)


def transpose_progression(
    labels: list[str],
    semitones: int,
    spelling: Spelling | str = Spelling.AUTO,
    key_text: str | None = None,
) -> list[TransposeOutcome]:
    """Transpose a progression consistently (one spelling decision for the whole song).

    >>> [o.result for o in transpose_progression(["Am", "F", "C", "G"], -2)]
    ['Gm', 'Eb', 'Bb', 'F']
    """
    key = target_key(key_text, labels, semitones) if Spelling(spelling) is Spelling.AUTO else None
    return [try_transpose(label, semitones, spelling, key) for label in labels]


# --------------------------------------------------------------------------------------
# Display naming systems
# --------------------------------------------------------------------------------------


def _render_note(text: str, system: NamingSystem) -> str:
    letter, accidental = text[0], text[1:]
    if system is NamingSystem.LATIN:
        return LATIN_NAMES[letter] + accidental
    if system is NamingSystem.GERMAN:
        if letter == "B" and accidental == "b":
            return "B"
        if letter == "B" and accidental == "":
            return "H"
    return text


def render_chord(chord: str | ParsedChord, system: NamingSystem | str = NamingSystem.STANDARD) -> str:
    """Render a chord with a naming system. Unparseable labels are returned unchanged."""
    system = NamingSystem(system)
    if isinstance(chord, str):
        if system is NamingSystem.STANDARD:
            return chord
        try:
            chord = parse_chord(chord)
        except ChordParseError:
            return chord
    root = _render_note(chord.root_text, system)
    bass = f"/{_render_note(chord.bass_text, system)}" if chord.bass_text else ""
    return f"{root}{chord.suffix}{bass}"
