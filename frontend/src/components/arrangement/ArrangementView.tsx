import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { Flag, GitPullRequest, Heart, History, ListChecks, Pencil, PlayCircle, Star } from "lucide-react";
import { api, errorMessage } from "../../lib/api";
import type { ArrangementDetail } from "../../lib/types";
import { useT } from "../../i18n";
import { useAuth } from "../../stores/auth";
import { difficultyLabel, formatDate, typeLabel } from "../../lib/format";
import { useFavorites, useInvalidateArrangement, useToggleFavorite } from "../../lib/hooks";
import { Badge, Card } from "../ui/Card";
import { Button, ButtonLink } from "../ui/Button";
import { InlineAlert } from "../ui/States";
import { toast } from "../ui/Toast";
import { SheetRenderer } from "../music/SheetRenderer";
import { TransposeControl } from "../music/TransposeControl";
import { ChordPanel } from "../music/ChordPanel";
import { CorrectionsDialog, HistoryDialog, ProposalsDialog, ReportDialog } from "./Dialogs";

interface Props {
  arrangement: ArrangementDetail;
  semitones: number;
  onSemitones: (value: number) => void;
  videoId?: string | null;
  /** Extra sidebar content (e.g. the song's linked videos). */
  aside?: ReactNode;
}

function Meta({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-subtle">{label}</dt>
      <dd className="text-sm font-medium">{value}</dd>
    </div>
  );
}

