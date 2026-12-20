import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import type { Page, SongSummary } from "../lib/types";
import { useT } from "../i18n";
import { Button, ButtonLink } from "../components/ui/Button";
import { Card, SectionHeader } from "../components/ui/Card";
import { Input, Select } from "../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import { SongCard } from "../components/music/Cards";

const FILTERS = ["q", "chord", "key", "difficulty", "arrangement_type", "sort"] as const;
type FilterKey = (typeof FILTERS)[number];

export function CatalogPage() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const [draft, setDraft] = useState<Record<FilterKey, string>>(() =>
    Object.fromEntries(FILTERS.map((k) => [k, params.get(k) ?? ""])) as Record<FilterKey, string>,
  );

  useEffect(() => {
    setDraft(Object.fromEntries(FILTERS.map((k) => [k, params.get(k) ?? ""])) as Record<FilterKey, string>);
  }, [params]);

  const query = Object.fromEntries(FILTERS.map((k) => [k, params.get(k) ?? ""]));
  const songs = useQuery({
    queryKey: ["songs", query, page],
    queryFn: () => api<Page<SongSummary>>("/api/songs", { query: { ...query, page, page_size: 20 } }),
    placeholderData: keepPreviousData,
  });

  const apply = (next: Record<string, string>, nextPage = 1) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(next)) if (value) search.set(key, value);
    if (nextPage > 1) search.set("page", String(nextPage));
    setParams(search);
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    apply(draft);
  };

  const update = (key: FilterKey, value: string, immediate = false) => {
    const next = { ...draft, [key]: value };
    setDraft(next);
    if (immediate) apply(next);
  };

  return (
    <div className="flex flex-col gap-6">
      <SectionHeader as="h1" title={t.catalog.title} hint={t.catalog.subtitle} />
      <Card className="p-4">
        <form onSubmit={onSubmit} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6" role="search">
          <Input wrapperClassName="lg:col-span-2" label={t.catalog.query} value={draft.q} onChange={(e) => update("q", e.target.value)} />
          <Input label={t.catalog.chord} placeholder={t.catalog.chordPlaceholder} value={draft.chord} onChange={(e) => update("chord", e.target.value)} className="font-mono" />
          <Input label={t.catalog.key} placeholder={t.catalog.keyPlaceholder} value={draft.key} onChange={(e) => update("key", e.target.value)} className="font-mono" />
          <Select label={t.catalog.difficulty} value={draft.difficulty} onChange={(e) => update("difficulty", e.target.value, true)}>
            <option value="">{t.catalog.any}</option>
            {Object.entries(t.enums.difficulty).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </Select>
          <Select label={t.catalog.type} value={draft.arrangement_type} onChange={(e) => update("arrangement_type", e.target.value, true)}>
            <option value="">{t.catalog.any}</option>
            {Object.entries(t.enums.arrangementType).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </Select>
          <div className="flex flex-wrap items-end gap-2 sm:col-span-2 lg:col-span-6">
            <Select wrapperClassName="w-48" label={t.catalog.sort} value={draft.sort || "relevance"} onChange={(e) => update("sort", e.target.value === "relevance" ? "" : e.target.value, true)}>
              <option value="relevance">{t.catalog.sortRelevance}</option>
              <option value="newest">{t.catalog.sortNewest}</option>
              <option value="popular">{t.catalog.sortPopular}</option>
              <option value="title">{t.catalog.sortTitle}</option>
            </Select>
            <Button type="submit">{t.common.search}</Button>
            <Button variant="ghost" onClick={() => apply({})}>{t.catalog.reset}</Button>
          </div>
        </form>
      </Card>

      {songs.isLoading && <LoadingState />}
      {songs.error && <ErrorState error={songs.error} onRetry={() => songs.refetch()} />}
      {songs.data && (
        <>
          <p className="text-sm text-muted" aria-live="polite">{t.catalog.results(songs.data.total)}</p>
          {songs.data.items.length === 0 ? (
            <EmptyState title={t.catalog.empty} body={t.catalog.emptyHint} action={<ButtonLink to="/editor/new">{t.home.contribute}</ButtonLink>} />
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {songs.data.items.map((song) => (
                <SongCard key={song.id} song={song} />
              ))}
            </div>
          )}
          {songs.data.pages > 1 && (
            <nav className="flex items-center justify-center gap-3" aria-label="Paginare">
              <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => apply(query as Record<string, string>, page - 1)}>
                {t.common.previous}
              </Button>
              <span className="text-sm text-muted">{t.common.pageOf(page, songs.data.pages)}</span>
              <Button variant="secondary" size="sm" disabled={page >= songs.data.pages} onClick={() => apply(query as Record<string, string>, page + 1)}>
                {t.common.next}
              </Button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}
