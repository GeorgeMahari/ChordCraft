import { Link } from "react-router-dom";
import { Star, Video } from "lucide-react";
import type { ArrangementSummary, SongSummary } from "../../lib/types";
import { useT } from "../../i18n";
import { difficultyLabel, formatDate, typeLabel } from "../../lib/format";
import { Badge } from "../ui/Card";

export function SongCard({ song }: { song: SongSummary }) {
  const t = useT();
  return (
    <Link
      to={`/songs/${song.id}`}
      className="group flex flex-col gap-3 rounded-xl border border-border bg-surface p-4 transition-colors hover:border-accent/50 hover:bg-surface-2"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate font-semibold group-hover:text-accent-strong">{song.title}</h3>
          <p className="truncate text-sm text-muted">{song.artist}</p>
        </div>
        {song.is_demo && (
          <Badge title={t.common.demoHint}>{t.common.demo}</Badge>
        )}
      </div>
      <div className="mt-auto flex flex-wrap items-center gap-1.5 text-xs">
        <Badge tone="accent">{t.catalog.arrangements(song.arrangement_count)}</Badge>
        {song.keys.slice(0, 3).map((key) => (
          <Badge key={key}>
            <span className="font-mono">{key}</span>
          </Badge>
        ))}
        {song.difficulties.map((d) => (
          <Badge key={d}>{difficultyLabel(d)}</Badge>
        ))}
        {song.has_video && (
          <Badge>
            <Video size={12} aria-hidden="true" /> {t.catalog.video}
          </Badge>
        )}
      </div>
    </Link>
  );
}

export function ArrangementCard({ arrangement, showSong = true }: { arrangement: ArrangementSummary; showSong?: boolean }) {
  const t = useT();
  return (
    <Link
      to={`/songs/${arrangement.song_id}?a=${arrangement.id}`}
      className="group flex flex-col gap-2 rounded-xl border border-border bg-surface p-4 transition-colors hover:border-accent/50 hover:bg-surface-2"
    >
      {showSong && (
        <p className="truncate text-sm">
          <span className="font-semibold group-hover:text-accent-strong">{arrangement.song_title}</span>
          <span className="text-muted"> · {arrangement.song_artist}</span>
        </p>
      )}
      <p className="truncate text-sm text-muted">{arrangement.title}</p>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge>{typeLabel(arrangement.arrangement_type)}</Badge>
        <Badge>{difficultyLabel(arrangement.difficulty)}</Badge>
        {arrangement.original_key && (
          <Badge>
            <span className="font-mono">{arrangement.original_key}</span>
          </Badge>
        )}
        {arrangement.status === "draft" && <Badge tone="warning">{t.song.draft}</Badge>}
        {arrangement.source_type !== "user" && <Badge tone="warning">{t.song.source[arrangement.source_type]}</Badge>}
        {arrangement.is_demo && <Badge title={t.common.demoHint}>{t.common.demo}</Badge>}
      </div>
      <div className="flex items-center justify-between text-xs text-subtle">
        <span>
          {t.common.by} {arrangement.contributor.display_name || arrangement.contributor.username} · {formatDate(arrangement.updated_at)}
        </span>
        {arrangement.rating_average !== null && (
          <span className="flex items-center gap-1">
            <Star size={12} aria-hidden="true" /> {arrangement.rating_average.toFixed(1)}
          </span>
        )}
      </div>
    </Link>
  );
}
