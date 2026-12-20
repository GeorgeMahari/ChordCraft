import { useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import type { DictionaryResponse } from "../lib/types";
import { useT } from "../i18n";
import { Card, SectionHeader } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Field";
import { ErrorState, InlineAlert, LoadingState } from "../components/ui/States";
import { ChordDiagram } from "../components/music/ChordDiagram";
import { useChordInfo } from "../components/music/ChordPanel";

function ChordDetail({ name }: { name: string }) {
  const t = useT();
  const info = useChordInfo(name);
  if (info.isLoading) return <LoadingState />;
  if (info.error) return <ErrorState error={info.error} compact />;
  if (!info.data) return null;
  const data = info.data;
  return (
    <div className="flex flex-col gap-5">
      <div>
        <h2 className="font-mono text-4xl font-bold text-chord">{data.display}</h2>
        <p className="text-muted">{data.quality_label}</p>
      </div>
      <dl className="grid gap-4 sm:grid-cols-2">
        <div>
          <dt className="text-xs text-subtle">{t.dictionary.notes}</dt>
          <dd className="mt-1 flex flex-wrap gap-1.5">
            {data.notes.map((n) => (
              <span key={n} className="rounded-md bg-accent-soft px-2 py-1 font-mono text-sm font-semibold text-accent-strong">{n}</span>
            ))}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-subtle">{t.dictionary.intervals}</dt>
          <dd className="mt-1 font-mono text-sm">{data.intervals.join(" · ")}</dd>
        </div>
      </dl>
      <div>
        <h3 className="mb-3 text-sm font-semibold">{t.dictionary.voicings}</h3>
        {data.voicings.length === 0 ? (
          <InlineAlert tone="warning">{t.dictionary.noVoicing}</InlineAlert>
        ) : (
          <>
            <div className="flex flex-wrap gap-4">
              {data.voicings.map((v, i) => (
                <figure key={i} className="flex flex-col items-center gap-1 rounded-lg border border-border p-3">
                  <ChordDiagram voicing={v} label={data.display} size={130} />
                  <figcaption className="text-center text-xs text-muted">
                    {v.source === "curated" ? t.dictionary.curated : t.dictionary.movable}
                    {v.barre_fret ? ` · ${t.dictionary.fret(v.barre_fret)}` : ""}
                    <span className="block font-mono text-subtle">{v.frets.map((f) => (f < 0 ? "x" : f)).join(" ")}</span>
                    {!v.fingers && <span className="block text-subtle">{t.dictionary.noFingers}</span>}
                  </figcaption>
                </figure>
              ))}
            </div>
            <p className="mt-3 text-xs text-subtle">{t.dictionary.fingers}</p>
            <p className="text-xs text-subtle">{t.dictionary.verified}</p>
          </>
        )}
      </div>
    </div>
  );
}

export default function DictionaryPage() {
  const t = useT();
  const navigate = useNavigate();
  const { chordName } = useParams();
  const selected = chordName ?? "C";
  const [search, setSearch] = useState("");
  const dictionary = useQuery({ queryKey: ["dictionary"], queryFn: () => api<DictionaryResponse>("/api/chords"), staleTime: Infinity });
  const [root, setRoot] = useState("C");

  const open = (name: string) => navigate(`/chords/${encodeURIComponent(name)}`);
  const onSearch = (e: FormEvent) => {
    e.preventDefault();
    if (search.trim()) open(search.trim());
  };

  return (
    <div className="flex flex-col gap-6">
      <SectionHeader as="h1" title={t.dictionary.title} hint={t.dictionary.subtitle} />
      <form onSubmit={onSearch} className="flex max-w-md gap-2" role="search">
        <Input wrapperClassName="flex-1" aria-label={t.dictionary.search} placeholder={t.dictionary.search} className="font-mono" value={search} onChange={(e) => setSearch(e.target.value)} />
        <Button type="submit">{t.common.search}</Button>
      </form>
      {dictionary.error && <ErrorState error={dictionary.error} />}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[22rem_1fr]">
        <Card className="h-fit p-4">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">{t.dictionary.root}</h2>
          <div className="mb-4 grid grid-cols-6 gap-1">
            {dictionary.data?.roots.map((r) => (
              <button
                key={r}
                onClick={() => setRoot(r)}
                aria-pressed={root === r}
                className={`rounded-md py-1.5 font-mono text-sm font-semibold ${root === r ? "bg-accent text-on-accent" : "bg-surface-2 hover:bg-surface-3"}`}
              >
                {r}
              </button>
            ))}
          </div>
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">{t.dictionary.quality}</h2>
          <ul className="flex flex-col gap-0.5">
            {dictionary.data?.qualities.map((q) => {
              const name = `${root}${q.quality}`;
              const entry = dictionary.data?.entries.find((e) => e.name === name);
              return (
                <li key={q.quality}>
                  <button
                    onClick={() => open(name)}
                    className={`flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-sm ${selected === name ? "bg-accent-soft" : "hover:bg-surface-2"}`}
                  >
                    <span>
                      <span className="font-mono font-semibold text-chord">{name}</span> <span className="text-muted">{q.quality_label}</span>
                    </span>
                    <span className="text-xs text-subtle">{entry?.voicing_count ? entry.voicing_count : "—"}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </Card>
        <Card className="p-6">
          <ChordDetail key={selected} name={selected} />
        </Card>
      </div>
    </div>
  );
}
