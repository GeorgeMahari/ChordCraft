from __future__ import annotations

import pytest

from app.music.theory import (
    ChordParseError,
    canonical_token,
    chord_pitch_classes,
    parse_chord,
    parse_key,
    render_chord,
    spell_chord,
    transpose_chord,
    transpose_key,
    transpose_progression,
    try_transpose,
)


def results(labels, semitones, **kw):  # type: ignore[no-untyped-def]
    return [o.result for o in transpose_progression(labels, semitones, **kw)]


class TestProgressions:
    def test_positive_shift(self) -> None:
        assert results(["Am", "F", "C", "G"], 2) == ["Bm", "G", "D", "A"]

    def test_negative_shift_uses_flats_in_flat_key(self) -> None:
        assert results(["Am", "F", "C", "G"], -2) == ["Gm", "Eb", "Bb", "F"]

    @pytest.mark.parametrize("octaves", [-3, -1, 1, 2, 4])
    def test_octave_shifts_are_identity(self, octaves: int) -> None:
        chords = ["Am7", "F#m7b5", "Bbmaj7", "C/G", "Dsus4"]
        assert results(chords, 12 * octaves, spelling="sharp") == results(chords, 0, spelling="sharp")

    def test_shift_larger_than_octave(self) -> None:
        assert results(["Am", "F", "C", "G"], 14) == ["Bm", "G", "D", "A"]
        assert results(["Am", "F", "C", "G"], -14) == ["Gm", "Eb", "Bb", "F"]

    def test_explicit_key_drives_spelling(self) -> None:
        # C major -> up 1 = Db major (flat key)
        assert results(["C", "F", "G"], 1, key_text="C") == ["Db", "Gb", "Ab"]
        # E major -> up 1 = F major
        assert results(["E", "A", "B7"], 1, key_text="E") == ["F", "Bb", "C7"]


class TestSingleChords:
    @pytest.mark.parametrize(
        ("chord", "shift", "expected"),
        [
            ("Am7", 2, "Bm7"),
            ("G7", 2, "A7"),
            ("Dsus4", 2, "Esus4"),
            ("C/G", 2, "D/A"),
            ("Cmaj7", 4, "Emaj7"),
            ("F#m7b5", 1, "Gm7b5"),
            ("Bbadd9", 2, "Cadd9"),
            ("Edim7", -1, "Ebdim7"),
            ("Caug", 1, "C#aug"),
            ("Am/E", -2, "Gm/D"),
            ("C6/9", 2, "D6/9"),
            ("C6/9/E", 2, "D6/9/F#"),
        ],
    )
    def test_quality_and_extensions_preserved(self, chord: str, shift: int, expected: str) -> None:
        assert transpose_chord(chord, shift) == expected

    def test_sharp_and_flat_spellings(self) -> None:
        assert transpose_chord("C", 1, "sharp") == "C#"
        assert transpose_chord("C", 1, "flat") == "Db"
        assert transpose_chord("G#m", 2, "flat") == "Bbm"
        assert transpose_chord("Bb", 1, "sharp") == "B"
        assert transpose_chord("A#", 0, "flat") == "Bb"

    def test_auto_keeps_original_accidental_style(self) -> None:
        assert transpose_chord("Eb", 2) == "F"
        assert transpose_chord("Eb", 1) == "E"
        assert transpose_chord("Bb", 1) == "B"
        assert transpose_chord("Ab", 1) == "A"
        assert transpose_chord("Db", -1) == "C"
        assert transpose_chord("F#", 2) == "G#"
        assert transpose_chord("Bb", 2) == "C"
        assert transpose_chord("Bb", 3) == "Db"

    def test_suffix_text_preserved_exactly(self) -> None:
        assert transpose_chord("Amin7", 2) == "Bmin7"
        assert transpose_chord("CM7", 2) == "DM7"
        assert transpose_chord("C-7", 2) == "D-7"

    def test_unicode_accidentals(self) -> None:
        assert transpose_chord("B♭", 2, "flat") == "C"
        assert transpose_chord("F♯m", 1, "sharp") == "Gm"

    def test_enharmonic_equivalence(self) -> None:
        assert canonical_token("Bbm7") == canonical_token("A#min7") == "10:m7"
        assert chord_pitch_classes("Db") == chord_pitch_classes("C#")


class TestInvalid:
    @pytest.mark.parametrize("label", ["", "H", "am", "Xm7", "C#####", "Cfoo", "C/X", "C/", "Cmaj77", "Lam"])
    def test_invalid_raises(self, label: str) -> None:
        with pytest.raises(ChordParseError):
            parse_chord(label)

    def test_unsupported_preserved_not_corrupted(self) -> None:
        outcome = try_transpose("Cmaj13#11", 2)
        assert not outcome.supported
        assert outcome.result == "Cmaj13#11"
        assert outcome.error

    def test_progression_with_unsupported_chord(self) -> None:
        outcomes = transpose_progression(["Am", "Cfoo", "G"], 2)
        assert [o.result for o in outcomes] == ["Bm", "Cfoo", "A"]
        assert [o.supported for o in outcomes] == [True, False, True]

    def test_no_chord_marker_passes_through(self) -> None:
        assert try_transpose("N.C.", 3).result == "N.C."


class TestKeysAndNaming:
    def test_parse_key(self) -> None:
        assert parse_key("F#m").minor and parse_key("F#m").tonic == 6
        assert parse_key("A minor").tonic == 9
        with pytest.raises(ChordParseError):
            parse_key("C7")

    def test_transpose_key(self) -> None:
        assert transpose_key("Am", -2) == "Gm"
        assert transpose_key("G", -2) == "F"
        assert transpose_key("C", 1) == "Db"
        assert transpose_key("E", 2) == "F#"

    def test_naming_systems(self) -> None:
        assert render_chord("Am7", "latin") == "Lam7"
        assert render_chord("F#m", "latin") == "Fa#m"
        assert render_chord("C/G", "latin") == "Do/Sol"
        assert render_chord("B7", "german") == "H7"
        assert render_chord("Bb", "german") == "B"
        assert render_chord("Cfoo", "latin") == "Cfoo"

    def test_spelling_by_degree(self) -> None:
        assert spell_chord("Caug") == ["C", "E", "G#"]
        assert spell_chord("Ebm") == ["Eb", "Gb", "Bb"]
        assert spell_chord("F#m7") == ["F#", "A", "C#", "E"]
        assert spell_chord("C/G") == ["G", "C", "E"]
