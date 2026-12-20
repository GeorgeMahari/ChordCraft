import { memo, useEffect, useMemo, useRef, useState } from "react";
import { useT } from "../../i18n";
import { formatTime } from "../../lib/format";
import { activeEventIndex } from "../../lib/youtube";
import type { SheetLine } from "../../lib/types";
import { Checkbox } from "../ui/Field";

export interface SyncedChord {
  start: number | null;
  /** Standard chord name, used for the diagram. */
  chord: string;
  /** The name as displayed, if it can differ from the sheet text (unsaved timeline edits). */
  label?: string;
}

interface Props {
  lines: SheetLine[];
  chords: SyncedChord[];
  time: number;
  onSeek: (seconds: number) => void;
  onChordSelect?: (chord: string) => void;
}

const isGap = (chord: SyncedChord) => /^N(\.?C\.?)?$/.test(chord.chord);

export const isSynced = (lines: SheetLine[]) => lines.some((line) => line.time !== null && line.time !== undefined);

interface LineProps {
  line: SheetLine;
  /** Index, among all chords of the sheet, of this line's first chord. */
  firstChord: number;
  timeline: SyncedChord[] | null;
  active: boolean;
  /** Sounding chord if it is on this line, else -1. */
  activeChord: number;
  onChord: (index: number, chord: string, line: SheetLine) => void;
  onSeek: (seconds: number) => void;
}

const Line = memo(function Line({ line, firstChord, timeline, active, activeChord, onChord, onSeek }: LineProps) {
  if (line.kind === "section") {
    return <div className="mb-1 mt-4 font-sans text-xs font-semibold uppercase tracking-wider text-accent-strong first:mt-0">{line.text.trim().replace(/^\[|\]$/g, "")}</div>;
  }
  if (line.kind === "blank") return <div>{" "}</div>;
  let chordIndex = firstChord - 1;
  // Labels come from the timeline, so a corrected chord shows up here too. Wider names push
  // the following gap, keeping later chords above their words.
  let overflow = 0;
  return (
    <div className={`w-max min-w-full border-l-2 pl-3 transition-colors duration-100 ${active ? "border-accent bg-accent-soft" : "border-transparent"} ${line.kind === "chord" ? "font-semibold" : ""}`}>
      {line.segments.map((segment, i) => {
        if (segment.chord) {
          const index = ++chordIndex;
          const label = timeline?.[index]?.label ?? segment.text;
          const sounding = index === activeChord;
          overflow += label.length - segment.text.length;
          return (
            <button
              key={i}
              type="button"
              onClick={() => onChord(index, timeline?.[index]?.chord ?? segment.value ?? segment.text, line)}
              aria-current={sounding ? "true" : undefined}
              className={`rounded font-semibold transition-colors duration-100 ${sounding ? "bg-accent text-on-accent shadow-[0_0_0_3px_var(--accent)]" : "text-chord hover:underline"}`}
            >
              {line.kind === "inline" ? `[${label}]` : label}
            </button>
          );
        }
        if (line.kind === "chord" && segment.text.trim() === "") {
          const width = Math.max(1, segment.text.length - overflow);
          overflow -= segment.text.length - width;
          return <span key={i}>{" ".repeat(width)}</span>;
        }
        return line.time !== null && line.time !== undefined ? (
          <button key={i} type="button" onClick={() => onSeek(line.time!)} className="cursor-pointer text-left" title={formatTime(line.time, true)}>
            {segment.text}
          </button>
        ) : (
          <span key={i}>{segment.text}</span>
        );
      })}
    </div>
  );
});

/** Chord sheet that follows playback: current line and chord are highlighted and kept in view. */
export function SyncedSheet({ lines, chords, time, onSeek, onChordSelect }: Props) {
  const t = useT();
  const container = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(true);
  const pausedUntil = useRef(0);

  const { firstChords, total } = useMemo(() => {
    let count = 0;
    const first = lines.map((line) => {
      const start = count;
      count += line.segments.filter((s) => s.chord).length;
      return start;
    });
    return { firstChords: first, total: count };
  }, [lines]);

  // The sheet holds every named chord once, in order. If someone changed only one of the two,
  // they no longer pair up: then lines are still followed, but no single chord is claimed.
  const timeline = useMemo(() => {
    const named = chords.filter((c) => !isGap(c));
    return named.length === total && named.every((c) => c.start !== null) ? named : null;
  }, [chords, total]);

  const activeChord = useMemo(() => {
    const current = chords[activeEventIndex(chords.map((c) => c.start), time)];
    return timeline && current ? timeline.indexOf(current) : -1;
  }, [chords, timeline, time]);

  const activeTime = useMemo(() => {
    let best: number | null = null;
    for (const line of lines) if (line.time !== null && line.time !== undefined && line.time <= time + 0.05 && (best === null || line.time >= best)) best = line.time;
    return best;
  }, [lines, time]);

  const firstActive = activeTime === null ? -1 : lines.findIndex((line) => line.time === activeTime);

  useEffect(() => {
    const box = container.current;
    const row = box?.children[firstActive] as HTMLElement | undefined;
    if (!box || !row || !follow || Date.now() < pausedUntil.current) return;
    // Scroll only this box, never the page.
    const top = row.offsetTop - box.clientHeight * 0.35;
    const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    // Long lines do not fit a phone: follow the sounding chord sideways too.
    const chord = box.querySelector<HTMLElement>("[aria-current=true]");
    const left = chord && chord.offsetLeft + chord.offsetWidth > box.clientWidth - 24 ? chord.offsetLeft - box.clientWidth / 2 : 0;
    box.scrollTo?.({ top, left, behavior: calm ? "auto" : "smooth" });
  }, [firstActive, activeChord, follow]);

  const handlers = useRef({ onSeek, onChordSelect, timeline });
  handlers.current = { onSeek, onChordSelect, timeline };
  const stable = useMemo(
    () => ({
      seek: (seconds: number) => handlers.current.onSeek(seconds),
      chord: (index: number, chord: string, line: SheetLine) => {
        const start = handlers.current.timeline?.[index]?.start ?? line.time;
        if (start !== null && start !== undefined) handlers.current.onSeek(start);
        handlers.current.onChordSelect?.(chord);
      },
    }),
    [],
  );
  const holdScroll = () => {
    pausedUntil.current = Date.now() + 4000;
  };

  return (
    <div className="flex flex-col gap-3">
      <div
        ref={container}
        onWheel={holdScroll}
        onTouchMove={holdScroll}
        data-testid="synced-sheet"
        className="sheet relative max-h-[28rem] overflow-auto overscroll-contain rounded-lg border border-border bg-surface-2/40 py-3 text-[13px] leading-7 sm:text-base sm:leading-8"
      >
        {lines.map((line, index) => {
          const first = firstChords[index]!;
          const onLine = activeChord >= first && activeChord < (firstChords[index + 1] ?? total);
          return (
            <Line
              key={index}
              line={line}
              firstChord={first}
              timeline={timeline}
              active={activeTime !== null && line.time === activeTime}
              activeChord={onLine ? activeChord : -1}
              onChord={stable.chord}
              onSeek={stable.seek}
            />
          );
        })}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Checkbox label={t.player.autoScroll} checked={follow} onChange={setFollow} />
        {!timeline && total > 0 && <p className="text-xs text-muted">{t.player.sheetOutOfStep}</p>}
      </div>
    </div>
  );
}
