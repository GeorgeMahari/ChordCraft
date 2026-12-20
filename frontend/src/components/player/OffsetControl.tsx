import { Minus, Plus } from "lucide-react";
import { useState } from "react";
import { useT } from "../../i18n";
import { IconButton } from "../ui/Button";

const storageKey = (videoId: string | null, recording: string) => `cc-offset:${recording}:${videoId ?? ""}`;

function read(key: string): number {
  try {
    const value = Number(localStorage.getItem(key));
    return Number.isFinite(value) ? value : 0;
  } catch {
    return 0;
  }
}

export function saveOffset(videoId: string | null, recording: string, offset: number) {
  try {
    if (offset === 0) localStorage.removeItem(storageKey(videoId, recording));
    else localStorage.setItem(storageKey(videoId, recording), String(offset));
  } catch {
    /* storage blocked: the offset lasts only for this visit */
  }
}

/** Seconds by which the video runs behind the analysed recording; remembered in this browser. */
export function useVideoOffset(videoId: string | null, recording: string): [number, (value: number) => void] {
  const key = storageKey(videoId, recording);
  const [state, setState] = useState(() => ({ key, value: read(key) }));
  const value = state.key === key ? state.value : read(key);
  return [
    value,
    (next) => {
      const rounded = Math.round(next * 10) / 10;
      setState({ key, value: rounded });
      saveOffset(videoId, recording, rounded);
    },
  ];
}

export function OffsetControl({ value, onChange }: { value: number; onChange: (value: number) => void }) {
  const t = useT();
  return (
    <div className="flex flex-wrap items-center gap-3">
      <span className="text-sm font-medium">{t.player.offset}</span>
      <div className="flex items-center gap-1 rounded-lg border border-border bg-surface-2 p-1" role="group" aria-label={t.player.offset}>
        <IconButton size="sm" label={t.player.offsetEarlier} onClick={() => onChange(value - 0.1)}>
          <Minus size={16} />
        </IconButton>
        <input
          type="number"
          step={0.1}
          value={value}
          onChange={(e) => onChange(Number(e.target.value) || 0)}
          aria-label={t.player.offsetSeconds}
          className="h-8 w-20 rounded border border-border bg-surface px-2 text-center text-sm tabular-nums"
        />
        <IconButton size="sm" label={t.player.offsetLater} onClick={() => onChange(value + 0.1)}>
          <Plus size={16} />
        </IconButton>
      </div>
      <p className="min-w-[12rem] flex-1 text-xs text-muted">{t.player.offsetHint}</p>
    </div>
  );
}
