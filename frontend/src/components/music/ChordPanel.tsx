import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "../../lib/api";
import type { ChordInfo } from "../../lib/types";
import { useT } from "../../i18n";
import { useSettings } from "../../stores/settings";
import { ChordDiagram } from "./ChordDiagram";
import { Badge } from "../ui/Card";
import { IconButton } from "../ui/Button";
import { ErrorState, LoadingState } from "../ui/States";

export function useChordInfo(name: string | null) {
  const naming = useSettings((s) => s.naming);
  return useQuery({
    queryKey: ["chord", name, naming],
    queryFn: () => api<ChordInfo>(`/api/chords/${encodeURIComponent(name!)}`, { query: { naming } }),
    enabled: !!name && name !== "N" && name !== "N.C.",
    staleTime: Infinity,
    retry: false,
  });
}

/** Notes + fretboard diagrams for one chord, with a voicing switcher. */
export function ChordPanel({ name, compact = false }: { name: string | null; compact?: boolean }) {
  const t = useT();
  const { data, isLoading, error } = useChordInfo(name);
  const [index, setIndex] = useState(0);

  if (!name) return null;
  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState error={error} compact />;
  if (!data) return null;

  const voicing = data.voicings[Math.min(index, data.voicings.length - 1)];
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-mono text-2xl font-semibold text-chord">{data.display}</span>
        <span className="text-sm text-muted">{data.quality_label}</span>
      </div>
      <div className="flex flex-wrap items-center gap-1.5" aria-label={t.dictionary.notes}>
        {data.notes.map((note) => (
          <Badge key={note} tone="accent">
            {note}
          </Badge>
        ))}
      </div>
      {voicing ? (
        <div className="flex flex-col items-center gap-2">
          <ChordDiagram voicing={voicing} label={data.display} size={compact ? 110 : 140} />
          <div className="flex items-center gap-2 text-xs text-muted">
            {data.voicings.length > 1 && (
              <IconButton size="sm" label={t.common.previous} onClick={() => setIndex((i) => (i - 1 + data.voicings.length) % data.voicings.length)}>
                <ChevronLeft size={16} />
              </IconButton>
            )}
            <span>
              {voicing.source === "curated" ? t.dictionary.curated : t.dictionary.movable}
              {voicing.barre_fret ? ` · ${t.dictionary.fret(voicing.barre_fret)}` : ""}
              {data.voicings.length > 1 ? ` · ${Math.min(index, data.voicings.length - 1) + 1}/${data.voicings.length}` : ""}
            </span>
            {data.voicings.length > 1 && (
              <IconButton size="sm" label={t.common.next} onClick={() => setIndex((i) => (i + 1) % data.voicings.length)}>
                <ChevronRight size={16} />
              </IconButton>
            )}
          </div>
          {!compact && <p className="text-xs text-subtle">{voicing.fingers ? t.dictionary.fingers : t.dictionary.noFingers}</p>}
        </div>
      ) : (
        <p className="rounded-lg bg-surface-2 p-3 text-xs text-muted">{t.dictionary.noVoicing}</p>
      )}
    </div>
  );
}
