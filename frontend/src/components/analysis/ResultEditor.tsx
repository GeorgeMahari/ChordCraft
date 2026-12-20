import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { FileAudio, Info, Plus, RotateCcw } from "lucide-react";
import { useT } from "../../i18n";
import { ApiError, api, errorMessage } from "../../lib/api";
import { arrangementKey, saveAudio } from "../../lib/audioStore";
import { formatTime } from "../../lib/format";
import { useLocalAudio, withOffset, type Playback } from "../../lib/playback";
import { insertChord, insertLine, normalizeChords, splitVideoTitle, toEditable, updateLine, type EditableChord, type EditableLine } from "../../lib/timeline";
import type { AnalysisJob, ArrangementDetail, EstimatedChord, LyricLine, SheetView } from "../../lib/types";
import { activeEventIndex } from "../../lib/youtube";
import { useAuth } from "../../stores/auth";
import { useSettings } from "../../stores/settings";
import { TransposeControl } from "../music/TransposeControl";
import { OffsetControl, saveOffset, useVideoOffset } from "../player/OffsetControl";
import { SyncedSheet } from "../player/SyncedSheet";
import { Transport } from "../player/Transport";
import { Button } from "../ui/Button";
import { Badge, Card } from "../ui/Card";
import { Input } from "../ui/Field";
import { Segmented } from "../ui/Segmented";
import { InlineAlert } from "../ui/States";
import { toast } from "../ui/Toast";
import { ChordTable, LyricsTable } from "./EditTables";

interface Props {
  job: AnalysisJob;
  /** The analysed recording, if this browser still has it. */
  file: File | null;
  onFile: (file: File) => void;
  video: { id: string; title: string | null } | null;
  youtube: Playback;
}

interface Edits {
  chords: EstimatedChord[];
  lines: LyricLine[];
}

const editsKey = (jobId: string) => `cc-analysis:${jobId}`;

function loadEdits(jobId: string): Edits | null {
  try {
    const value = JSON.parse(localStorage.getItem(editsKey(jobId)) ?? "null") as Edits | null;
    return value && Array.isArray(value.chords) && Array.isArray(value.lines) ? value : null;
  } catch {
    return null;
  }
}

function storeEdits(jobId: string, edits: Edits | null) {
  try {
    if (edits) localStorage.setItem(editsKey(jobId), JSON.stringify(edits));
    else localStorage.removeItem(editsKey(jobId));
  } catch {
    /* storage full or blocked: edits last until the page is closed */
  }
}

const position = (playback: Playback) => Math.max(0, Math.round(playback.currentTime() * 100) / 100);

