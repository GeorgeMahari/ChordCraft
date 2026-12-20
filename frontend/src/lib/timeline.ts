/** Pure editing operations on an analysis result. Times are in seconds. */
import type { EstimatedChord, LyricLine } from "./types";

export const NO_CHORD = "N";

export interface EditableChord extends EstimatedChord {
  key: string;
}

export interface EditableLine extends LyricLine {
  key: string;
}

let sequence = 0;
const nextKey = () => `k${sequence++}`;
const round = (value: number) => Math.round(value * 1000) / 1000;

export const toEditable = <T extends object>(items: T[]): (T & { key: string })[] => items.map((item) => ({ ...item, key: nextKey() }));

/** Keep the timeline continuous: every entry lasts until the next one starts. */
export function normalizeChords(chords: EditableChord[], duration: number): EditableChord[] {
  const sorted = [...chords].sort((a, b) => a.start - b.start);
  return sorted.map((chord, i) => {
    const end = round(sorted[i + 1]?.start ?? Math.max(duration, chord.start));
    return end === chord.end ? chord : { ...chord, end };
  });
}

export function insertChord(chords: EditableChord[], chord: string, start: number, duration: number): EditableChord[] {
  return normalizeChords([...chords, { key: nextKey(), chord, start: round(start), end: duration, confidence: null }], duration);
}

/** Change a line's text or start; moving the start moves its end and word timings along. */
export function updateLine(line: EditableLine, patch: { text?: string; start?: number }): EditableLine {
  const next = { ...line, text: patch.text ?? line.text };
  if (patch.start === undefined) return next;
  const shift = patch.start - line.start;
  return {
    ...next,
    start: round(patch.start),
    end: round(line.end + shift),
    words: line.words.map((w) => ({ ...w, start: round(Math.max(0, w.start + shift)), end: round(Math.max(0, w.end + shift)) })),
  };
}

export function insertLine(lines: EditableLine[], start: number): EditableLine[] {
  const next = lines.find((l) => l.start > start);
  const end = Math.min(start + 4, next ? Math.max(next.start, start + 0.5) : Infinity);
  return [...lines, { key: nextKey(), text: "", start: round(start), end: round(end), words: [] }].sort((a, b) => a.start - b.start);
}

/** "Artist - Title (Official Video)" -> its parts. Only a suggestion for the form. */
export function splitVideoTitle(title: string): { artist: string; title: string } | null {
  const match = /^(.+?)\s+[-–—]\s+(.+)$/.exec(title.replace(/\s*[([](official|lyrics?|audio|video|hd|4k)[^)\]]*[)\]]/gi, "").trim());
  return match ? { artist: match[1]!.trim(), title: match[2]!.trim() } : null;
}
