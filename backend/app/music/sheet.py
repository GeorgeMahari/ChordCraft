"""Parsing and transposition of text chord sheets / tablatures.

Sheet format (plain monospaced text, whitespace preserved exactly):

    [Intro]
    Am   F   C   G
    [Strofa 1]
    Am          F
    Text de versuri aici
    e|-----0---|
    B|---1-----|
    Line with [Am]inline [G]chords
    [01:23.45] Text with a time tag

A line may start with an LRC time tag. It holds the playback position of the line, is kept
out of the displayed text and does not affect how the rest of the line is classified.

Line kinds:
    section  - a line containing only "[Name]" where Name is not a chord
    chord    - every token is a chord (or a bar/repeat marker)
    tab      - a string line such as "e|--3--|"; never transposed (frets are relative)
    inline   - text with embedded "[Chord]" markers
    text     - anything else (lyrics, comments)
    blank
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.music.theory import (
    Key,
    NamingSystem,
    Spelling,
    is_chord,
    render_chord,
    target_key,
    try_transpose,
    canonical_token,
)

SECTION_RE = re.compile(r"^\s*\[([^\]\n]{1,60})\]\s*$")
TAB_RE = re.compile(r"^\s*[A-Ga-g][#b]?\s*[|:][-0-9hpbr/\\~|x()\s.<>^*=]*$")
INLINE_RE = re.compile(r"\[([^\]\s]{1,24})\]")
TIME_TAG_RE = re.compile(r"^\[(\d{1,3}):([0-5]\d(?:\.\d{1,3})?)\] ?")
TOKEN_RE = re.compile(r"\S+")
MARKER_RE = re.compile(r"^(\|+|:?\|\|?:?|-+|/|%|\.+|\(?x\d+\)?|\(?\d+x\)?|N\.?C\.?|\(|\))$", re.IGNORECASE)


@dataclass
class Segment:
    text: str
    chord: bool = False
    value: str | None = None  # transposed chord in standard naming (for lookups), chords only


@dataclass
class SheetLine:
    kind: str
    text: str
    segments: list[Segment] = field(default_factory=list)
    section: str | None = None
    time: float | None = None  # seconds, from the line's time tag


@dataclass
class SectionSpan:
    title: str
    start_line: int
    line_count: int


def _strip_parens(token: str) -> tuple[str, str, str]:
    """Split '(Am)' into ('(', 'Am', ')') so parenthesised chords are recognized."""
    prefix = token[: len(token) - len(token.lstrip("("))]
    core = token.lstrip("(")
    suffix = core[len(core.rstrip(")")) :]
    core = core.rstrip(")")
    return prefix, core, suffix


def split_time_tag(line: str) -> tuple[float | None, str]:
    """Separate a leading "[mm:ss.xx] " tag from the line: (seconds or None, remaining text)."""
    match = TIME_TAG_RE.match(line)
    if not match:
        return None, line
    return int(match.group(1)) * 60 + float(match.group(2)), line[match.end() :]


def format_time_tag(seconds: float) -> str:
    """Fixed-width tag, so a chord line and the lyric line below it stay aligned in the editor."""
    centiseconds = max(0, round(seconds * 100))
    return f"[{centiseconds // 6000:02d}:{centiseconds // 100 % 60:02d}.{centiseconds % 100:02d}] "


def classify_line(line: str) -> str:
    line = split_time_tag(line)[1]
    if not line.strip():
        return "blank"
    section = SECTION_RE.match(line)
    if section and not is_chord(section.group(1).strip()):
        return "section"
    if TAB_RE.match(line) and "-" in line:
        return "tab"
    tokens = TOKEN_RE.findall(line)
    chords = 0
    for token in tokens:
        if MARKER_RE.match(token):
            continue
        _, core, _ = _strip_parens(token)
        if core and is_chord(core):
            chords += 1
        else:
            chords = -1
            break
    if chords > 0:
        return "chord"
    if any(is_chord(m.group(1)) for m in INLINE_RE.finditer(line)):
        return "inline"
    return "text"


def _transpose_label(label: str, semitones: int, spelling: Spelling, key: Key | None, system: NamingSystem) -> tuple[str, str]:
    """Return (display text, standard transposed value)."""
    outcome = try_transpose(label, semitones, spelling, key)
    if not outcome.supported:
        return label, label
    return render_chord(outcome.result, system), outcome.result


def _chord_line(line: str, semitones: int, spelling: Spelling, key: Key | None, system: NamingSystem) -> SheetLine:
    """Transpose a chord line keeping each chord at (or as close as possible to) its column."""
    segments: list[Segment] = []
    out = ""
    for match in TOKEN_RE.finditer(line):
        token = match.group(0)
        column = max(match.start(), len(out) + (1 if out else 0))
        gap = " " * (column - len(out))
        if gap:
            segments.append(Segment(gap))
        out += gap
        if MARKER_RE.match(token):
            segments.append(Segment(token))
            out += token
            continue
        prefix, core, suffix = _strip_parens(token)
        new, value = _transpose_label(core, semitones, spelling, key, system)
        if prefix:
            segments.append(Segment(prefix))
        segments.append(Segment(new, chord=True, value=value))
        if suffix:
            segments.append(Segment(suffix))
        out += prefix + new + suffix
    return SheetLine("chord", out, segments)


def _inline_line(line: str, semitones: int, spelling: Spelling, key: Key | None, system: NamingSystem) -> SheetLine:
    segments: list[Segment] = []
    out = ""
    cursor = 0
    for match in INLINE_RE.finditer(line):
        label = match.group(1)
        if not is_chord(label):
            continue
        if match.start() > cursor:
            segments.append(Segment(line[cursor : match.start()]))
            out += line[cursor : match.start()]
        new, value = _transpose_label(label, semitones, spelling, key, system)
        segments.append(Segment(new, chord=True, value=value))
        out += f"[{new}]"
        cursor = match.end()
    if cursor < len(line):
        segments.append(Segment(line[cursor:]))
        out += line[cursor:]
    return SheetLine("inline", out, segments)


def extract_chords(text: str) -> list[str]:
    """All chord labels in the sheet, in order of appearance (duplicates kept)."""
    chords: list[str] = []
    for raw in text.splitlines():
        line = split_time_tag(raw)[1]
        kind = classify_line(line)
        if kind == "chord":
            for token in TOKEN_RE.findall(line):
                if MARKER_RE.match(token):
                    continue
                chords.append(_strip_parens(token)[1])
        elif kind == "inline":
            chords.extend(m.group(1) for m in INLINE_RE.finditer(line) if is_chord(m.group(1)))
    return chords


def replace_chords(text: str, labels: list[str]) -> str:
    """Rewrite the sheet's chords, in order, with `labels` (one per chord), keeping the columns."""
    remaining = iter(labels)
    output: list[str] = []
    for raw in text.split("\n"):
        tag = raw[: len(raw) - len(split_time_tag(raw)[1])]
        line = raw[len(tag) :]
        kind = classify_line(line)
        if kind == "chord":
            row = ""
            for match in TOKEN_RE.finditer(line):
                token = match.group(0)
                if not MARKER_RE.match(token):
                    prefix, _, suffix = _strip_parens(token)
                    token = prefix + next(remaining) + suffix
                row = row.ljust(max(match.start(), len(row) + (1 if row else 0))) + token
            line = row
        elif kind == "inline":
            line = INLINE_RE.sub(lambda m: f"[{next(remaining)}]" if is_chord(m.group(1)) else m.group(0), line)
        output.append(tag + line)
    return "\n".join(output)


