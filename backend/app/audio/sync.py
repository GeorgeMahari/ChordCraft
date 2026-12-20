"""Combine timed chords and timed lyrics into one chord sheet.

The output is the normal ChordCraft sheet text. Every synchronized line starts with an LRC
time tag ("[01:23.45] "), so timing is stored, versioned and edited together with the text.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.audio.types import EstimatedChord, LyricLine, LyricWord
from app.music.sheet import format_time_tag

# A chord this much before the first word still belongs to that line (pickup).
LEAD_SECONDS = 0.6
# After the last word of a line, chords stay on it unless the pause is at least this long.
INSTRUMENTAL_GAP_SECONDS = 6.0
MAX_CHORDS_PER_ROW = 8
BARS_PER_ROW = 4


@dataclass
class _Placed:
    event: EstimatedChord
    column: int


def words_for(line: LyricLine) -> list[LyricWord]:
    """Word timings for the line's current text, also after the user edited it."""
    tokens = line.text.split()
    if not tokens:
        return []
    if [w.text for w in line.words] == tokens:
        return line.words
    if len(line.words) == len(tokens):
        return [LyricWord(text, w.start, w.end) for text, w in zip(tokens, line.words)]
    # The word count changed: spread the words over the line in proportion to their length.
    weights = [len(t) + 1 for t in tokens]
    scale = max(line.end - line.start, 0.1) / sum(weights)
    words, time = [], line.start
    for token, weight in zip(tokens, weights):
        words.append(LyricWord(token, time, time + weight * scale))
        time += weight * scale
    return words


def _column(time: float, words: list[LyricWord]) -> int:
    """Text column of the word whose start is nearest to `time`; past the end for later chords."""
    columns, position = [], 0
    for word in words:
        columns.append(position)
        position += len(word.text) + 1
    if time > words[-1].end + 0.2:
        return position + 1
    nearest = min(range(len(words)), key=lambda i: abs(words[i].start - time))
    return columns[nearest]


def _chord_row(placed: list[_Placed]) -> str:
    row = ""
    for item in sorted(placed, key=lambda p: p.event.start):
        row = row.ljust(max(item.column, len(row) + (1 if row else 0))) + item.event.chord
    return row


def _instrumental_rows(events: list[EstimatedChord]) -> list[str]:
    rows: list[list[EstimatedChord]] = []
    for event in events:
        row = rows[-1] if rows else None
        new_row = row is None or len(row) >= MAX_CHORDS_PER_ROW
        if row and event.bar and row[0].bar and event.bar - row[0].bar >= BARS_PER_ROW:
            new_row = True
        if new_row:
            rows.append([event])
        else:
            rows[-1].append(event)
    return [format_time_tag(r[0].start) + "  ".join(e.chord for e in r) for r in rows]


def build_sheet(events: list[EstimatedChord], lines: list[LyricLine]) -> str:
    """Chord/lyric sheet text. Chords appear in time order, each exactly once; gaps ("N") are left out."""
    chords = sorted((e for e in events if e.chord != "N"), key=lambda e: e.start)
    lyrics = sorted((line for line in lines if line.text.strip()), key=lambda line: line.start)
    if not lyrics:
        return "\n".join(_instrumental_rows(chords)) + ("\n" if chords else "")

    output: list[str] = []
    cursor = 0

    def take_until(limit: float) -> list[EstimatedChord]:
        nonlocal cursor
        begin = cursor
        while cursor < len(chords) and chords[cursor].start < limit:
            cursor += 1
        return chords[begin:cursor]

    before = take_until(lyrics[0].start - LEAD_SECONDS)
    if before:
        output += [*_instrumental_rows(before), ""]
    for index, line in enumerate(lyrics):
        following = lyrics[index + 1].start - LEAD_SECONDS if index + 1 < len(lyrics) else float("inf")
        gap = following - line.end
        long_gap = gap >= INSTRUMENTAL_GAP_SECONDS
        own = take_until(min(following, line.end + 1.0) if long_gap else following)
        words = words_for(line)
        tag = format_time_tag(min([line.start, *(e.start for e in own[:1])]))
        if own:
            output.append(tag + _chord_row([_Placed(e, _column(e.start, words)) for e in own]))
        output.append(tag + " ".join(w.text for w in words))
        rest = take_until(following) if long_gap else []
        if rest:
            output += ["", *_instrumental_rows(rest), ""]
    return "\n".join(output).rstrip("\n") + "\n"
