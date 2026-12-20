import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Mic2, PlayCircle, PlusCircle, Search } from "lucide-react";
import { api } from "../lib/api";
import type { HomeFeed, SongSummary } from "../lib/types";
import { useT } from "../i18n";
import { APP } from "../config/app";
import { Button, ButtonLink } from "../components/ui/Button";
import { SectionHeader } from "../components/ui/Card";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import { ArrangementCard, SongCard } from "../components/music/Cards";

function SongGrid({ songs }: { songs: SongSummary[] }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {songs.map((song) => (
        <SongCard key={song.id} song={song} />
      ))}
    </div>
  );
}

export function HomePage() {
  const t = useT();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const feed = useQuery({ queryKey: ["home"], queryFn: () => api<HomeFeed>("/api/home") });

  const onSearch = (event: FormEvent) => {
    event.preventDefault();
    navigate(query.trim() ? `/catalog?q=${encodeURIComponent(query.trim())}` : "/catalog");
  };

  return (
    <div className="flex flex-col gap-12">
      <section className="relative overflow-hidden rounded-2xl border border-border bg-surface px-6 py-12 sm:px-10 sm:py-16">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,var(--accent-soft),transparent_60%)]" aria-hidden="true" />
        <div className="relative max-w-3xl">
          <p className="mb-3 text-sm font-medium text-accent-strong">{APP.name}</p>
          <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">{t.home.heroTitle}</h1>
          <p className="mt-4 text-base text-muted sm:text-lg">{t.home.heroSubtitle}</p>
          <form onSubmit={onSearch} className="mt-8 flex flex-col gap-2 sm:flex-row" role="search">
            <label htmlFor="home-search" className="sr-only">
              {t.common.search}
            </label>
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-subtle" size={18} aria-hidden="true" />
              <input
                id="home-search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t.home.searchPlaceholder}
                className="h-12 w-full rounded-xl border border-border bg-bg pl-10 pr-4 text-base text-text placeholder:text-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30"
              />
            </div>
            <Button type="submit" size="lg">
              {t.common.search}
            </Button>
          </form>
          <div className="mt-6 flex flex-wrap gap-2">
            <ButtonLink to="/player" variant="secondary">
              <PlayCircle size={16} aria-hidden="true" /> {t.home.openPlayer}
            </ButtonLink>
            <ButtonLink to="/analysis" variant="secondary">
              <Mic2 size={16} aria-hidden="true" /> {t.home.analyze}
            </ButtonLink>
            <ButtonLink to="/editor/new" variant="ghost">
              <PlusCircle size={16} aria-hidden="true" /> {t.home.contribute}
            </ButtonLink>
          </div>
        </div>
      </section>

      {feed.isLoading && <LoadingState />}
      {feed.error && <ErrorState error={feed.error} onRetry={() => feed.refetch()} />}
      {feed.data && feed.data.total_published === 0 && (
        <EmptyState
          title={t.home.emptyTitle}
          body={t.home.emptyBody}
          action={<ButtonLink to="/editor/new">{t.home.contribute}</ButtonLink>}
        />
      )}
      {feed.data && feed.data.total_published > 0 && (
        <>
          <section>
            <SectionHeader title={t.home.popular} hint={t.home.popularHint} />
            {feed.data.popular.length ? <SongGrid songs={feed.data.popular} /> : <p className="text-sm text-muted">{t.home.popularEmpty}</p>}
          </section>
          <section>
            <SectionHeader title={t.home.recentSongs} hint={t.home.publishedCount(feed.data.total_published)} action={<ButtonLink to="/catalog?sort=newest" variant="ghost" size="sm">{t.common.seeAll}</ButtonLink>} />
            <SongGrid songs={feed.data.recent_songs} />
          </section>
          <section>
            <SectionHeader title={t.home.recentArrangements} />
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {feed.data.recent_arrangements.map((a) => (
                <ArrangementCard key={a.id} arrangement={a} />
              ))}
            </div>
          </section>
          {feed.data.beginner_friendly.length > 0 && (
            <section>
              <SectionHeader title={t.home.beginner} hint={t.home.beginnerHint} action={<ButtonLink to="/catalog?difficulty=beginner" variant="ghost" size="sm">{t.common.seeAll}</ButtonLink>} />
              <SongGrid songs={feed.data.beginner_friendly} />
            </section>
          )}
        </>
      )}
    </div>
  );
}
