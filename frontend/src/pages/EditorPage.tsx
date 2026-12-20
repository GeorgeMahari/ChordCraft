import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Wand2 } from "lucide-react";
import { ApiError, api, errorMessage } from "../lib/api";
import type { ArrangementContent, ArrangementDetail, ArrangementType, Difficulty, Proposal, SheetView, SongDetail, SongSummary } from "../lib/types";
import { useT } from "../i18n";
import { useSettings } from "../stores/settings";
import { STANDARD_TUNING } from "../config/app";
import { Card, SectionHeader } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { Checkbox, Input, Select, Textarea } from "../components/ui/Field";
import { ErrorState, InlineAlert, LoadingState } from "../components/ui/States";
import { toast } from "../components/ui/Toast";
import { SheetRenderer } from "../components/music/SheetRenderer";
import { SectionsPanel } from "../components/editor/SectionsPanel";
import { TimelineEditor, newEventKey, type EditableEvent } from "../components/editor/TimelineEditor";

type Mode = "create" | "edit" | "propose";

interface FormState {
  songTitle: string;
  artist: string;
  title: string;
  arrangement_type: ArrangementType;
  original_key: string;
  tempo_bpm: string;
  tuning: string;
  capo_fret: number;
  difficulty: Difficulty;
  tablature_content: string;
  events: EditableEvent[];
  rights: boolean;
  change_summary: string;
}

function useDebounced<T>(value: T, delay = 350): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(id);
  }, [value, delay]);
  return debounced;
}

function readDraft(key: string): FormState | null {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as FormState) : null;
  } catch {
    return null;
  }
}

function writeDraft(key: string, value: FormState | null) {
  try {
    if (value) localStorage.setItem(key, JSON.stringify(value));
    else localStorage.removeItem(key);
  } catch {
    /* storage unavailable: drafts are a convenience only */
  }
}

function fromArrangement(a: ArrangementDetail, mode: Mode): FormState {
  return {
    songTitle: a.song_title,
    artist: a.song_artist,
    title: a.title,
    arrangement_type: a.arrangement_type,
    original_key: a.original_key ?? "",
    tempo_bpm: a.tempo_bpm ? String(a.tempo_bpm) : "",
    tuning: a.tuning,
    capo_fret: a.capo_fret,
    difficulty: a.difficulty,
    tablature_content: a.tablature_content,
    events: a.chord_events.map((e) => ({
      key: newEventKey(),
      chord_name: e.chord_name,
      start_time_seconds: e.start_time_seconds,
      duration_seconds: e.duration_seconds,
      section_title: e.section_title,
    })),
    rights: mode === "edit" ? a.lyrics_rights_confirmed : false,
    change_summary: "",
  };
}

