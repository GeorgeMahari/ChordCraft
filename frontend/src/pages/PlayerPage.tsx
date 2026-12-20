import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileAudio, Flag, Flag as MarkIcon, Plus, Save, Trash2, Undo2 } from "lucide-react";
import { ApiError, api, errorMessage } from "../lib/api";
import type { ArrangementDetail, SongDetail, VideoInfo } from "../lib/types";
import { useT } from "../i18n";
import { useAuth } from "../stores/auth";
import { formatTime, parseTime } from "../lib/format";
import { useArrangement, useInvalidateArrangement } from "../lib/hooks";
import { activeEventIndex, useYouTubePlayer } from "../lib/youtube";
import { arrangementKey, loadAudio, removeAudio, saveAudio } from "../lib/audioStore";
import { useLocalAudio, withOffset } from "../lib/playback";
import { NO_CHORD } from "../lib/timeline";
import { Badge, Card } from "../components/ui/Card";
import { Button, IconButton } from "../components/ui/Button";
import { Dialog } from "../components/ui/Dialog";
import { Input } from "../components/ui/Field";
import { ErrorState, InlineAlert, LoadingState } from "../components/ui/States";
import { toast } from "../components/ui/Toast";
import { TransposeControl } from "../components/music/TransposeControl";
import { ChordPanel } from "../components/music/ChordPanel";
import { ArrangementPicker } from "../components/player/ArrangementPicker";
import { ChordTimeline, type TimelineEvent } from "../components/player/ChordTimeline";
import { Metronome } from "../components/player/Metronome";
import { OffsetControl, useVideoOffset } from "../components/player/OffsetControl";
import { SyncedSheet, isSynced } from "../components/player/SyncedSheet";
import { Transport } from "../components/player/Transport";
import { YouTubeFrame } from "../components/player/YouTubeFrame";
import { Segmented } from "../components/ui/Segmented";

let keySeq = 0;
const key = () => `ev-${keySeq++}`;

function toTimeline(a: ArrangementDetail): TimelineEvent[] {
  return a.chord_events.map((e, i) => ({
    key: `srv-${e.id}`,
    id: e.id,
    chord: a.event_chords[i] ?? e.chord_name,
    label: a.event_display[i] ?? e.chord_name,
    start: e.start_time_seconds,
    source: e.source_type,
    confidence: e.confidence_score,
    section: e.section_title,
  }));
}

/** Unsaved edits always start from the stored chords, never from a transposed view of them. */
function toDraft(a: ArrangementDetail): TimelineEvent[] {
  return toTimeline(a).map((e, i) => ({ ...e, chord: a.chord_events[i]!.chord_name, label: a.chord_events[i]!.chord_name }));
}

const chordLabel = (event: TimelineEvent | null) => (!event || event.chord === NO_CHORD ? "—" : event.label);

