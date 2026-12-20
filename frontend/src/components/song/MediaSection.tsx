import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PlayCircle, Trash2, Video } from "lucide-react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../../lib/api";
import type { Media, SongDetail } from "../../lib/types";
import { useT } from "../../i18n";
import { useAuth } from "../../stores/auth";
import { Button, IconButton } from "../ui/Button";
import { Input } from "../ui/Field";
import { toast } from "../ui/Toast";

/** Linked YouTube videos. Thumbnails come from YouTube's image CDN via the official embed flow. */
export function MediaSection({ song, arrangementId }: { song: SongDetail; arrangementId: number | null }) {
  const t = useT();
  const user = useAuth((s) => s.user);
  const client = useQueryClient();
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);

  const add = useMutation({
    mutationFn: () => api<Media>(`/api/songs/${song.id}/media`, { body: { url } }),
    onSuccess: () => {
      setUrl("");
      setError(null);
      toast.success(t.song.videoAdded);
      void client.invalidateQueries({ queryKey: ["song", song.id] });
    },
    onError: (err) => setError(errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api(`/api/media/${id}`, { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["song", song.id] }),
    onError: (err) => toast.error(errorMessage(err)),
  });

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (url.trim()) add.mutate();
  };

  return (
    <div className="flex flex-col gap-3">
      <h2 className="flex items-center gap-2 text-sm font-semibold"><Video size={16} aria-hidden="true" /> {t.song.videos}</h2>
      {song.media.length === 0 && <p className="text-sm text-muted">{t.song.noVideos}</p>}
      <ul className="flex flex-col gap-2">
        {song.media.map((media) => (
          <li key={media.id} className="flex items-center gap-3 rounded-lg border border-border bg-surface-2 p-2">
            <img src={`https://i.ytimg.com/vi/${media.external_id}/mqdefault.jpg`} alt="" className="h-12 w-20 shrink-0 rounded object-cover" loading="lazy" />
            <div className="min-w-0 flex-1 text-sm">
              <p className="truncate">{media.title ?? `YouTube · ${media.external_id}`}</p>
              {media.channel && <p className="truncate text-xs text-muted">{media.channel}</p>}
            </div>
            {arrangementId && (
              <Link to={`/player/${arrangementId}?v=${media.external_id}`} className="text-accent-strong hover:text-accent" title={t.song.openInPlayer} aria-label={t.song.openInPlayer}>
                <PlayCircle size={20} />
              </Link>
            )}
            {user && (user.id === media.added_by_id || user.role === "moderator") && (
              <IconButton size="sm" label={t.song.removeVideo} onClick={() => remove.mutate(media.id)}>
                <Trash2 size={15} />
              </IconButton>
            )}
          </li>
        ))}
      </ul>
      {user && (
        <form onSubmit={onSubmit} className="flex items-end gap-2">
          <Input wrapperClassName="flex-1" label={t.song.addVideo} placeholder="https://youtu.be/…" value={url} error={error} onChange={(e) => setUrl(e.target.value)} />
          <Button type="submit" variant="secondary" loading={add.isPending} disabled={!url.trim()}>
            {t.common.add}
          </Button>
        </form>
      )}
    </div>
  );
}