def unique_chords(labels: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for label in labels:
        if label not in seen:
            seen.add(label)
            result.append(label)
    return result


def chord_index(labels: list[str]) -> str:
    """Space-delimited canonical tokens for spelling-independent chord search."""
    tokens: list[str] = []
    for label in unique_chords(labels):
        try:
            token = canonical_token(label)
        except ValueError:
            continue
        if token not in tokens:
            tokens.append(token)
    return f" {' '.join(tokens)} " if tokens else ""


def find_sections(text: str) -> list[SectionSpan]:
    """Sections delimited by `[Header]` lines. Content before the first header is not a section."""
    lines = text.splitlines()
    spans: list[SectionSpan] = []
    for index, line in enumerate(lines):
        if classify_line(line) == "section":
            if spans:
                spans[-1].line_count = index - spans[-1].start_line
            title = SECTION_RE.match(split_time_tag(line)[1]).group(1).strip()  # type: ignore[union-attr]
            spans.append(SectionSpan(title, index, 0))
    if spans:
        spans[-1].line_count = len(lines) - spans[-1].start_line
    return spans


def render_sheet(
    text: str,
    semitones: int = 0,
    spelling: Spelling | str = Spelling.AUTO,
    system: NamingSystem | str = NamingSystem.STANDARD,
    key_text: str | None = None,
) -> tuple[list[SheetLine], Key | None]:
    """Classify every line and produce a transposed view. The input text is never modified.

    Returns the lines and the target key used for spelling (if known).
    """
    spelling = Spelling(spelling)
    system = NamingSystem(system)
    key = target_key(key_text, extract_chords(text), semitones) if spelling is Spelling.AUTO else None
    lines: list[SheetLine] = []
    current_section: str | None = None
    # Keep trailing empty line semantics identical to the input.
    for raw in text.split("\n"):
        time, line = split_time_tag(raw.rstrip("\r"))
        kind = classify_line(line)
        if kind == "section":
            current_section = SECTION_RE.match(line).group(1).strip()  # type: ignore[union-attr]
            lines.append(SheetLine("section", line, [Segment(line)], current_section))
        elif kind == "chord":
            sheet_line = _chord_line(line, semitones, spelling, key, system)
            sheet_line.section = current_section
            lines.append(sheet_line)
        elif kind == "inline":
            sheet_line = _inline_line(line, semitones, spelling, key, system)
            sheet_line.section = current_section
            lines.append(sheet_line)
        else:
            lines.append(SheetLine(kind, line, [Segment(line)] if line else [], current_section))
        lines[-1].time = time
    return lines, key