function VideoPicker({ song, onPick }: { song: SongDetail | undefined; onPick: (id: string) => void }) {
  const t = useT();
  const user = useAuth((s) => s.user);
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [parsed, setParsed] = useState<string | null>(null);
  const attach = useMutation({
    mutationFn: () => api(`/api/songs/${song!.id}/media`, { body: { url } }),
    onSuccess: () => toast.success(t.song.videoAdded),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      const result = await api<{ video_id: string | null; valid: boolean }>("/api/youtube/parse", { query: { url } });
      if (!result.valid || !result.video_id) return setError(t.player.invalidUrl);
      setParsed(result.video_id);
      onPick(result.video_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  };
  return (
    <form onSubmit={onSubmit} className="flex flex-wrap items-end gap-2">
      <Input wrapperClassName="min-w-[14rem] flex-1" label={t.player.pasteUrl} placeholder="https://www.youtube.com/watch?v=…" value={url} error={error} onChange={(e) => setUrl(e.target.value)} />
      <Button type="submit" variant="secondary" disabled={!url.trim()}>{t.player.load}</Button>
      {user && song && parsed && !song.media.some((m) => m.external_id === parsed) && (
        <Button variant="ghost" onClick={() => attach.mutate()} loading={attach.isPending}>{t.player.attach}</Button>
      )}
    </form>
  );
}

function CorrectionDialog({ event, onClose }: { event: TimelineEvent | null; onClose: () => void }) {
  const t = useT();
  const [chord, setChord] = useState("");
  const [comment, setComment] = useState("");
  const send = useMutation({
    mutationFn: () => api("/api/corrections", { body: { chord_event_id: event!.id, proposed_chord: chord.trim(), comment: comment || null } }),
    onSuccess: () => {
      toast.success(t.player.correctionSent);
      setChord("");
      setComment("");
      onClose();
    },
  });
  const fieldError = send.error instanceof ApiError ? Object.values(send.error.fieldErrors())[0] ?? send.error.message : null;
  return (
    <Dialog
      open={!!event}
      onClose={onClose}
      title={`${t.player.reportWrong}: ${event?.label ?? ""}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t.common.cancel}</Button>
          <Button onClick={() => send.mutate()} disabled={!chord.trim()} loading={send.isPending}>{t.report.submit}</Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Input label={t.player.proposedChord} className="font-mono" value={chord} onChange={(e) => setChord(e.target.value)} error={fieldError} />
        <Input label={t.player.comment} value={comment} onChange={(e) => setComment(e.target.value)} />
      </div>
    </Dialog>
  );
}

export default function PlayerPage() {
  const t = useT();
  const { arrangementId } = useParams();
  const id = arrangementId ? Number(arrangementId) : null;
  const [params, setParams] = useSearchParams();
  const user = useAuth((s) => s.user);
  const [semitones, setSemitones] = useState(0);
  const arrangement = useArrangement(id, semitones);
  const songId = arrangement.data?.song_id;
  const song = useQuery({ queryKey: ["song", songId], queryFn: () => api<SongDetail>(`/api/songs/${songId}`), enabled: !!songId });
  const videoId = params.get("v") ?? song.data?.media[0]?.external_id ?? null;
  const video = useQuery({ queryKey: ["video", videoId], queryFn: () => api<VideoInfo>(`/api/youtube/videos/${videoId}`), enabled: !!videoId, staleTime: Infinity });
  // The player's container exists only once the arrangement is on screen.
  const yt = useYouTubePlayer(arrangement.data ? videoId : null);
  const [offset, setOffset] = useVideoOffset(videoId, `arrangement-${id}`);

  const [file, setFile] = useState<File | null>(null);
  const [preferred, setPreferred] = useState<"file" | "youtube" | null>(null);
  const fileKey = user && id !== null ? arrangementKey(user.id, id) : null;
  useEffect(() => {
    setFile(null);
    setPreferred(null);
    if (!fileKey) return;
    let stale = false;
    void loadAudio(fileKey).then((stored) => {
      if (!stale && stored) setFile(stored);
    });
    return () => {
      stale = true;
    };
  }, [fileKey]);
  const local = useLocalAudio(file);
  const source = preferred ?? (videoId || !file ? "youtube" : "file");
  const playback = source === "file" ? local : withOffset(yt, offset);
  const canPlay = (source === "file" ? file !== null : videoId !== null) && playback.status !== "loading" && playback.status !== "error";
  const invalidate = useInvalidateArrangement();

  const [draft, setDraft] = useState<TimelineEvent[] | null>(null);
  const [markIndex, setMarkIndex] = useState<number | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [correcting, setCorrecting] = useState<TimelineEvent | null>(null);

  useEffect(() => {
    setDraft(null);
    setMarkIndex(null);
  }, [id]);

  const isOwner = !!user && user.id === arrangement.data?.contributor.id;
  const serverEvents = useMemo(() => (arrangement.data ? toTimeline(arrangement.data) : []), [arrangement.data]);
  const events = draft ?? serverEvents;
  const starts = events.map((e) => e.start);
  const timedCount = starts.filter((s) => s !== null).length;
  const active = activeEventIndex(starts, canPlay ? playback.time : -1);
  const current = events[active] ?? null;
  const upcoming = events.slice(active + 1, active + 4);
  const diagramChord = selected ?? (current && current.chord !== NO_CHORD ? current : events.find((e) => e.chord !== NO_CHORD))?.chord ?? null;
  const editable = isOwner && semitones === 0;

  const editDraft = (update: (list: TimelineEvent[]) => TimelineEvent[]) => setDraft((prev) => update(prev ?? toDraft(arrangement.data!)));

  const mark = () => {
    if (!editable || !canPlay || events.length === 0) return;
    const index = markIndex ?? 0;
    if (index >= events.length) return;
    const now = Math.max(0, Math.round(playback.currentTime() * 100) / 100);
    editDraft((list) => list.map((e, i) => (i === index ? { ...e, start: now } : e)));
    setMarkIndex(index + 1);
  };

  const save = useMutation({
    mutationFn: () => {
      const list = draft ?? [];
      const sorted = [...list];
      const chord_events = sorted.map((e, i) => {
        const next = sorted.slice(i + 1).find((n) => n.start !== null);
        const duration = e.start !== null && next?.start != null && next.start > e.start ? Math.round((next.start - e.start) * 1000) / 1000 : null;
        return { chord_name: e.chord, start_time_seconds: e.start, duration_seconds: duration, section_title: e.section };
      });
      return api<ArrangementDetail>(`/api/arrangements/${id}/chord-events`, {
        method: "PUT",
        body: { expected_version: arrangement.data!.version, chord_events, change_summary: "Sincronizare cronologie în player" },
      });
    },
    onSuccess: () => {
      toast.success(t.player.timelineSaved);
      setDraft(null);
      setMarkIndex(null);
      invalidate(id!);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  // Keyboard shortcuts (ignored while typing in inputs).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (e.key === "m" || e.key === "M") mark();
      else if (!canPlay) return;
      else if (e.key === "k") playback.status === "playing" ? playback.pause() : playback.play();
      else if (e.key === "ArrowLeft" && e.altKey) playback.seek(playback.currentTime() - 5);
      else if (e.key === "ArrowRight" && e.altKey) playback.seek(playback.currentTime() + 5);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (id === null) {
    return (
      <div className="flex flex-col gap-6">
        <h1 className="text-2xl font-semibold tracking-tight">{t.player.title}</h1>
        <ArrangementPicker />
      </div>
    );
  }
  if (arrangement.isLoading) return <LoadingState />;
  if (arrangement.error) return <ErrorState error={arrangement.error} onRetry={() => arrangement.refetch()} />;
  const a = arrangement.data!;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm text-muted">{t.player.title}</p>
          <h1 className="text-2xl font-semibold tracking-tight">
            <Link to={`/songs/${a.song_id}?a=${a.id}`} className="hover:text-accent-strong">{a.song_title}</Link>
          </h1>
          <p className="text-muted">{a.song_artist} · {a.title}</p>
        </div>
        <TransposeControl semitones={semitones} onChange={setSemitones} originalKey={a.original_key} currentKey={a.view.key} />
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <Card className="overflow-hidden">
            {videoId && (
              <div hidden={source !== "youtube"}>
                <YouTubeFrame player={yt} />
              </div>
            )}
            {!videoId && source === "youtube" && <div className="p-4 text-sm text-muted">{t.player.noVideo}</div>}
            <div className="flex flex-col gap-3 border-t border-border p-4">
              <div className="flex flex-wrap items-center gap-3">
                {(videoId || preferred === "file") && (
                  <Segmented
                    label={t.player.playbackSource}
                    value={source}
                    onChange={(next) => {
                      if (canPlay) playback.pause();
                      setPreferred(next);
                    }}
                    options={[
                      { value: "youtube", label: "YouTube" },
                      { value: "file", label: t.player.sourceFile },
                    ]}
                  />
                )}
                {(source === "file" || !videoId) && (
                  <>
                    <label className="inline-flex min-h-10 min-w-0 cursor-pointer items-center gap-2 rounded-lg border border-border bg-surface-2 px-4 text-sm font-medium transition-colors duration-150 focus-within:outline focus-within:outline-2 focus-within:outline-[var(--focus)] hover:bg-surface-3">
                      <FileAudio size={16} className="shrink-0" aria-hidden="true" />
                      <span className="truncate">{file ? file.name : t.player.chooseFile}</span>
                      <input
                        type="file"
                        accept="audio/*,video/mp4,video/webm"
                        className="sr-only"
                        onChange={(e) => {
                          const picked = e.target.files?.[0];
                          if (!picked) return;
                          setFile(picked);
                          setPreferred("file");
                          if (fileKey) void saveAudio(fileKey, picked, picked.name);
                        }}
                      />
                    </label>
                    {file && fileKey && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          void removeAudio(fileKey);
                          setFile(null);
                        }}
                      >
                        {t.player.removeFile}
                      </Button>
                    )}
                    <p className="w-full text-xs text-muted">{local.status === "error" && file ? t.player.fileError : t.player.fileHint}</p>
                  </>
                )}
              </div>
              {source === "youtube" && videoId && timedCount > 0 && <OffsetControl value={offset} onChange={setOffset} />}
              {source === "youtube" && video.data && !video.data.metadata_available && <p className="text-xs text-subtle">{t.player.metadataUnavailable}</p>}
              {source === "youtube" && video.data?.title && <p className="text-sm">{video.data.title} <span className="text-muted">· {video.data.channel}</span></p>}
              {song.data && song.data.media.length > 1 && (
                <div className="flex flex-wrap gap-2">
                  {song.data.media.map((m) => (
                    <Button key={m.id} size="sm" variant={m.external_id === videoId ? "primary" : "secondary"} onClick={() => setParams({ v: m.external_id })}>
                      {m.title ?? m.external_id}
                    </Button>
                  ))}
                </div>
              )}
              <VideoPicker song={song.data} onPick={(v) => setParams({ v })} />
            </div>
          </Card>

          <Card className="p-4">
            <div className="flex flex-wrap items-center gap-4">
              <Transport playback={playback} disabled={!canPlay} />
              {timedCount === events.length && events.length > 0 && (
                <Badge tone="accent"><CheckCircle2 size={12} aria-hidden="true" /> {t.player.synced}</Badge>
              )}
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-[auto_1fr]">
              <div className="flex min-w-[9rem] flex-col items-center justify-center rounded-xl border border-accent/40 bg-accent-soft px-6 py-4" aria-live="polite">
                <span className="text-xs uppercase tracking-wider text-muted">{t.player.current}</span>
                <span className="font-mono text-5xl font-bold text-chord">{chordLabel(current)}</span>
                {current?.section && <span className="mt-1 text-xs text-muted">{current.section}</span>}
              </div>
              <div className="flex flex-col justify-center gap-2">
                <span className="text-xs uppercase tracking-wider text-muted">{t.player.next}</span>
                <div className="flex gap-2">
                  {upcoming.map((e, i) => (
                    <span key={e.key} className={`rounded-lg border border-border px-4 py-2 font-mono font-semibold text-chord ${i === 0 ? "text-2xl" : "text-lg opacity-70"}`}>
                      {chordLabel(e)}
                    </span>
                  ))}
                </div>
              </div>
            </div>

            <div className="mt-5">
              {events.length === 0 ? (
                <p className="text-sm text-muted">{t.song.noProgression}</p>
              ) : (
                <>
                  {timedCount === 0 && (
                    <div className="mb-3">
                      <InlineAlert tone="warning">
                        <strong className="flex items-center gap-1.5"><AlertTriangle size={14} aria-hidden="true" /> {t.player.notSynced}</strong>
                        <span className="mt-1 block text-xs">{t.player.notSyncedHint}</span>
                      </InlineAlert>
                    </div>
                  )}
                  {timedCount > 0 && timedCount < events.length && <p className="mb-2 text-xs text-warning">{t.player.partiallySynced}</p>}
                  <ChordTimeline
                    events={events}
                    activeIndex={active}
                    markIndex={markIndex}
                    onSeek={(e) => {
                      setSelected(e.chord === NO_CHORD ? null : e.chord);
                      if (e.start !== null && canPlay) playback.seek(e.start);
                    }}
                  />
                </>
              )}
            </div>
          </Card>

          {isSynced(a.view.lines) && (
            <Card className="p-4">
              <h2 className="mb-3 text-sm font-semibold">{t.player.sheet}</h2>
              <SyncedSheet
                lines={a.view.lines}
                chords={events}
                time={canPlay ? playback.time : -1}
                onSeek={(seconds) => {
                  if (canPlay) playback.seek(seconds);
                }}
                onChordSelect={setSelected}
              />
            </Card>
          )}

          <Card className="p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">{t.player.editTimeline}</h2>
              {isOwner && !editable ? (
                <p className="text-xs text-muted">{t.player.editAtOriginalKey}</p>
              ) : isOwner ? (
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={mark} disabled={!canPlay || events.length === 0} title={t.player.markHint}>
                    <MarkIcon size={14} aria-hidden="true" /> {t.player.mark} (M){markIndex !== null && markIndex < events.length ? ` → ${events[markIndex]?.label}` : ""}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => editDraft((list) => [...list, { key: key(), chord: "C", label: "C", start: canPlay ? Math.max(0, Math.round(playback.currentTime() * 100) / 100) : null, source: "manual", confidence: null, section: null }])}
                  >
                    <Plus size={14} aria-hidden="true" /> {t.player.addChord}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => editDraft((list) => list.map((e) => ({ ...e, start: null })))}>
                    {t.player.clearTimes}
                  </Button>
                  {draft && (
                    <>
                      <Button size="sm" variant="ghost" onClick={() => { setDraft(null); setMarkIndex(null); }}>
                        <Undo2 size={14} aria-hidden="true" /> {t.common.cancel}
                      </Button>
                      <Button size="sm" onClick={() => save.mutate()} loading={save.isPending}>
                        <Save size={14} aria-hidden="true" /> {t.player.saveTimeline}
                      </Button>
                    </>
                  )}
                </div>
              ) : (
                <p className="text-xs text-muted">{t.player.onlyOwner}</p>
              )}
            </div>
            {draft && <p className="mb-2 text-xs text-warning">{t.player.unsaved}</p>}
            <div className="max-h-96 overflow-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-subtle">
                  <tr>
                    <th className="py-1 pr-2">#</th>
                    <th className="py-1 pr-2">{t.player.chord}</th>
                    <th className="py-1 pr-2">{t.player.start}</th>
                    <th className="py-1 pr-2">{t.player.source}</th>
                    <th className="py-1 pr-2">{t.player.confidence}</th>
                    <th className="py-1" />
                  </tr>
                </thead>
                <tbody>
                  {events.map((e, index) => (
                    <tr key={e.key} className={`border-t border-border ${index === active ? "bg-accent-soft" : ""}`}>
                      <td className="py-1.5 pr-2 tabular-nums text-subtle">{index + 1}</td>
                      <td className="py-1.5 pr-2">
                        {editable ? (
                          <input
                            aria-label={`${t.player.chord} ${index + 1}`}
                            value={draft ? e.chord : e.label}
                            onChange={(ev) => editDraft((list) => list.map((x, i) => (i === index ? { ...x, chord: ev.target.value, label: ev.target.value, source: x.source === "manual" ? "manual" : "corrected", confidence: null } : x)))}
                            className="h-7 w-24 rounded border border-border bg-surface px-1.5 font-mono"
                          />
                        ) : (
                          <span className="font-mono font-semibold text-chord">{e.label}</span>
                        )}
                      </td>
                      <td className="py-1.5 pr-2">
                        {editable ? (
                          <input
                            key={`${e.key}-${e.start}`}
                            aria-label={`${t.player.start} ${index + 1}`}
                            defaultValue={e.start !== null ? formatTime(e.start, true) : ""}
                            placeholder="—"
                            onBlur={(ev) => {
                              const value = parseTime(ev.target.value);
                              if (value !== e.start) editDraft((list) => list.map((x, i) => (i === index ? { ...x, start: value } : x)));
                            }}
                            className="h-7 w-20 rounded border border-border bg-surface px-1.5 font-mono tabular-nums"
                          />
                        ) : (
                          <span className="font-mono tabular-nums">{formatTime(e.start, true)}</span>
                        )}
                      </td>
                      <td className="py-1.5 pr-2 text-xs text-muted">{t.player.eventSource[e.source]}</td>
                      <td className="py-1.5 pr-2 text-xs tabular-nums text-muted" title={e.confidence !== null ? a.analysis_method ?? "" : undefined}>
                        {e.confidence !== null ? e.confidence.toFixed(2) : "—"}
                      </td>
                      <td className="py-1.5 text-right">
                        {editable ? (
                          <IconButton size="sm" label={t.common.delete} onClick={() => editDraft((list) => list.filter((_, i) => i !== index))}>
                            <Trash2 size={14} />
                          </IconButton>
                        ) : (
                          !isOwner && e.id && (
                            <IconButton size="sm" label={t.player.reportWrong} onClick={() => (user ? setCorrecting(e) : toast.info(t.common.loginRequired))}>
                              <Flag size={14} />
                            </IconButton>
                          )
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>

        <aside className="flex flex-col gap-4">
          <Card className="p-4">
            <h2 className="mb-3 text-sm font-semibold">{t.player.diagram}</h2>
            <ChordPanel key={diagramChord ?? ""} name={diagramChord} compact />
          </Card>
          <Card className="p-4">
            <h2 className="mb-2 text-sm font-semibold">{t.player.structure}</h2>
            {a.view.sections.length ? (
              <ol className="flex flex-col gap-1 text-sm">
                {a.view.sections.map((s, i) => (
                  <li key={`${s.title}-${i}`} className={current?.section === s.title ? "font-semibold text-accent-strong" : "text-muted"}>
                    {i + 1}. {s.title}
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-xs text-muted">{t.editor.noSections}</p>
            )}
          </Card>
          <Card className="p-4">
            <p className="mb-3 text-sm">
              {t.player.tempo}: <span className="font-semibold">{a.tempo_bpm ? `${a.tempo_bpm} BPM` : t.common.unknown}</span>
            </p>
            <Metronome initialBpm={a.tempo_bpm} />
          </Card>
        </aside>
      </div>
      <CorrectionDialog event={correcting} onClose={() => setCorrecting(null)} />
    </div>
  );
}
