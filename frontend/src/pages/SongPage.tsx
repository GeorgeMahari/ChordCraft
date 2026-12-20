import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Heart, PlusCircle } from "lucide-react";
import { api } from "../lib/api";
import type { ArrangementSummary, SongDetail } from "../lib/types";
import { useT } from "../i18n";
import { useAuth } from "../stores/auth";
import { difficultyLabel } from "../lib/format";
import { useArrangement, useFavorites, useToggleFavorite } from "../lib/hooks";
import { Badge, Card } from "../components/ui/Card";
import { Button, ButtonLink } from "../components/ui/Button";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import { toast } from "../components/ui/Toast";
import { ArrangementView } from "../components/arrangement/ArrangementView";
import { MediaSection } from "../components/song/MediaSection";

export default function SongPage() {
  const t = useT();
  const { songId } = useParams();
  const id = Number(songId);
  const [params, setParams] = useSearchParams();
  const user = useAuth((s) => s.user);
  const [semitones, setSemitones] = useState(0);

  const song = useQuery({ queryKey: ["song", id], queryFn: () => api<SongDetail>(`/api/songs/${id}`), enabled: !Number.isNaN(id) });
  const arrangements = useQuery({
    queryKey: ["song", id, "arrangements", user?.id],
    queryFn: () => api<ArrangementSummary[]>(`/api/songs/${id}/arrangements`),
    enabled: !Number.isNaN(id),
  });
  const selectedId = Number(params.get("a")) || arrangements.data?.[0]?.id || null;
  const arrangement = useArrangement(selectedId, semitones, true);
  const favorites = useFavorites();
  const toggleFavorite = useToggleFavorite();
  const songFavorite = favorites.data?.find((f) => f.song?.id === id);

  useEffect(() => setSemitones(0), [selectedId]);

  if (song.isLoading) return <LoadingState />;
  if (song.error) return <ErrorState error={song.error} onRetry={() => song.refetch()} />;
  if (!song.data) return null;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <nav className="mb-2 text-xs text-muted" aria-label="Breadcrumb">
            <Link to="/catalog" className="hover:text-text">{t.nav.catalog}</Link> / {song.data.artist}
          </nav>
          <h1 className="text-3xl font-semibold tracking-tight">{song.data.title}</h1>
          <p className="mt-1 text-lg text-muted">{song.data.artist}</p>
          {song.data.is_demo && <Badge className="mt-2" title={t.common.demoHint}>{t.common.demo}</Badge>}
        </div>
        <div className="flex gap-2">
          <Button
            variant="secondary"
            onClick={() => (user ? toggleFavorite.mutate({ favoriteId: songFavorite?.id, target: { song_id: id } }) : toast.info(t.common.loginRequired))}
            aria-pressed={!!songFavorite}
          >
            <Heart size={16} aria-hidden="true" className={songFavorite ? "fill-current text-accent-strong" : ""} />
            {songFavorite ? t.song.unfavorite : t.song.favorite}
          </Button>
          <ButtonLink to={`/editor/new?song=${id}`}>
            <PlusCircle size={16} aria-hidden="true" /> {t.song.addArrangement}
          </ButtonLink>
        </div>
      </div>

      <div className="flex min-w-0 flex-col gap-4">
          {arrangements.data && arrangements.data.length > 0 && (
            <div role="tablist" aria-label={t.song.arrangements} className="flex gap-2 overflow-x-auto pb-1">
              {arrangements.data.map((a) => (
                <button
                  key={a.id}
                  role="tab"
                  aria-selected={a.id === selectedId}
                  onClick={() => setParams({ a: String(a.id) })}
                  className={`shrink-0 rounded-lg border px-3 py-2 text-left text-sm transition-colors ${a.id === selectedId ? "border-accent bg-accent-soft" : "border-border bg-surface hover:bg-surface-2"}`}
                >
                  <span className="block max-w-[16rem] truncate font-medium">{a.title}</span>
                  <span className="block text-xs text-muted">
                    {a.original_key ?? "—"} · {difficultyLabel(a.difficulty)} · {a.contributor.username}
                    {a.status === "draft" ? ` · ${t.song.draft}` : ""}
                  </span>
                </button>
              ))}
            </div>
          )}
          {arrangements.data?.length === 0 && (
            <EmptyState title={t.song.noArrangements} action={<ButtonLink to={`/editor/new?song=${id}`}>{t.song.addArrangement}</ButtonLink>} />
          )}
          {arrangement.isLoading && <LoadingState />}
          {arrangement.error && <ErrorState error={arrangement.error} onRetry={() => arrangement.refetch()} />}
          {arrangement.data && (
            <ArrangementView
              arrangement={arrangement.data}
              semitones={semitones}
              onSemitones={setSemitones}
              videoId={song.data.media[0]?.external_id}
              aside={
                <Card className="p-4">
                  <MediaSection song={song.data} arrangementId={selectedId} />
                </Card>
              }
            />
          )}
          {!arrangement.data && arrangements.data?.length === 0 && (
            <Card className="p-4">
              <MediaSection song={song.data} arrangementId={null} />
            </Card>
          )}
      </div>
    </div>
  );
}
