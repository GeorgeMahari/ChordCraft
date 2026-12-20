import { useEffect, useRef } from "react";
import type { EventSource } from "../../lib/types";
import { formatTime } from "../../lib/format";
import { useT } from "../../i18n";
import { NO_CHORD } from "../../lib/timeline";

export interface TimelineEvent {
  key: string;
  id?: number;
  label: string;
  chord: string;
  start: number | null;
  source: EventSource;
  confidence: number | null;
  section: string | null;
}

interface Props {
  events: TimelineEvent[];
  activeIndex: number;
  markIndex: number | null;
  onSeek: (event: TimelineEvent, index: number) => void;
}

/** Horizontally scrolling strip of chord events; the active one is kept in view. */
export function ChordTimeline({ events, activeIndex, markIndex, onSeek }: Props) {
  const t = useT();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  useEffect(() => {
    refs.current[activeIndex]?.scrollIntoView?.({ behavior: "smooth", block: "nearest", inline: "center" });
  }, [activeIndex]);

  return (
    <div className="flex gap-2 overflow-x-auto pb-2" role="list" aria-label={t.song.progression}>
      {events.map((event, index) => {
        const active = index === activeIndex;
        const marking = index === markIndex;
        const auto = event.source === "analysis_baseline" || event.source === "analysis_model";
        return (
          <button
            key={event.key}
            ref={(el) => {
              refs.current[index] = el;
            }}
            role="listitem"
            onClick={() => onSeek(event, index)}
            title={event.start !== null ? `${t.player.seekTo} (${formatTime(event.start, true)})` : t.player.notSynced}
            aria-current={active ? "true" : undefined}
            className={`flex min-w-[4.5rem] shrink-0 flex-col items-center rounded-lg border px-3 py-2 transition-colors ${
              active
                ? "border-accent bg-accent text-on-accent"
                : marking
                  ? "border-warning bg-warning/10"
                  : "border-border bg-surface-2 hover:border-accent/50"
            }`}
          >
            <span className={`font-mono text-base font-semibold ${active ? "" : "text-chord"}`}>{event.chord === NO_CHORD ? "—" : event.label}</span>
            <span className={`text-[11px] tabular-nums ${active ? "text-on-accent/80" : "text-subtle"}`}>{formatTime(event.start, true)}</span>
            {auto && <span className={`text-[10px] ${active ? "text-on-accent/80" : "text-warning"}`}>auto</span>}
          </button>
        );
      })}
    </div>
  );
}