export function ResultEditor({ job, file, onFile, video, youtube }: Props) {
  const t = useT();
  const navigate = useNavigate();
  const user = useAuth((s) => s.user);
  const { naming, spelling } = useSettings();
  const result = job.result!;
  const duration = result.duration_seconds;

  // ------------------------------------------------------------------ editable state
  const [initial] = useState(() => loadEdits(job.id));
  const [chords, setChords] = useState<EditableChord[]>(() => toEditable(initial?.chords ?? result.events));
  const [lines, setLines] = useState<EditableLine[]>(() => toEditable(initial?.lines ?? result.lyrics?.lines ?? []));
  const [dirty, setDirty] = useState(initial !== null);
  const saved = useRef(false);
  useEffect(() => {
    if (!dirty) return;
    const timer = window.setTimeout(() => !saved.current && storeEdits(job.id, { chords, lines }), 400);
    return () => window.clearTimeout(timer);
  }, [job.id, chords, lines, dirty]);

  const editChords = useCallback(
    (update: (list: EditableChord[]) => EditableChord[]) => {
      setDirty(true);
      setChords((list) => normalizeChords(update(list), duration));
    },
    [duration],
  );
  const editLines = useCallback((update: (list: EditableLine[]) => EditableLine[]) => {
    setDirty(true);
    setLines((list) => [...update(list)].sort((a, b) => a.start - b.start));
  }, []);
  const revert = () => {
    storeEdits(job.id, null);
    setChords(toEditable(result.events));
    setLines(toEditable(result.lyrics?.lines ?? []));
    setDirty(false);
  };

  // ------------------------------------------------------------------ playback
  const [preferred, setPreferred] = useState<"file" | "youtube" | null>(null);
  const local = useLocalAudio(file);
  const [offset, setOffset] = useVideoOffset(video?.id ?? null, `job-${job.id}`);
  const source = !video ? "file" : (preferred ?? (file ? "file" : "youtube"));
  const playback = source === "youtube" ? withOffset(youtube, offset) : local;
  const canPlay = (source === "youtube" || file !== null) && playback.status !== "loading" && playback.status !== "error";
  const live = useRef({ playback, canPlay });
  live.current = { playback, canPlay };
  const seek = useCallback((seconds: number) => live.current.canPlay && live.current.playback.seek(seconds), []);
  const here = useCallback(() => (live.current.canPlay ? position(live.current.playback) : 0), []);
  const chooseSource = (next: "file" | "youtube") => {
    if (canPlay) playback.pause();
    setPreferred(next);
  };

  const chordActions = useMemo(
    () => ({
      onSeek: seek,
      onRemove: (key: string) => editChords((list) => list.filter((c) => c.key !== key)),
      onStartNow: (key: string) => {
        const start = here();
        editChords((list) => list.map((c) => (c.key === key ? { ...c, start } : c)));
      },
      onChange: (key: string, patch: { chord?: string; start?: number }) =>
        editChords((list) => list.map((c) => (c.key === key ? { ...c, ...patch, ...(patch.chord ? { confidence: null, uncertain: false } : {}) } : c))),
    }),
    [editChords, seek, here],
  );
  const lineActions = useMemo(
    () => ({
      onSeek: seek,
      onRemove: (key: string) => editLines((list) => list.filter((l) => l.key !== key)),
      onStartNow: (key: string) => {
        const start = here();
        editLines((list) => list.map((l) => (l.key === key ? updateLine(l, { start }) : l)));
      },
      onChange: (key: string, patch: { text?: string; start?: number }) => editLines((list) => list.map((l) => (l.key === key ? updateLine(l, patch) : l))),
    }),
    [editLines, seek, here],
  );

  const time = canPlay ? playback.time : -1;
  const activeChord = useMemo(() => activeEventIndex(chords.map((c) => c.start), time), [chords, time]);
  const activeLine = useMemo(() => activeEventIndex(lines.map((l) => l.start), time), [lines, time]);

  // ------------------------------------------------------------------ sheet
  const [semitones, setSemitones] = useState(0);
  const [tab, setTab] = useState<"sheet" | "chords" | "lyrics">("sheet");
  const body = useMemo(
    () => ({
      events: chords.map(({ chord, start, end, bar }) => ({ chord, start, end, bar: bar ?? null })),
      lines: lines
        .filter((l) => l.text.trim())
        .map(({ text, start, end, words }) => ({ text, start, end, words: words.map((w) => ({ text: w.text, start: w.start, end: w.end })) })),
      key: result.key,
    }),
    [chords, lines, result.key],
  );
  const sheet = useQuery({
    queryKey: ["analysis-sheet", job.id, body, semitones, naming, spelling],
    queryFn: () => api<{ text: string; view: SheetView }>("/api/audio/sheet", { body: { ...body, semitones, naming, spelling } }),
    placeholderData: keepPreviousData,
    gcTime: 30_000,
    retry: false,
  });
  const invalidKeys = useMemo(() => {
    const fields = sheet.error instanceof ApiError ? Object.keys(sheet.error.fieldErrors()) : [];
    const keys = new Set<string>();
    for (const field of fields) {
      const index = /^events\.(\d+)\.chord$/.exec(field)?.[1];
      const chord = index === undefined ? undefined : chords[Number(index)];
      if (chord) keys.add(chord.key);
    }
    return keys;
  }, [sheet.error, chords]);

  // ------------------------------------------------------------------ saving
  const suggestion = useMemo(
    () => splitVideoTitle(video?.title ?? "") ?? splitVideoTitle(job.display_filename.replace(/\.[^.]+$/, "").replace(/_/g, " ")),
    [video?.title, job.display_filename],
  );
  const [titleInput, setTitle] = useState<string | null>(null);
  const [artistInput, setArtist] = useState<string | null>(null);
  const title = titleInput ?? suggestion?.title ?? "";
  const artist = artistInput ?? suggestion?.artist ?? "";
  const [tempo, setTempo] = useState(result.tempo_bpm);
  const save = useMutation({
    mutationFn: async () => {
      // Built here rather than taken from the preview: the saved text must match the latest edits.
      const { text } = await api<{ text: string }>("/api/audio/sheet", { body });
      const arrangement = await api<ArrangementDetail>("/api/arrangements", {
        body: {
          new_song: { title: title.trim(), artist: artist.trim() },
          title: `Estimare automată (${result.method.name})`,
          arrangement_type: "chords",
          original_key: result.key,
          tempo_bpm: tempo && tempo >= 20 && tempo <= 320 ? Math.round(tempo * 10) / 10 : null,
          difficulty: "intermediate",
          tablature_content: text,
          status: "draft",
          analysis_job_id: job.id,
          chord_events: chords.map((c) => ({ chord_name: c.chord, start_time_seconds: c.start, duration_seconds: Math.round((c.end - c.start) * 1000) / 1000 })),
        },
      });
      if (file && user) await saveAudio(arrangementKey(user.id, arrangement.id), file, file.name);
      if (video) {
        saveOffset(video.id, `arrangement-${arrangement.id}`, offset);
        await api(`/api/songs/${arrangement.song_id}/media`, { body: { url: `https://www.youtube.com/watch?v=${video.id}` } }).catch((err) => toast.error(errorMessage(err)));
      }
      return arrangement;
    },
    onSuccess: (arrangement) => {
      saved.current = true;
      storeEdits(job.id, null);
      toast.success(t.analysis.saved);
      navigate(`/player/${arrangement.id}`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const rhythm = result.rhythm;
  const facts = [
    { label: t.analysis.estimatedKey, value: result.key ?? "—" },
    { label: t.analysis.estimatedTempo, value: tempo ? `${Math.round(tempo)} BPM` : "—" },
    { label: t.analysis.metre, value: rhythm?.beats_per_bar ? t.analysis.beatsPerBar(rhythm.beats_per_bar) : "—" },
    { label: t.analysis.duration, value: formatTime(duration) },
  ];

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="min-w-0 truncate text-lg font-semibold">{job.display_filename}</h2>
        <Badge tone={result.method.kind === "baseline" ? "warning" : "accent"}>{result.method.kind === "baseline" ? t.analysis.baselineBadge : t.analysis.modelBadge}</Badge>
        {dirty && (
          <Button size="sm" variant="ghost" icon={<RotateCcw size={14} aria-hidden="true" />} onClick={revert}>
            {t.analysis.revert}
          </Button>
        )}
      </div>

      <dl className="flex flex-wrap gap-x-8 gap-y-3 text-sm">
        {facts.map((fact) => (
          <div key={fact.label}>
            <dt className="text-xs text-muted">{fact.label}</dt>
            <dd className="text-lg font-semibold tabular-nums">{fact.value}</dd>
          </div>
        ))}
      </dl>
      {tempo && (
        <div className="-mt-2 flex flex-wrap items-center gap-2 text-sm text-muted">
          {t.analysis.tempoOctave}
          <Button size="sm" variant="secondary" disabled={tempo / 2 < 20} onClick={() => setTempo(tempo / 2)}>
            {t.analysis.tempoHalf}
          </Button>
          <Button size="sm" variant="secondary" disabled={tempo * 2 > 320} onClick={() => setTempo(tempo * 2)}>
            {t.analysis.tempoDouble}
          </Button>
        </div>
      )}
      {rhythm && rhythm.tempo_changes.length > 1 && (
        <p className="text-sm text-muted">
          {t.analysis.tempoChanges}: {rhythm.tempo_changes.map((c) => `${formatTime(c.start)} ${Math.round(c.bpm)} BPM`).join(", ")}
        </p>
      )}

      <div className="flex flex-col gap-3 rounded-xl border border-border bg-surface-2/40 p-3 sm:p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {video && (
            <Segmented
              label={t.player.playbackSource}
              value={source}
              onChange={chooseSource}
              options={[
                { value: "file", label: t.player.sourceFile },
                { value: "youtube", label: "YouTube" },
              ]}
            />
          )}
          <TransposeControl semitones={semitones} onChange={setSemitones} originalKey={result.key} currentKey={sheet.data?.view.key} />
        </div>
        {source === "file" && !file ? (
          <label className="flex min-h-11 cursor-pointer flex-wrap items-center gap-2 rounded text-sm text-muted focus-within:outline focus-within:outline-2 focus-within:outline-[var(--focus)]">
            <FileAudio size={18} className="text-accent-strong" aria-hidden="true" />
            {t.analysis.fileMissing} <span className="font-medium text-accent-strong underline">{t.analysis.choose}</span>
            <input type="file" accept="audio/*,video/mp4,video/webm" className="sr-only" onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} />
          </label>
        ) : (
          <Transport playback={playback} disabled={!canPlay} />
        )}
        {local.status === "error" && source === "file" && file && (
          <p className="text-sm text-danger" role="alert">
            {t.player.fileError}
          </p>
        )}
        {source === "youtube" && <OffsetControl value={offset} onChange={setOffset} />}
      </div>

      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Segmented
            label={t.analysis.view}
            value={tab}
            onChange={setTab}
            options={[
              { value: "sheet", label: t.analysis.tabSheet },
              { value: "chords", label: t.analysis.tabChords },
              { value: "lyrics", label: t.analysis.tabLyrics },
            ]}
          />
          {tab === "chords" && (
            <Button
              variant="secondary"
              icon={<Plus size={15} aria-hidden="true" />}
              onClick={() => {
                const start = here();
                editChords((list) => insertChord(list, "C", start, duration));
              }}
            >
              {t.analysis.addChordHere}
            </Button>
          )}
          {tab === "lyrics" && (
            <Button
              variant="secondary"
              icon={<Plus size={15} aria-hidden="true" />}
              onClick={() => {
                const start = here();
                editLines((list) => insertLine(list, start));
              }}
            >
              {t.analysis.addLineHere}
            </Button>
          )}
        </div>
        {sheet.error && <InlineAlert tone="danger">{invalidKeys.size > 0 ? t.analysis.invalidChords : errorMessage(sheet.error)}</InlineAlert>}
        {tab === "sheet" && sheet.data && <SyncedSheet lines={sheet.data.view.lines} chords={chords} time={time} onSeek={seek} />}
        {tab === "chords" && (
          <>
            <p className="text-xs text-muted">{t.analysis.chordsHint}</p>
            <ChordTable chords={chords} activeIndex={activeChord} invalidKeys={invalidKeys} {...chordActions} />
          </>
        )}
        {tab === "lyrics" && (
          <>
            <p className="text-xs text-muted">{t.analysis.lyricsHint}</p>
            <LyricsTable lines={lines} activeIndex={activeLine} {...lineActions} />
          </>
        )}
      </div>

      {result.comparison && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border px-4 py-3 text-sm">
          <p>{t.analysis.comparison(Math.round(result.comparison.agreement * 100), result.comparison.source === "instrumental")}</p>
          <Button size="sm" variant="secondary" onClick={() => editChords(() => toEditable(result.comparison!.events))}>
            {t.analysis.useComparison}
          </Button>
        </div>
      )}

      <details className="rounded-lg bg-surface-2 px-4 py-3 text-sm text-muted">
        <summary className="min-h-6 cursor-pointer font-medium text-text">
          <Info size={15} className="mr-1 inline" aria-hidden="true" /> {t.analysis.limits}
        </summary>
        <p className="mt-2">{result.method.confidence_meaning ?? t.analysis.noConfidence}</p>
        {result.warnings.length > 0 && (
          <ul className="mt-2 list-disc pl-5">
            {result.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        )}
      </details>

      <Card className="flex flex-col gap-3 p-4">
        <h3 className="text-sm font-semibold">{t.analysis.saveTitle}</h3>
        <p className="text-sm text-muted">{t.analysis.saveHint}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input label={t.editor.songTitle} value={title} onChange={(e) => setTitle(e.target.value)} />
          <Input label={t.editor.artist} value={artist} onChange={(e) => setArtist(e.target.value)} />
        </div>
        <Button
          className="self-start"
          onClick={() => save.mutate()}
          disabled={!title.trim() || !artist.trim() || chords.length === 0 || invalidKeys.size > 0}
          loading={save.isPending}
        >
          {t.analysis.saveAction}
        </Button>
      </Card>
    </div>
  );
}
