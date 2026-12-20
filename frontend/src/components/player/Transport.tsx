import { FastForward, Pause, Play, Rewind } from "lucide-react";
import { useT } from "../../i18n";
import { formatTime } from "../../lib/format";
import type { Playback } from "../../lib/playback";
import { IconButton } from "../ui/Button";

const swap = "[grid-area:1/1] transition-[opacity,filter,scale] duration-150";
const hidden = "scale-[0.6] opacity-0 blur-[4px]";

/** Play/pause, ±5 s, position slider. Works for YouTube and for local audio. */
export function Transport({ playback, disabled = false }: { playback: Playback; disabled?: boolean }) {
  const t = useT();
  const off = disabled || playback.status === "loading" || playback.status === "error";
  const playing = playback.status === "playing";
  const position = Math.max(0, Math.min(playback.time, playback.duration));
  return (
    <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-2">
      <div className="flex items-center gap-1">
        <IconButton label={t.player.back5} onClick={() => playback.seek(playback.currentTime() - 5)} disabled={off}>
          <Rewind size={18} />
        </IconButton>
        <IconButton variant="primary" size="lg" label={playing ? t.player.pause : t.player.play} onClick={playing ? playback.pause : playback.play} disabled={off}>
          <span className="grid" aria-hidden="true">
            <Pause size={22} className={`${swap} ${playing ? "" : hidden}`} />
            <Play size={22} className={`${swap} ${playing ? hidden : ""}`} />
          </span>
        </IconButton>
        <IconButton label={t.player.fwd5} onClick={() => playback.seek(playback.currentTime() + 5)} disabled={off}>
          <FastForward size={18} />
        </IconButton>
      </div>
      <input
        type="range"
        min={0}
        max={playback.duration || 1}
        step={0.1}
        value={position}
        onChange={(e) => playback.seek(Number(e.target.value))}
        disabled={off}
        aria-label={t.player.position}
        aria-valuetext={formatTime(position)}
        className="h-6 min-w-[8rem] flex-1 cursor-pointer accent-[var(--accent)] disabled:cursor-not-allowed"
      />
      <span className="font-mono text-sm tabular-nums text-muted">
        {formatTime(position)} / {formatTime(playback.duration)}
      </span>
    </div>
  );
}
