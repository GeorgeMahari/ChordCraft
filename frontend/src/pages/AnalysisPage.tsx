import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Info, Upload } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import type { AnalysisJob, AnalysisMethodInfo, ArrangementDetail, SystemInfo } from "../lib/types";
import { useT } from "../i18n";
import { useSettings } from "../stores/settings";
import { formatDate, formatTime } from "../lib/format";
import { Badge, Card, SectionHeader } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { Checkbox, Input, Select } from "../components/ui/Field";
import { ErrorState, InlineAlert } from "../components/ui/States";
import { toast } from "../components/ui/Toast";

interface ReviewEvent {
  chord: string;
  start: number;
  end: number;
  confidence: number | null;
  detected: string;
}

function JobProgress({ job }: { job: AnalysisJob }) {
  const t = useT();
  return (
    <div className="flex flex-col gap-2" aria-live="polite">
      <div className="flex justify-between text-sm">
        <span>{t.analysis.stages[job.stage] ?? job.stage}</span>
        <span className="tabular-nums text-muted">{Math.round(job.progress * 100)}%</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-surface-3" role="progressbar" aria-valuenow={Math.round(job.progress * 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${Math.max(3, job.progress * 100)}%` }} />
      </div>
    </div>
  );
}

function ResultReview({ job }: { job: AnalysisJob }) {
  const t = useT();
  const navigate = useNavigate();
  const result = job.result!;
  const [events, setEvents] = useState<ReviewEvent[]>(() =>
    result.events.filter((e) => e.chord !== "N").map((e) => ({ chord: e.chord, start: e.start, end: e.end, confidence: e.confidence, detected: e.chord })),
  );
  const [title, setTitle] = useState("");
  const [artist, setArtist] = useState("");
  const save = useMutation({
    mutationFn: () =>
      api<ArrangementDetail>("/api/arrangements", {
        body: {
          new_song: { title: title.trim(), artist: artist.trim() },
          title: `Estimare automată (${result.method.name})`,
          arrangement_type: "chords",
          original_key: result.key,
          tempo_bpm: result.tempo_bpm && result.tempo_bpm >= 20 && result.tempo_bpm <= 320 ? result.tempo_bpm : null,
          difficulty: "intermediate",
          tablature_content: "",
          status: "draft",
          analysis_job_id: job.id,
          chord_events: events.map((e) => ({ chord_name: e.chord.trim(), start_time_seconds: e.start, duration_seconds: Math.round((e.end - e.start) * 1000) / 1000 })),
        },
      }),
    onSuccess: (a) => {
      toast.success(t.analysis.saved);
      navigate(`/songs/${a.song_id}?a=${a.id}`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">{t.analysis.results}</h2>
        <Badge tone={result.method.kind === "baseline" ? "warning" : "accent"}>
          {result.method.kind === "baseline" ? t.analysis.baselineBadge : t.analysis.modelBadge}
        </Badge>
        <span className="text-xs text-subtle">{result.method.name} v{result.method.version}</span>
      </div>
      <InlineAlert>{t.analysis.resultsHint}</InlineAlert>
      <dl className="grid grid-cols-3 gap-3 text-sm">
        <div><dt className="text-xs text-subtle">{t.analysis.estimatedKey}</dt><dd className="font-mono font-semibold">{result.key ?? "—"}</dd></div>
        <div><dt className="text-xs text-subtle">{t.analysis.estimatedTempo}</dt><dd className="font-semibold">{result.tempo_bpm ? `${result.tempo_bpm} BPM` : "—"}</dd></div>
        <div><dt className="text-xs text-subtle">{t.analysis.duration}</dt><dd className="font-semibold">{formatTime(result.duration_seconds)}</dd></div>
      </dl>
      <div className="rounded-lg bg-surface-2 p-3 text-xs text-muted">
        <p className="mb-1 flex items-center gap-1 font-medium text-text"><Info size={13} aria-hidden="true" /> {t.analysis.confidenceMeaning}</p>
        <p>{result.method.confidence_meaning ?? t.analysis.noConfidence}</p>
      </div>
      {result.warnings.length > 0 && (
        <div className="text-xs text-warning">
          <p className="font-medium">{t.analysis.warnings}</p>
          <ul className="list-disc pl-5">{result.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
      )}
      <div className="max-h-96 overflow-auto rounded-lg border border-border">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-surface text-left text-xs text-subtle">
            <tr><th className="px-3 py-2">{t.player.start}</th><th className="px-3 py-2">{t.player.chord}</th><th className="px-3 py-2">{t.player.confidence}</th><th className="px-3 py-2" /></tr>
          </thead>
          <tbody>
            {events.map((e, i) => (
              <tr key={`${e.start}-${i}`} className="border-t border-border">
                <td className="px-3 py-1.5 font-mono tabular-nums text-muted">{formatTime(e.start, true)}</td>
                <td className="px-3 py-1.5">
                  <input
                    aria-label={`${t.player.chord} ${formatTime(e.start, true)}`}
                    value={e.chord}
                    onChange={(ev) => setEvents((list) => list.map((x, j) => (j === i ? { ...x, chord: ev.target.value } : x)))}
                    className={`h-7 w-24 rounded border bg-surface px-1.5 font-mono ${e.chord !== e.detected ? "border-success" : "border-border"}`}
                  />
                  {e.chord !== e.detected && <span className="ml-2 text-xs text-success">{t.player.eventSource.corrected}</span>}
                </td>
                <td className="px-3 py-1.5 tabular-nums text-muted">{e.confidence !== null ? e.confidence.toFixed(2) : "—"}</td>
                <td className="px-3 py-1.5 text-right">
                  <button className="text-xs text-muted hover:text-danger" onClick={() => setEvents((list) => list.filter((_, j) => j !== i))}>{t.common.delete}</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Card className="flex flex-col gap-3 p-4">
        <h3 className="text-sm font-semibold">{t.analysis.saveTitle}</h3>
        <p className="text-xs text-muted">{t.analysis.saveHint}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input label={t.editor.songTitle} value={title} onChange={(e) => setTitle(e.target.value)} />
          <Input label={t.editor.artist} value={artist} onChange={(e) => setArtist(e.target.value)} />
        </div>
        <Button className="self-start" onClick={() => save.mutate()} disabled={!title.trim() || !artist.trim() || events.length === 0} loading={save.isPending}>
          {t.analysis.saveAction}
        </Button>
      </Card>
    </div>
  );
}

export default function AnalysisPage() {
  const t = useT();
  const { analysisMethod, set } = useSettings();
  const methods = useQuery({ queryKey: ["audio-methods"], queryFn: () => api<AnalysisMethodInfo[]>("/api/audio/methods") });
  const system = useQuery({ queryKey: ["system"], queryFn: () => api<SystemInfo>("/api/system/info") });
  const recent = useQuery({ queryKey: ["audio-jobs"], queryFn: () => api<AnalysisJob[]>("/api/audio/jobs") });
  const [file, setFile] = useState<File | null>(null);
  const [rights, setRights] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const chosen = methods.data?.find((m) => m.name === analysisMethod) ?? methods.data?.find((m) => m.default);
  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.append("file", file!);
      form.append("rights_confirmed", String(rights));
      if (chosen) form.append("method", chosen.name);
      return api<AnalysisJob>("/api/audio/analyze", { form });
    },
    onSuccess: (job) => setJobId(job.id),
  });
  const job = useQuery({
    queryKey: ["audio-job", jobId],
    queryFn: () => api<AnalysisJob>(`/api/audio/jobs/${jobId}`),
    enabled: !!jobId,
    refetchInterval: (query) => (query.state.data && ["done", "failed"].includes(query.state.data.status) ? false : 800),
  });

  useEffect(() => {
    if (job.data?.status === "done") void recent.refetch();
  }, [job.data?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (file && rights) upload.mutate();
  };

  return (
    <div className="flex flex-col gap-6">
      <SectionHeader as="h1" title={t.analysis.title} hint={t.analysis.subtitle} />
      <InlineAlert tone="warning">{t.analysis.youtubeNote}</InlineAlert>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[24rem_1fr]">
        <div className="flex flex-col gap-4">
          <Card className="p-4">
            <form onSubmit={onSubmit} className="flex flex-col gap-4">
              {methods.data && (
                <Select label={t.analysis.method} value={chosen?.name ?? ""} onChange={(e) => set({ analysisMethod: e.target.value })}>
                  {methods.data.map((m) => (
                    <option key={m.name} value={m.name} disabled={!m.available}>{m.name} {m.available ? "" : `(${t.analysis.unavailable})`}</option>
                  ))}
                </Select>
              )}
              {chosen && (
                <div className="text-xs text-muted">
                  <Badge tone={chosen.kind === "baseline" ? "warning" : "accent"} className="mb-1">
                    {chosen.kind === "baseline" ? t.analysis.baselineBadge : t.analysis.modelBadge}
                  </Badge>
                  <p>{chosen.description}</p>
                  {!chosen.available && <p className="mt-1 text-danger">{chosen.unavailable_reason}</p>}
                </div>
              )}
              <div>
                <p className="mb-1.5 text-sm font-medium">{t.analysis.file}</p>
                <input ref={inputRef} type="file" accept=".wav,.flac,.ogg,.oga,.mp3,audio/*" className="sr-only" id="audio-file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                <label htmlFor="audio-file" className="flex cursor-pointer items-center gap-3 rounded-lg border border-dashed border-border px-4 py-5 text-sm hover:border-accent/60">
                  <Upload size={18} className="text-accent-strong" aria-hidden="true" />
                  <span className="truncate">{file ? file.name : t.analysis.choose}</span>
                </label>
                {system.data && <p className="mt-1.5 text-xs text-muted">{t.analysis.fileHelp(system.data.max_upload_mb, system.data.max_analysis_seconds)}</p>}
              </div>
              <Checkbox label={t.analysis.rights} checked={rights} onChange={setRights} />
              <p className="text-xs text-subtle">{t.analysis.privacy}</p>
              {upload.error && <InlineAlert tone="danger">{errorMessage(upload.error)}</InlineAlert>}
              <Button type="submit" disabled={!file || !rights || !chosen?.available} loading={upload.isPending}>
                {upload.isPending ? t.analysis.uploading : t.analysis.start}
              </Button>
            </form>
          </Card>
          {recent.data && recent.data.length > 0 && (
            <Card className="p-4">
              <h2 className="mb-2 text-sm font-semibold">{t.analysis.recent}</h2>
              <ul className="flex flex-col gap-1 text-sm">
                {recent.data.map((j) => (
                  <li key={j.id}>
                    <button onClick={() => setJobId(j.id)} className="flex w-full justify-between gap-2 rounded px-2 py-1 text-left hover:bg-surface-2">
                      <span className="truncate">{j.display_filename}</span>
                      <span className="shrink-0 text-xs text-muted">{t.analysis.stages[j.status === "done" ? "done" : j.status === "failed" ? "failed" : j.stage]} · {formatDate(j.created_at)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
        <Card className="p-4 sm:p-6">
          {!jobId && <p className="text-sm text-muted">{t.analysis.resultsHint}</p>}
          {job.error && <ErrorState error={job.error} compact />}
          {job.data && (job.data.status === "queued" || job.data.status === "processing") && <JobProgress job={job.data} />}
          {job.data?.status === "failed" && <InlineAlert tone="danger"><strong>{t.analysis.failed}:</strong> {job.data.error}</InlineAlert>}
          {job.data?.status === "done" && job.data.result && <ResultReview key={job.data.id} job={job.data} />}
        </Card>
      </div>
    </div>
  );
}
