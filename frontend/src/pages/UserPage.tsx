import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import type { ProfileResponse } from "../lib/types";
import { useT } from "../i18n";
import { formatDate } from "../lib/format";
import { Card, SectionHeader } from "../components/ui/Card";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import { ArrangementCard } from "../components/music/Cards";

export default function UserPage() {
  const t = useT();
  const { username } = useParams();
  const profile = useQuery({ queryKey: ["user", username], queryFn: () => api<ProfileResponse>(`/api/users/${encodeURIComponent(username!)}`) });
  if (profile.isLoading) return <LoadingState />;
  if (profile.error) return <ErrorState error={profile.error} />;
  const data = profile.data!;
  return (
    <div className="flex flex-col gap-6">
      <SectionHeader as="h1" title={data.user.display_name || data.user.username} hint={`@${data.user.username} · ${t.profile.memberSince} ${formatDate(data.user.created_at)}`} />
      {data.user.bio && <p className="max-w-2xl text-muted">{data.user.bio}</p>}
      <div className="grid grid-cols-3 gap-3 sm:max-w-lg">
        {Object.entries(data.stats).map(([key, value]) => (
          <Card key={key} className="p-3 text-center">
            <p className="text-2xl font-semibold">{value}</p>
            <p className="text-xs text-muted">{t.profile.stats[key] ?? key}</p>
          </Card>
        ))}
      </div>
      {data.arrangements.length === 0 ? (
        <EmptyState title={t.profile.noMine} />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.arrangements.map((a) => <ArrangementCard key={a.id} arrangement={a} />)}
        </div>
      )}
    </div>
  );
}
