from __future__ import annotations

import pytest

from app.music.dictionary import DICTIONARY_QUALITIES, DICTIONARY_ROOTS, chord_info, voicing_matches, voicings_for, _CURATED
from app.music.sheet import classify_line, extract_chords, find_sections, render_sheet
from app.music.theory import parse_chord


class TestSheet:
    def test_line_classification(self) -> None:
        assert classify_line("[Refren]") == "section"
        assert classify_line("[Am]") != "section"
        assert classify_line("Am   F  C  G") == "chord"
        assert classify_line("| Am  F | C  G | x2") == "chord"
        assert classify_line("e|--0--3--|") == "tab"
        assert classify_line("A ce frumos e") == "text"
        assert classify_line("Vino [Am]acasă [G]azi") == "inline"
        assert classify_line("   ") == "blank"

    def test_tab_lines_never_transposed(self) -> None:
        text = "e|--0--3--|\nB|--1-----|"
        lines, _ = render_sheet(text, 5)
        assert [l.text for l in lines] == text.split("\n")

    def test_whitespace_and_text_preserved(self) -> None:
        text = "[Strofa]\n  text   cu   spații  \n\n\nAltă linie\t tab\n"
        lines, _ = render_sheet(text, 3)
        assert "\n".join(l.text for l in lines) == text

    def test_chord_columns_preserved(self) -> None:
        lines, _ = render_sheet("Am      F       C", 2)
        assert lines[0].text == "Bm      G       D"

    def test_longer_chord_pushes_next(self) -> None:
        lines, _ = render_sheet("A B", 1, spelling="sharp")
        assert lines[0].text == "A# C"

    def test_inline_chords(self) -> None:
        lines, _ = render_sheet("Vino [Am]acasă [G]azi", -2)
        assert lines[0].text == "Vino [Gm]acasă [F]azi"

    def test_extract_and_sections(self) -> None:
        text = "[Intro]\nAm F\n[Strofa 1]\nC G\ntext\n"
        assert extract_chords(text) == ["Am", "F", "C", "G"]
        spans = find_sections(text)
        assert [(s.title, s.start_line, s.line_count) for s in spans] == [("Intro", 0, 2), ("Strofa 1", 2, 3)]

    def test_naming_applies_to_sheet(self) -> None:
        lines, _ = render_sheet("Am F C G", 0, system="latin")
        assert lines[0].text == "Lam Fa Do Sol"


ALL_DICTIONARY = [f"{r}{q}" for r in DICTIONARY_ROOTS for q in DICTIONARY_QUALITIES]


class TestDictionary:
    @pytest.mark.parametrize("name", ALL_DICTIONARY)
    def test_every_voicing_is_musically_valid(self, name: str) -> None:
        chord = parse_chord(name)
        for voicing in voicings_for(name):
            assert len(voicing.frets) == 6
            assert voicing_matches(chord, voicing.frets), (name, voicing.frets)
            if voicing.fingers is not None:
                assert len(voicing.fingers) == 6
                # muted/open strings get no finger, fretted strings get one
                for fret, finger in zip(voicing.frets, voicing.fingers):
                    assert (fret <= 0) == (finger == 0), (name, voicing)

    @pytest.mark.parametrize("name", sorted(_CURATED))
    def test_curated_shapes_are_not_rejected(self, name: str) -> None:
        assert len(voicings_for(name)) >= 1, name

    def test_common_chords_have_fingerings(self) -> None:
        for name in ["C", "G", "D", "Am", "Em", "F", "Bm", "E7", "Dsus4"]:
            assert voicings_for(name), name

    def test_missing_fingering_returns_notes_only(self) -> None:
        info = chord_info("C7#9")
        assert info.voicings == []
        assert info.notes == ["C", "E", "G", "Bb", "D#"]

    def test_wrong_voicing_rejected(self) -> None:
        assert not voicing_matches(parse_chord("Am"), (-1, 3, 2, 0, 1, 0))  # that's C
