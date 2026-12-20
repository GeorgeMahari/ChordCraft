import { useEffect, useRef, useState } from "react";
import { Timer } from "lucide-react";
import { useT } from "../../i18n";
import { Button } from "../ui/Button";

/** Simple Web Audio click track at a given tempo. Not beat-aligned with the video. */
export function Metronome({ initialBpm }: { initialBpm: number | null }) {
  const t = useT();
  const [bpm, setBpm] = useState(initialBpm ? Math.round(initialBpm) : 90);
  const [running, setRunning] = useState(false);
  const [beat, setBeat] = useState(0);
  const ctxRef = useRef<AudioContext | null>(null);

  useEffect(() => {
    if (!running) return;
    const AudioCtx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = ctxRef.current ?? new AudioCtx();
    ctxRef.current = ctx;
    let count = 0;
    const tick = () => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = count % 4 === 0 ? 1500 : 1000;
      gain.gain.setValueAtTime(0.25, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.05);
      osc.connect(gain).connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.06);
      setBeat(count % 4);
      count++;
    };
    tick();
    const id = window.setInterval(tick, 60_000 / bpm);
    return () => window.clearInterval(id);
  }, [running, bpm]);

  return (
    <div className="flex flex-wrap items-center gap-3">
      <span className="flex items-center gap-1.5 text-sm font-medium">
        <Timer size={16} aria-hidden="true" /> {t.player.metronome}
      </span>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="number"
          min={30}
          max={260}
          value={bpm}
          onChange={(e) => setBpm(Math.min(260, Math.max(30, Number(e.target.value) || 90)))}
          className="h-8 w-20 rounded-md border border-border bg-surface px-2 text-sm tabular-nums"
          aria-label={t.player.tempo}
        />
        BPM
      </label>
      <Button size="sm" variant={running ? "primary" : "secondary"} onClick={() => setRunning((r) => !r)} aria-pressed={running}>
        {running ? t.player.pause : t.player.play}
      </Button>
      <div className="flex gap-1" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <span key={i} className={`h-2.5 w-2.5 rounded-full ${running && beat === i ? "bg-accent" : "bg-surface-3"}`} />
        ))}
      </div>
    </div>
  );
}