export function ArrangementView({ arrangement, semitones, onSemitones, videoId, aside }: Props) {
  const t = useT();
  const user = useAuth((s) => s.user);
  const [chord, setChord] = useState<string | null>(arrangement.view.chords[0] ?? null);
  const [dialog, setDialog] = useState<"report" | "history" | "proposals" | "corrections" | null>(null);
  const favorites = useFavorites();
  const toggleFavorite = useToggleFavorite();
  const invalidate = useInvalidateArrangement();
  const favorite = favorites.data?.find((f) => f.arrangement?.id === arrangement.id);
  const isOwner = user?.id === arrangement.contributor.id;

  const rate = useMutation({
    mutationFn: (value: number) => api(`/api/arrangements/${arrangement.id}/rating`, { method: "PUT", body: { value } }),
    onSuccess: () => invalidate(arrangement.id),
    onError: (err) => toast.error(errorMessage(err)),
  });

  const requireUser = (action: () => void) => () => (user ? action() : toast.info(t.common.loginRequired));
  const tone = arrangement.validation_status === "community_verified" ? "success" : arrangement.validation_status === "disputed" ? "danger" : "neutral";
  const hasTab = arrangement.view.lines.some((l) => l.kind === "tab");

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_18rem]">
      <div className="flex min-w-0 flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="mr-2 text-xl font-semibold">{arrangement.title}</h2>
          <Badge tone={tone}>{t.song.validation[arrangement.validation_status]}</Badge>
          {arrangement.source_type !== "user" && (
            <Badge tone="warning" title={arrangement.analysis_method ? `${arrangement.analysis_method} ${arrangement.analysis_version ?? ""}` : undefined}>
              {t.song.source[arrangement.source_type]}
            </Badge>
          )}
          {arrangement.status === "draft" && <Badge tone="warning">{t.song.draft}</Badge>}
          {arrangement.is_demo && <Badge title={t.common.demoHint}>{t.common.demo}</Badge>}
        </div>

        <Card className="p-4">
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-7">
            <Meta label={t.song.key} value={<span className="font-mono">{arrangement.original_key ?? t.common.unknown}</span>} />
            <Meta label={t.song.tempo} value={arrangement.tempo_bpm ? `${arrangement.tempo_bpm} BPM` : t.common.unknown} />
            <Meta label={t.song.tuning} value={<span className="font-mono text-xs">{arrangement.tuning}</span>} />
            <Meta label={t.song.capo} value={arrangement.capo_fret ? t.song.capoFret(arrangement.capo_fret) : t.song.noCapo} />
            <Meta label={t.song.difficulty} value={difficultyLabel(arrangement.difficulty)} />
            <Meta label={t.song.type} value={typeLabel(arrangement.arrangement_type)} />
            <Meta label={t.common.version} value={`v${arrangement.version} · ${formatDate(arrangement.updated_at)}`} />
          </dl>
          <p className="mt-3 text-xs text-muted">
            {t.song.contributor}: <Link className="text-accent-strong hover:underline" to={`/users/${arrangement.contributor.username}`}>{arrangement.contributor.display_name || arrangement.contributor.username}</Link>
          </p>
        </Card>

        <div className="flex flex-wrap gap-2">
          <ButtonLink to={`/player/${arrangement.id}${videoId ? `?v=${videoId}` : ""}`} size="sm">
            <PlayCircle size={16} aria-hidden="true" /> {t.song.openInPlayer}
          </ButtonLink>
          <Button
            size="sm"
            variant="secondary"
            onClick={requireUser(() => toggleFavorite.mutate({ favoriteId: favorite?.id, target: { arrangement_id: arrangement.id } }))}
            aria-pressed={!!favorite}
          >
            <Heart size={16} aria-hidden="true" className={favorite ? "fill-current text-accent-strong" : ""} /> {favorite ? t.song.unfavorite : t.song.favorite}
          </Button>
          {isOwner ? (
            <ButtonLink to={`/editor/${arrangement.id}`} size="sm" variant="secondary">
              <Pencil size={16} aria-hidden="true" /> {t.common.edit}
            </ButtonLink>
          ) : (
            arrangement.status === "published" && (
              <ButtonLink to={user ? `/editor/${arrangement.id}/propose` : "/login"} size="sm" variant="secondary">
                <GitPullRequest size={16} aria-hidden="true" /> {t.song.propose}
              </ButtonLink>
            )
          )}
          <Button size="sm" variant="ghost" onClick={() => setDialog("history")}>
            <History size={16} aria-hidden="true" /> {t.song.history}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setDialog("proposals")}>
            <GitPullRequest size={16} aria-hidden="true" /> {t.song.proposals}
            {arrangement.pending_proposals > 0 && <Badge tone="warning">{arrangement.pending_proposals}</Badge>}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setDialog("corrections")}>
            <ListChecks size={16} aria-hidden="true" /> {t.song.corrections}
            {arrangement.pending_corrections > 0 && <Badge tone="warning">{arrangement.pending_corrections}</Badge>}
          </Button>
          {!isOwner && (
            <Button size="sm" variant="ghost" onClick={requireUser(() => setDialog("report"))}>
              <Flag size={16} aria-hidden="true" /> {t.song.report}
            </Button>
          )}
        </div>

        <Card className="p-4">
          <TransposeControl semitones={semitones} onChange={onSemitones} originalKey={arrangement.original_key} currentKey={arrangement.view.key} />
          {hasTab && semitones !== 0 && <p className="mt-2 text-xs text-muted">{t.song.tabNotTransposed}</p>}
        </Card>

        {arrangement.view.unsupported_chords.length > 0 && (
          <InlineAlert tone="warning">
            {t.song.unsupported}: <span className="font-mono">{arrangement.view.unsupported_chords.join(", ")}</span>
          </InlineAlert>
        )}

        <Card className="p-4 sm:p-6">
          {arrangement.view.lines.length > 0 && arrangement.tablature_content.trim() ? (
            <SheetRenderer lines={arrangement.view.lines} onChordClick={setChord} activeChord={chord} />
          ) : (
            <p className="text-sm text-muted">—</p>
          )}
        </Card>

        <section>
          <h3 className="mb-2 text-sm font-semibold">{t.song.progression}</h3>
          {arrangement.event_display.length ? (
            <div className="flex flex-wrap gap-1.5">
              {arrangement.event_display.map((label, i) => (
                <button
                  key={arrangement.chord_events[i]?.id ?? i}
                  onClick={() => setChord(arrangement.event_chords[i] ?? label)}
                  className="rounded-md border border-border bg-surface-2 px-2.5 py-1 font-mono text-sm font-semibold text-chord hover:border-accent/50"
                >
                  {label}
                </button>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted">{t.song.noProgression}</p>
          )}
        </section>
      </div>

      <aside className="flex flex-col gap-4">
        {aside}
        {arrangement.view.sections.length > 0 && (
          <Card className="p-4">
            <h3 className="mb-2 text-sm font-semibold">{t.song.sections}</h3>
            <ol className="flex flex-col gap-1 text-sm text-muted">
              {arrangement.view.sections.map((s, i) => (
                <li key={`${s.title}-${i}`}>{i + 1}. {s.title}</li>
              ))}
            </ol>
          </Card>
        )}
        <Card className="p-4">
          <h3 className="mb-3 text-sm font-semibold">{t.song.chordsInSong}</h3>
          <div className="mb-4 flex flex-wrap gap-1.5">
            {arrangement.view.chords.map((c, i) => (
              <button
                key={c}
                onClick={() => setChord(c)}
                aria-pressed={chord === c}
                className={`rounded-md border px-2 py-0.5 font-mono text-sm font-semibold ${chord === c ? "border-accent bg-accent-soft text-chord" : "border-border text-chord hover:border-accent/50"}`}
              >
                {arrangement.view.chords_display[i] ?? c}
              </button>
            ))}
          </div>
          <ChordPanel key={chord ?? ""} name={chord} compact />
        </Card>
        <Card className="p-4">
          <h3 className="mb-2 text-sm font-semibold">{t.song.rating}</h3>
          <div className="flex items-center gap-1" role="group" aria-label={t.song.rate}>
            {[1, 2, 3, 4, 5].map((value) => (
              <button
                key={value}
                disabled={isOwner}
                onClick={requireUser(() => rate.mutate(value))}
                aria-label={`${value} / 5`}
                className="text-subtle hover:text-warning disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Star size={20} className={(arrangement.my_rating ?? 0) >= value ? "fill-warning text-warning" : ""} />
              </button>
            ))}
          </div>
          <p className="mt-1 text-xs text-muted">
            {arrangement.rating_average !== null ? `${arrangement.rating_average.toFixed(1)} · ${t.song.ratingCount(arrangement.rating_count)}` : t.song.noRatings}
          </p>
        </Card>
      </aside>

      <ReportDialog arrangementId={arrangement.id} open={dialog === "report"} onClose={() => setDialog(null)} />
      <HistoryDialog arrangement={arrangement} open={dialog === "history"} onClose={() => setDialog(null)} />
      <ProposalsDialog arrangement={arrangement} open={dialog === "proposals"} onClose={() => setDialog(null)} />
      <CorrectionsDialog arrangement={arrangement} open={dialog === "corrections"} onClose={() => setDialog(null)} />
    </div>
  );
}
