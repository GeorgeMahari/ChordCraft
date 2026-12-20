import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import type { ArrangementSummary, Page, SongSummary } from "../../lib/types";
import { useT } from "../../i18n";
import { Card } from "../ui/Card";
import { Input } from "../ui/Field";
import { EmptyState, LoadingState } from "../ui/States";

function SongArrangements({ song }: { song: SongSummary }) {
  const arrangements = useQuery({
    queryKey: ["song", song.id, "arrangements", "picker"],
    queryFn: () => api<ArrangementSummary[]>(`/api/songs/${song.id}/arrangements`),
  });
  return (
    <ul className="mt-2 flex flex-col gap-1">
      {arrangements.data?.map((a) => (
        <li key={a.id}>
          <Link to={`/player/${a.id}`} className="block rounded-md px-2 py-1 text-sm text-muted hover:bg-surface-2 hover:text-text">
            {a.title} <span className="font-mono text-xs">{a.original_key ?? ""}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function ArrangementPicker() {
  const t = useT();
  const [q, setQ] = useState("");
  const songs = useQuery({
    queryKey: ["songs", "picker", q],
    queryFn: () => api<Page<SongSummary>>("/api/songs", { query: { q, page_size: 12, sort: q ? "relevance" : "popular" } }),
  });
  return (
    <Card className="p-6">
      <h2 className="text-lg font-semibold">{t.player.pickArrangement}</h2>
      <p className="mb-4 mt-1 text-sm text-muted">{t.player.pickHint}</p>
      <Input placeholder={t.player.searchSongs} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t.player.searchSongs} />
      {songs.isLoading && <LoadingState />}
      {songs.data?.items.length === 0 && <div className="mt-4"><EmptyState title={t.catalog.empty} /></div>}
      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {songs.data?.items.map((song) => (
          <div key={song.id} className="rounded-lg border border-border p-3">
            <p className="font-medium">{song.title}</p>
            <p className="text-xs text-muted">{song.artist}</p>
            <SongArrangements song={song} />
          </div>
        ))}
      </div>
    </Card>
  );
}
