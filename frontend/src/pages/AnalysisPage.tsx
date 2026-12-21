import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload, X } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import { jobKey, loadAudio, saveAudio } from "../lib/audioStore";
import type { AnalysisCapabilities, AnalysisJob, AnalysisJobSummary, AnalysisMethodInfo, ChordSource, SystemInfo, VideoInfo } from "../lib/types";
import { useT } from "../i18n";
import { useSettings } from "../stores/settings";
import { useYouTubePlayer } from "../lib/youtube";
import { formatBytes, formatDate } from "../lib/format";
import { Badge, Card, SectionHeader } from "../components/ui/Card";
import { Button, IconButton } from "../components/ui/Button";
import { Checkbox, Input, Select } from "../components/ui/Field";
import { ErrorState, InlineAlert } from "../components/ui/States";
import { JobProgress } from "../components/analysis/JobProgress";
import { ResultEditor } from "../components/analysis/ResultEditor";
import { YouTubeFrame } from "../components/player/YouTubeFrame";

const running = (job: { status: string } | undefined) => job?.status === "queued" || job?.status === "processing";

export default function AnalysisPage() {
  const t = useT();
  const client = useQueryClient();
  const { analysisMethod, set } = useSettings();
  const [params, setParams] = useSearchParams();
  const jobId = params.get("job");
  const videoId = params.get("v");
  const setParam = (name: "job" | "v", value: string | null) =>
    setParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        if (value === null) next.delete(name);
        else next.set(name, value);
        return next;
      },
      { replace: true },
    );

  const methods = useQuery({ queryKey: ["audio-methods"], queryFn: () => api<AnalysisMethodInfo[]>("/api/audio/methods") });
  const capabilities = useQuery({ queryKey: ["audio-capabilities"], queryFn: () => api<AnalysisCapabilities>("/api/audio/capabilities") });
  const system = useQuery({ queryKey: ["system"], queryFn: () => api<SystemInfo>("/api/system/info") });
  const recent = useQuery({ queryKey: ["audio-jobs"], queryFn: () => api<AnalysisJobSummary[]>("/api/audio/jobs") });

  // ------------------------------------------------------------------ YouTube
  const [url, setUrl] = useState("");
  const [urlError, setUrlError] = useState<string | null>(null);
  const youtube = useYouTubePlayer(videoId);
  const video = useQuery({ queryKey: ["video", videoId], queryFn: () => api<VideoInfo>(`/api/youtube/videos/${videoId}`), enabled: !!videoId, staleTime: Infinity });
  const loadVideo = useMutation({
    mutationFn: () => api<{ video_id: string | null; valid: boolean }>("/api/youtube/parse", { query: { url: url.trim() } }),
    onSuccess: (parsed) => {
      if (!parsed.valid || !parsed.video_id) return setUrlError(t.player.invalidUrl);
      setUrlError(null);
      setUrl("");
      setParam("v", parsed.video_id);
    },
    onError: (err) => setUrlError(errorMessage(err)),
  });

  // ------------------------------------------------------------------ upload
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [rights, setRights] = useState(false);
  const [lyrics, setLyrics] = useState(true);
  const [lyricsModel, setLyricsModel] = useState("small");
  const [language, setLanguage] = useState("");
  const [separate, setSeparate] = useState(true);
  const [chordSource, setChordSource] = useState<ChordSource>("mix");
  const [compare, setCompare] = useState(false);
  const [force, setForce] = useState(false);

  const usable = methods.data?.filter((m) => m.available);
  const chosen = usable?.find((m) => m.name === analysisMethod) ?? usable?.find((m) => m.default) ?? methods.data?.find((m) => m.default);
  const canSeparate = capabilities.data?.separation.available ?? false;
  const canTranscribe = capabilities.data?.lyrics.available ?? false;
  const tooLarge = !!file && !!system.data && file.size > system.data.max_upload_mb * 1024 * 1024;

  // The recording belonging to the open analysis; kept only in this browser, for playback.
  const [recording, setRecording] = useState<{ jobId: string; file: File } | null>(null);
  const openJob = useRef(jobId);
  openJob.current = jobId;
  const recordingJob = recording?.jobId;
  useEffect(() => {
    if (!jobId || recordingJob === jobId) return;
    void loadAudio(jobKey(jobId)).then((stored) => {
      if (stored && openJob.current === jobId) setRecording((current) => (current?.jobId === jobId ? current : { jobId, file: stored }));
    });
  }, [jobId, recordingJob]);
  const keepRecording = (id: string, audio: File) => {
    setRecording({ jobId: id, file: audio });
    void saveAudio(jobKey(id), audio, audio.name);
  };

  const upload = useMutation({
    mutationFn: async (audio: File) => {
      const form = new FormData();
      form.append("file", audio);
      form.append("rights_confirmed", String(rights));
      form.append("method", chosen!.name);
      if (chosen!.pipeline) {
        form.append("lyrics", String(lyrics && canTranscribe));
        form.append("lyrics_model", lyricsModel);
        if (language) form.append("language", language);
        form.append("separate", String(separate && canSeparate));
        form.append("chord_source", canSeparate ? chordSource : "mix");
        form.append("compare", String(compare && canSeparate));
      }
      form.append("force", String(force));
      return api<AnalysisJob>("/api/audio/analyze", { form });
    },
    onSuccess: (started, audio) => {
      keepRecording(started.id, audio);
      client.setQueryData(["audio-job", started.id], started);
      setParam("job", started.id);
      void client.invalidateQueries({ queryKey: ["audio-jobs"] });
    },
  });
  const job = useQuery({
    queryKey: ["audio-job", jobId],
    queryFn: () => api<AnalysisJob>(`/api/audio/jobs/${jobId}`),
    enabled: !!jobId,
    // While no worker is connected nothing changes quickly, so ask less often.
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!running(data)) return false;
      return data?.status === "queued" && !data.worker_online ? 5000 : 1000;
    },
    refetchOnWindowFocus: (query) => running(query.state.data),
  });
  const status = job.data?.status;
  useEffect(() => {
    if (status === "done" || status === "failed") void client.invalidateQueries({ queryKey: ["audio-jobs"] });
  }, [client, status]);

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (file && rights && chosen?.available && !tooLarge) upload.mutate(file);
  };

  return (
    <div className="flex flex-col gap-6">
      <SectionHeader as="h1" title={t.analysis.title} hint={t.analysis.subtitle} />
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[22rem_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <Card className="overflow-hidden">
            {videoId && <YouTubeFrame player={youtube} />}
            <div className="flex flex-col gap-3 p-4">
              {videoId && (
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1 text-sm">
                    <p className="font-medium">{video.data?.title ?? `YouTube · ${videoId}`}</p>
                    {video.data?.channel && <p className="text-muted">{video.data.channel}</p>}
                    {video.data && !video.data.metadata_available && <p className="text-xs text-muted">{t.player.metadataUnavailable}</p>}
                  </div>
                  <IconButton label={t.analysis.removeVideo} onClick={() => setParam("v", null)}>
                    <X size={16} />
                  </IconButton>
                </div>
              )}
              <form
                className="flex items-end gap-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (url.trim()) loadVideo.mutate();
                }}
              >
                <Input
                  wrapperClassName="min-w-0 flex-1"
                  label={videoId ? t.analysis.changeVideo : t.analysis.videoLink}
                  placeholder="https://youtu.be/…"
                  value={url}
                  error={urlError}
                  onChange={(e) => setUrl(e.target.value)}
                />
                <Button type="submit" variant="secondary" disabled={!url.trim()} loading={loadVideo.isPending}>
                  {t.player.load}
                </Button>
              </form>
              <p className="text-xs text-muted">{t.analysis.youtubeNote}</p>
            </div>
          </Card>

          <Card className="p-4">
            <form onSubmit={onSubmit} className="flex flex-col gap-4">
              <div>
                <p className="mb-1.5 text-sm font-medium" id="audio-file-label">
                  {t.analysis.file}
                </p>
                <label
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragging(true);
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragging(false);
                    if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]);
                  }}
                  className={`flex cursor-pointer items-center gap-3 rounded-lg border border-dashed px-4 py-5 text-sm transition-colors duration-150 focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/30 hover:border-accent/60 ${
                    dragging ? "border-accent bg-accent-soft" : "border-border"
                  }`}
                >
                  <Upload size={18} className="shrink-0 text-accent-strong" aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate">{file ? file.name : t.analysis.chooseOrDrop}</span>
                  {file && <span className="shrink-0 text-xs text-muted">{formatBytes(file.size)}</span>}
                  <input
                    type="file"
                    aria-labelledby="audio-file-label"
                    accept={[...(capabilities.data?.extensions ?? []).map((e) => (e.startsWith(".") ? e : `.${e}`)), "audio/*"].join(",")}
                    className="sr-only"
                    onChange={(e) => {
                      if (e.target.files?.[0]) setFile(e.target.files[0]);
                    }}
                  />
                </label>
                {system.data && (
                  <p className={`mt-1.5 text-xs ${tooLarge ? "text-danger" : "text-muted"}`} role={tooLarge ? "alert" : undefined}>
                    {t.analysis.fileHelp(system.data.max_upload_mb, system.data.max_analysis_seconds)}
                  </p>
                )}
              </div>

              {chosen?.pipeline && capabilities.data && (
                <div className="flex flex-col gap-3">
                  {canTranscribe ? <Checkbox label={t.analysis.withLyrics} checked={lyrics} onChange={setLyrics} /> : <p className="text-xs text-muted">{capabilities.data.lyrics.reason}</p>}
                  {lyrics && canTranscribe && (
                    <Select label={t.analysis.language} value={language} onChange={(e) => setLanguage(e.target.value)}>
                      <option value="">{t.analysis.languageAuto}</option>
                      {capabilities.data.languages.map((code) => (
                        <option key={code} value={code}>
                          {t.analysis.languages[code] ?? code}
                        </option>
                      ))}
                    </Select>
                  )}
                </div>
              )}

              <details className="rounded-lg border border-border px-3 py-2">
                <summary className="min-h-7 cursor-pointer text-sm font-medium leading-7">{t.analysis.advanced}</summary>
                <div className="flex flex-col gap-4 pb-2 pt-3">
                  {methods.data && (
                    <Select label={t.analysis.method} value={chosen?.name ?? ""} onChange={(e) => set({ analysisMethod: e.target.value })}>
                      {methods.data.map((m) => (
                        <option key={m.name} value={m.name} disabled={!m.available}>
                          {t.analysis.methodNames[m.name] ?? m.name}
                          {m.available ? "" : ` (${t.analysis.unavailable})`}
                        </option>
                      ))}
                    </Select>
                  )}
                  {chosen && (
                    <div className="text-xs text-muted">
                      <Badge tone={chosen.kind === "baseline" ? "warning" : "accent"} className="mb-1">
                        {chosen.kind === "baseline" ? t.analysis.baselineBadge : t.analysis.modelBadge}
                      </Badge>
                      <p>{chosen.description}</p>
                    </div>
                  )}
                  {chosen?.pipeline && capabilities.data && (
                    <>
                      {lyrics && canTranscribe && (
                        <Select label={t.analysis.lyricsModel} value={lyricsModel} onChange={(e) => setLyricsModel(e.target.value)}>
                          {capabilities.data.lyrics_models.map((name) => (
                            <option key={name} value={name}>
                              {t.analysis.lyricsModels[name] ?? name}
                            </option>
                          ))}
                        </Select>
                      )}
                      {canSeparate ? (
                        <>
                          <Checkbox label={t.analysis.separate} checked={separate} onChange={setSeparate} />
                          <Select label={t.analysis.chordSource} value={chordSource} onChange={(e) => setChordSource(e.target.value as ChordSource)}>
                            <option value="mix">{t.analysis.sourceMix}</option>
                            <option value="instrumental">{t.analysis.sourceInstrumental}</option>
                          </Select>
                          <p className="-mt-2 text-xs text-muted">{t.analysis.chordSourceHint}</p>
                          <Checkbox label={t.analysis.compare} checked={compare} onChange={setCompare} />
                        </>
                      ) : (
                        <p className="text-xs text-muted">{capabilities.data.separation.reason}</p>
                      )}
                    </>
                  )}
                  <Checkbox label={t.analysis.force} checked={force} onChange={setForce} />
                </div>
              </details>

              {chosen && !chosen.available && <InlineAlert tone="danger">{chosen.unavailable_reason}</InlineAlert>}
              {capabilities.data && !capabilities.data.worker_known && <InlineAlert tone="warning">{capabilities.data.separation.reason}</InlineAlert>}
              {capabilities.data?.worker_known && !capabilities.data.worker_online && <InlineAlert tone="info">{t.analysis.workerOffline}</InlineAlert>}
              <Checkbox label={t.analysis.rights} checked={rights} onChange={setRights} />
              {upload.error && <InlineAlert tone="danger">{errorMessage(upload.error)}</InlineAlert>}
              <Button type="submit" disabled={!file || !rights || !chosen?.available || tooLarge} loading={upload.isPending}>
                {upload.isPending ? t.analysis.uploading : t.analysis.start}
              </Button>
              <p className="text-xs text-muted">{t.analysis.privacy}</p>
            </form>
          </Card>

          {recent.data && recent.data.length > 0 && (
            <Card className="p-4">
              <h2 className="mb-2 text-sm font-semibold">{t.analysis.recent}</h2>
              <ul className="flex flex-col text-sm">
                {recent.data.map((j) => (
                  <li key={j.id}>
                    <button
                      type="button"
                      onClick={() => setParam("job", j.id)}
                      aria-current={j.id === jobId ? "true" : undefined}
                      className={`flex min-h-11 w-full items-center justify-between gap-2 rounded px-2 text-left transition-colors duration-150 hover:bg-surface-2 ${j.id === jobId ? "bg-surface-2" : ""}`}
                    >
                      <span className="truncate">{j.display_filename}</span>
                      <span className="shrink-0 text-xs text-muted">
                        {t.analysis.stages[j.stage] ?? j.stage} · {formatDate(j.created_at)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>

        <Card className="min-w-0 p-4 sm:p-6">
          {!jobId && <p className="text-sm text-muted">{t.analysis.emptyHint}</p>}
          {job.error && <ErrorState error={job.error} compact />}
          {job.data && running(job.data) && <JobProgress job={job.data} />}
          {job.data?.status === "failed" &&
            (job.data.stage === "cancelled" ? (
              <InlineAlert>{t.analysis.cancelled}</InlineAlert>
            ) : (
              <InlineAlert tone="danger">
                <strong>{t.analysis.failed}:</strong> {job.data.error}
              </InlineAlert>
            ))}
          {job.data?.status === "done" && job.data.result && (
            <ResultEditor
              key={job.data.id}
              job={job.data}
              file={recording?.jobId === job.data.id ? recording.file : null}
              onFile={(audio) => keepRecording(job.data!.id, audio)}
              video={videoId ? { id: videoId, title: video.data?.title ?? null } : null}
              youtube={youtube}
            />
          )}
        </Card>
      </div>
    </div>
  );
}