export default function EditorPage({ mode }: { mode: Mode }) {
  const t = useT();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { arrangementId } = useParams();
  const [params] = useSearchParams();
  const songParam = Number(params.get("song")) || null;
  const { defaultTuning, defaultCapo } = useSettings();
  const id = arrangementId ? Number(arrangementId) : null;
  const draftKey = `chordcraft-draft:${mode}:${id ?? songParam ?? "new"}`;

  const existing = useQuery({
    queryKey: ["arrangement", id, "edit"],
    queryFn: () => api<ArrangementDetail>(`/api/arrangements/${id}`),
    enabled: id !== null,
  });
  const lockedSong = useQuery({
    queryKey: ["song", songParam],
    queryFn: () => api<SongDetail>(`/api/songs/${songParam}`),
    enabled: mode === "create" && songParam !== null,
  });

  const initial: FormState = useMemo(
    () => ({
      songTitle: "",
      artist: "",
      title: "",
      arrangement_type: "chords",
      original_key: "",
      tempo_bpm: "",
      tuning: defaultTuning || STANDARD_TUNING,
      capo_fret: defaultCapo,
      difficulty: "beginner",
      tablature_content: "",
      events: [],
      rights: false,
      change_summary: "",
    }),
    [defaultTuning, defaultCapo],
  );
  const [form, setForm] = useState<FormState>(initial);
  const [loaded, setLoaded] = useState(mode === "create" && !songParam);
  const [restored, setRestored] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState<"draft" | "published" | null>(null);
  const dirty = useRef(false);

  // Initialize from server data, then overlay any unsaved local draft.
  useEffect(() => {
    if (loaded) return;
    if (id !== null && !existing.data) return;
    if (songParam !== null && mode === "create" && !lockedSong.data) return;
    let base = initial;
    if (existing.data) base = fromArrangement(existing.data, mode);
    if (lockedSong.data) base = { ...base, songTitle: lockedSong.data.title, artist: lockedSong.data.artist };
    setForm(base);
    setLoaded(true);
  }, [loaded, id, existing.data, lockedSong.data, songParam, mode, initial]);

  useEffect(() => {
    if (!loaded || restored) return;
    const draft = readDraft(draftKey);
    if (draft) {
      setForm(draft);
      toast.info(t.editor.draftRestored);
    }
    setRestored(true);
  }, [loaded, restored, draftKey, t]);

  useEffect(() => {
    if (!restored || !dirty.current) return;
    const timer = window.setTimeout(() => writeDraft(draftKey, form), 500);
    return () => window.clearTimeout(timer);
  }, [form, restored, draftKey]);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty.current) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    dirty.current = true;
    setForm((f) => ({ ...f, [key]: value }));
  };

  // Live preview, parsed and classified by the backend (single source of music logic).
  const debouncedContent = useDebounced(form.tablature_content);
  const debouncedKey = useDebounced(form.original_key);
  const preview = useQuery({
    queryKey: ["render-sheet", debouncedContent, debouncedKey],
    queryFn: () => api<SheetView>("/api/chords/render-sheet", { body: { text: debouncedContent, key: debouncedKey || null } }),
    enabled: loaded,
    placeholderData: (prev) => prev,
  });

  // Detect whether the typed song already exists (to avoid duplicate songs).
  const debouncedSong = useDebounced(`${form.songTitle}\u0000${form.artist}`, 500);
  const songCheck = useQuery({
    queryKey: ["song-check", debouncedSong],
    queryFn: () => {
      const [title, artist] = debouncedSong.split("\u0000");
      return api<SongSummary | null>("/api/songs/check", { query: { title, artist } });
    },
    enabled: mode === "create" && !songParam && debouncedSong.split("\u0000").every((s) => s.trim().length > 0),
  });

  const chordsFromSheet = () => {
    const ordered = (preview.data?.lines ?? []).flatMap((line) => line.segments.filter((s) => s.chord).map((s) => s.value ?? s.text));
    set("events", ordered.map((chord) => ({ key: newEventKey(), chord_name: chord, section_title: null })));
  };

  const content = (): ArrangementContent => ({
    title: form.title.trim(),
    arrangement_type: form.arrangement_type,
    original_key: form.original_key.trim() || null,
    tempo_bpm: form.tempo_bpm ? Number(form.tempo_bpm) : null,
    tuning: form.tuning.trim().replace(/\s+/g, " "),
    capo_fret: form.capo_fret,
    difficulty: form.difficulty,
    tablature_content: form.tablature_content,
    chord_events: form.events
      .filter((e) => e.chord_name.trim())
      .map((e) => ({
        chord_name: e.chord_name.trim(),
        start_time_seconds: e.start_time_seconds ?? null,
        duration_seconds: e.duration_seconds ?? null,
        section_title: e.section_title ?? null,
      })),
  });

  const validate = (status: "draft" | "published"): boolean => {
    const next: Record<string, string> = {};
    if (!form.title.trim()) next.title = t.editor.titleRequired;
    if (mode === "create" && !songParam && (!form.songTitle.trim() || !form.artist.trim())) next.song = t.editor.songRequired;
    if (status === "published" && mode !== "propose" && !form.rights) next.rights = t.editor.rightsRequired;
    if (mode === "propose" && form.change_summary.trim().length < 3) next.change_summary = t.editor.changeSummaryPlaceholder;
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const mapServerErrors = (error: unknown) => {
    if (error instanceof ApiError) {
      if (error.code === "validation_error") {
        const fields = error.fieldErrors();
        const mapped: Record<string, string> = {};
        for (const [field, message] of Object.entries(fields)) {
          if (field.startsWith("chord_events")) mapped[`event_${field.split(".")[1]}`] = message.replace(/^Value error, /, "");
          else mapped[field.split(".").pop() ?? field] = message.replace(/^Value error, /, "");
        }
        setErrors(mapped);
        setFormError(error.message);
        return;
      }
      if (error.code === "version_conflict") {
        setFormError(t.editor.conflict);
        return;
      }
    }
    setFormError(errorMessage(error));
  };

  const finish = (arrangement: { id: number; song_id: number }, message: string) => {
    dirty.current = false;
    writeDraft(draftKey, null);
    toast.success(message);
    void client.invalidateQueries({ queryKey: ["arrangement", arrangement.id] });
    void client.invalidateQueries({ queryKey: ["song"] });
    void client.invalidateQueries({ queryKey: ["home"] });
    navigate(`/songs/${arrangement.song_id}?a=${arrangement.id}`);
  };

  const submit = async (status: "draft" | "published") => {
    setFormError(null);
    if (!validate(status)) return;
    setSaving(status);
    try {
      if (mode === "create") {
        const body = {
          ...content(),
          status,
          lyrics_rights_confirmed: form.rights,
          ...(songParam ? { song_id: songParam } : { new_song: { title: form.songTitle.trim(), artist: form.artist.trim() } }),
        };
        const created = await api<ArrangementDetail>("/api/arrangements", { body });
        finish(created, status === "published" ? t.editor.published : t.editor.saved);
      } else if (mode === "edit" && existing.data) {
        const updated = await api<ArrangementDetail>(`/api/arrangements/${id}`, {
          method: "PATCH",
          body: {
            ...content(),
            expected_version: existing.data.version,
            change_summary: form.change_summary.trim() || "Actualizare",
            status,
            lyrics_rights_confirmed: form.rights,
          },
        });
        finish(updated, status === "published" ? t.editor.published : t.editor.saved);
      } else if (mode === "propose" && existing.data) {
        await api<Proposal>(`/api/arrangements/${id}/proposals`, {
          body: { ...content(), base_version: existing.data.version, change_summary: form.change_summary.trim() },
        });
        finish(existing.data, t.editor.proposalSent);
      }
    } catch (error) {
      mapServerErrors(error);
    } finally {
      setSaving(null);
    }
  };

  if (existing.isLoading || lockedSong.isLoading) return <LoadingState />;
  if (existing.error) return <ErrorState error={existing.error} />;
  if (lockedSong.error) return <ErrorState error={lockedSong.error} />;

  const eventErrors: Record<number, string> = {};
  for (const [key, message] of Object.entries(errors)) if (key.startsWith("event_")) eventErrors[Number(key.slice(6))] = message;
  const title = mode === "create" ? t.editor.newTitle : mode === "edit" ? t.editor.editTitle : t.editor.proposeTitle;

  return (
    <div className="flex flex-col gap-6">
      <SectionHeader as="h1" title={title} hint={existing.data ? `${existing.data.song_title} · ${existing.data.song_artist} · v${existing.data.version}` : undefined} />
      {mode === "propose" && <InlineAlert>{t.editor.proposeIntro}</InlineAlert>}
      {formError && <InlineAlert tone="danger">{formError}</InlineAlert>}
      {restored && readDraft(draftKey) && (
        <div className="flex items-center gap-3 text-xs text-muted">
          {t.editor.unsavedWarning}
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              writeDraft(draftKey, null);
              dirty.current = false;
              setLoaded(false);
              setRestored(true);
            }}
          >
            {t.editor.discardDraft}
          </Button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <div className="flex flex-col gap-4">
          <Card className="grid gap-4 p-4 sm:grid-cols-2">
            {mode === "create" && (
              <>
                <Input label={t.editor.songTitle} value={form.songTitle} disabled={!!songParam} onChange={(e) => set("songTitle", e.target.value)} error={errors.song} />
                <Input label={t.editor.artist} value={form.artist} disabled={!!songParam} onChange={(e) => set("artist", e.target.value)} />
                {!songParam && songCheck.data !== undefined && (
                  <p className="text-xs text-muted sm:col-span-2">{songCheck.data ? t.editor.existingSong : t.editor.newSong}</p>
                )}
              </>
            )}
            <Input wrapperClassName="sm:col-span-2" label={t.editor.arrangementTitle} placeholder={t.editor.arrangementTitlePlaceholder} value={form.title} error={errors.title} onChange={(e) => set("title", e.target.value)} />
            <Select label={t.editor.type} value={form.arrangement_type} onChange={(e) => set("arrangement_type", e.target.value as ArrangementType)}>
              {Object.entries(t.enums.arrangementType).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </Select>
            <Select label={t.editor.difficulty} value={form.difficulty} onChange={(e) => set("difficulty", e.target.value as Difficulty)}>
              {Object.entries(t.enums.difficulty).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </Select>
            <Input label={t.editor.key} placeholder={t.editor.keyPlaceholder} className="font-mono" value={form.original_key} error={errors.original_key} onChange={(e) => set("original_key", e.target.value)} />
            <Input label={t.editor.tempo} type="number" min={20} max={320} value={form.tempo_bpm} error={errors.tempo_bpm} onChange={(e) => set("tempo_bpm", e.target.value)} />
            <Input label={t.editor.tuning} className="font-mono" value={form.tuning} error={errors.tuning} onChange={(e) => set("tuning", e.target.value)} />
            <Select label={t.editor.capo} value={form.capo_fret} onChange={(e) => set("capo_fret", Number(e.target.value))}>
              {Array.from({ length: 13 }, (_, n) => (
                <option key={n} value={n}>{n === 0 ? t.song.noCapo : t.song.capoFret(n)}</option>
              ))}
            </Select>
          </Card>

          <Card className="p-4">
            <Textarea
              label={t.editor.content}
              hint={t.editor.contentHelp}
              value={form.tablature_content}
              error={errors.tablature_content}
              onChange={(e) => set("tablature_content", e.target.value)}
              rows={20}
              spellCheck={false}
              wrap="off"
              className="sheet resize-y text-sm leading-6"
              onKeyDown={(e) => {
                // Insert a literal tab instead of moving focus only when Ctrl is not held.
                if (e.key === "Tab" && !e.shiftKey && !e.ctrlKey) {
                  e.preventDefault();
                  const el = e.currentTarget;
                  const { selectionStart, selectionEnd, value } = el;
                  set("tablature_content", `${value.slice(0, selectionStart)}    ${value.slice(selectionEnd)}`);
                  requestAnimationFrame(() => el.setSelectionRange(selectionStart + 4, selectionStart + 4));
                }
              }}
            />
            <p className="mt-2 text-xs text-subtle">{t.editor.lyricsNote}</p>
          </Card>
        </div>

        <div className="flex flex-col gap-4">
          <Card className="p-4">
            <h2 className="mb-3 text-sm font-semibold">{t.editor.preview}</h2>
            {form.tablature_content.trim() && preview.data ? (
              <div className="max-h-[32rem] overflow-auto">
                <SheetRenderer lines={preview.data.lines} />
              </div>
            ) : (
              <p className="text-sm text-muted">{t.editor.previewEmpty}</p>
            )}
            {preview.data && preview.data.unsupported_chords.length > 0 && (
              <p className="mt-3 text-xs text-warning">
                {t.song.unsupported}: <span className="font-mono">{preview.data.unsupported_chords.join(", ")}</span>
              </p>
            )}
          </Card>
          <Card className="p-4">
            <h2 className="mb-3 text-sm font-semibold">{t.editor.sections}</h2>
            <SectionsPanel text={form.tablature_content} sections={preview.data?.sections ?? []} onChange={(text) => set("tablature_content", text)} />
          </Card>
          <Card className="p-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">{t.editor.timeline}</h2>
              <Button size="sm" variant="ghost" onClick={chordsFromSheet} disabled={!preview.data?.chords.length}>
                <Wand2 size={14} aria-hidden="true" /> {t.editor.fromSheet}
              </Button>
            </div>
            <p className="mb-3 text-xs text-muted">{t.editor.timelineHelp}</p>
            <TimelineEditor events={form.events} onChange={(events) => set("events", events)} errors={eventErrors} />
          </Card>
        </div>
      </div>

      <Card className="sticky bottom-0 z-10 flex flex-col gap-4 p-4 shadow-xl">
        {mode !== "create" && (
          <Input
            label={t.editor.changeSummary}
            placeholder={t.editor.changeSummaryPlaceholder}
            value={form.change_summary}
            error={errors.change_summary}
            onChange={(e) => set("change_summary", e.target.value)}
          />
        )}
        {mode !== "propose" && <Checkbox label={t.editor.rights} checked={form.rights} onChange={(v) => set("rights", v)} error={errors.rights} />}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={() => navigate(-1)}>{t.common.cancel}</Button>
          {mode === "propose" ? (
            <Button onClick={() => submit("published")} loading={saving !== null}>{t.editor.submitProposal}</Button>
          ) : (
            <>
              <Button variant="secondary" onClick={() => submit("draft")} loading={saving === "draft"} disabled={saving !== null}>
                {t.editor.saveDraft}
              </Button>
              <Button onClick={() => submit("published")} loading={saving === "published"} disabled={saving !== null}>
                {mode === "edit" && existing.data?.status === "published" ? t.editor.update : t.editor.publish}
              </Button>
            </>
          )}
        </div>
      </Card>
    </div>
  );
}
