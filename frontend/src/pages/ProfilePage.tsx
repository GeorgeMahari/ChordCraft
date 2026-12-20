import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import type { ActivityItem, ArrangementSummary, User } from "../lib/types";
import { useT } from "../i18n";
import { useAuth } from "../stores/auth";
import { formatDate } from "../lib/format";
import { useFavorites, useToggleFavorite } from "../lib/hooks";
import { Badge, Card, SectionHeader } from "../components/ui/Card";
import { Button, buttonClass } from "../components/ui/Button";
import { Input, Textarea } from "../components/ui/Field";
import { EmptyState, LoadingState } from "../components/ui/States";
import { toast } from "../components/ui/Toast";
import { ArrangementCard, SongCard } from "../components/music/Cards";

export default function ProfilePage() {
  const t = useT();
  const { user, setUser } = useAuth();
  const [profile, setProfile] = useState({ display_name: user?.display_name ?? "", bio: user?.bio ?? "" });
  useEffect(() => setProfile({ display_name: user?.display_name ?? "", bio: user?.bio ?? "" }), [user]);

  const favorites = useFavorites();
  const toggle = useToggleFavorite();
  const mine = useQuery({ queryKey: ["my-arrangements"], queryFn: () => api<ArrangementSummary[]>("/api/users/me/arrangements") });
  const activity = useQuery({ queryKey: ["my-activity"], queryFn: () => api<ActivityItem[]>("/api/users/me/activity") });
  const saveProfile = useMutation({
    mutationFn: () => api<User>("/api/users/me", { method: "PATCH", body: profile }),
    onSuccess: (u) => {
      setUser(u);
      toast.success(t.profile.saved);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  if (!user) return null;
  return (
    <div className="flex flex-col gap-8">
      <SectionHeader as="h1" title={t.profile.title} hint={`@${user.username} · ${t.profile.memberSince} ${formatDate(user.created_at)}`} />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[22rem_1fr]">
        <Card className="flex h-fit flex-col gap-4 p-4">
          <Input label={t.profile.displayName} value={profile.display_name} maxLength={64} onChange={(e) => setProfile({ ...profile, display_name: e.target.value })} />
          <Textarea label={t.profile.bio} rows={4} maxLength={500} value={profile.bio} onChange={(e) => setProfile({ ...profile, bio: e.target.value })} />
          <Button onClick={() => saveProfile.mutate()} loading={saveProfile.isPending}>{t.common.save}</Button>
          <a href="/api/users/me/export" download="chordcraft-export.json" className={buttonClass("ghost", "sm")}>
            <Download size={14} aria-hidden="true" /> {t.profile.export}
          </a>
          <Link to={`/users/${user.username}`} className="text-xs text-accent-strong hover:underline">/users/{user.username}</Link>
        </Card>
        <div className="flex flex-col gap-8">
          <section>
            <SectionHeader title={t.profile.mine} />
            {mine.isLoading && <LoadingState />}
            {mine.data?.length === 0 && <EmptyState title={t.profile.noMine} />}
            <div className="grid gap-3 sm:grid-cols-2">
              {mine.data?.map((a) => <ArrangementCard key={a.id} arrangement={a} />)}
            </div>
          </section>
          <section>
            <SectionHeader title={t.profile.favorites} />
            {favorites.isLoading && <LoadingState />}
            {favorites.data?.length === 0 && <EmptyState title={t.profile.noFavorites} />}
            <div className="grid gap-3 sm:grid-cols-2">
              {favorites.data?.map((f) => (
                <div key={f.id} className="relative">
                  {f.song ? <SongCard song={f.song} /> : f.arrangement ? <ArrangementCard arrangement={f.arrangement} /> : null}
                  <button
                    onClick={() => toggle.mutate({ favoriteId: f.id, target: {} })}
                    className="absolute bottom-3 right-3 rounded bg-surface-3 px-2 py-0.5 text-xs text-muted hover:text-danger"
                  >
                    {t.profile.remove}
                  </button>
                </div>
              ))}
            </div>
          </section>
          <section>
            <SectionHeader title={t.profile.activity} />
            {activity.data?.length === 0 && <EmptyState title={t.profile.noActivity} />}
            <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-surface">
              {activity.data?.map((item, i) => (
                <li key={i} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
                  <Badge>{t.profile.activityKind[item.kind]}</Badge>
                  <Link to={`/songs/${item.song_id}?a=${item.arrangement_id}`} className="font-medium hover:text-accent-strong">
                    {item.song_title}
                  </Link>
                  <span className="text-muted">· {item.summary}</span>
                  {item.status && <Badge tone={item.status === "accepted" ? "success" : item.status === "rejected" ? "danger" : "warning"}>{t.proposals.status[item.status as "pending"] ?? item.status}</Badge>}
                  <span className="ml-auto text-xs text-subtle">{formatDate(item.created_at)}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}
