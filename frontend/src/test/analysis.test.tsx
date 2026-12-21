import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SyncedSheet } from "../components/player/SyncedSheet";
import { withOffset, type Playback } from "../lib/playback";
import { insertChord, insertLine, normalizeChords, splitVideoTitle, toEditable, updateLine } from "../lib/timeline";
import type { AnalysisJob, SheetLine } from "../lib/types";
import AnalysisPage from "../pages/AnalysisPage";
import { mockFetch, renderWithProviders, setAuth, testUser, type MockRoute } from "./utils";

const chordLine = (text: string, time: number): SheetLine => ({
  kind: "chord",
  text,
  time,
  section: null,
  segments: (text.match(/\s+|\S+/g) ?? []).map((part) => ({ text: part, chord: part.trim() !== "", value: part.trim() || null }) as SheetLine["segments"][number]),
});
const textLine = (text: string, time: number): SheetLine => ({ kind: "text", text, time, section: null, segments: [{ text, chord: false } as SheetLine["segments"][number]] });

describe("timeline edits", () => {
  const chords = toEditable([
    { chord: "C", start: 0, end: 4, confidence: 0.9 },
    { chord: "G", start: 4, end: 10, confidence: 0.8 },
  ]);

  it("keeps the chord timeline continuous", () => {
    expect(insertChord(chords, "Am", 2, 10).map((c) => [c.chord, c.start, c.end])).toEqual([["C", 0, 2], ["Am", 2, 4], ["G", 4, 10]]);
    expect(normalizeChords(chords.slice(0, 1), 10)[0]!.end).toBe(10);
    const moved = normalizeChords(chords.map((c) => (c.chord === "C" ? { ...c, start: 6 } : c)), 10);
    expect(moved.map((c) => [c.chord, c.start, c.end])).toEqual([["G", 4, 6], ["C", 6, 10]]);
  });

  it("moves word timings together with their line", () => {
    const [line] = toEditable([{ text: "salut lume", start: 10, end: 12, words: [{ text: "salut", start: 10, end: 11 }, { text: "lume", start: 11, end: 12 }] }]);
    const moved = updateLine(line!, { start: 8 });
    expect([moved.start, moved.end, moved.words[1]!.start]).toEqual([8, 10, 9]);
    expect(updateLine(line!, { text: "altceva" }).start).toBe(10);
    expect(insertLine([line!], 9).map((l) => [l.start, l.end])).toEqual([[9, 10], [10, 12]]);
  });

  it("suggests artist and title from a video name", () => {
    expect(splitVideoTitle("Ana - Marea (Official Video)")).toEqual({ artist: "Ana", title: "Marea" });
    expect(splitVideoTitle("o-piesa")).toBeNull();
  });

  it("shifts the video clock by the offset", () => {
    const seek = vi.fn();
    const base = { status: "playing", time: 12, duration: 100, error: null, play: vi.fn(), pause: vi.fn(), seek, currentTime: () => 12 } as Playback;
    const shifted = withOffset(base, 2);
    expect([shifted.time, shifted.duration, shifted.currentTime()]).toEqual([10, 98, 10]);
    shifted.seek(5);
    expect(seek).toHaveBeenCalledWith(7);
  });
});

describe("SyncedSheet", () => {
  const lines = [chordLine("Am  F", 10), textLine("unu doi", 10), chordLine("G", 20), textLine("trei", 20)];
  const chords = [
    { chord: "Am", start: 10 },
    { chord: "N", start: 12 },
    { chord: "F", start: 14 },
    { chord: "G", start: 20 },
  ];
  const sounding = () => screen.queryAllByRole("button", { current: true }).map((b) => b.textContent);

  it("highlights the sounding chord, and none during a gap", () => {
    const { rerender } = renderWithProviders(<SyncedSheet lines={lines} chords={chords} time={10.5} onSeek={vi.fn()} />);
    expect(sounding()).toEqual(["Am"]);
    rerender(<SyncedSheet lines={lines} chords={chords} time={12.5} onSeek={vi.fn()} />);
    expect(sounding()).toEqual([]);
    rerender(<SyncedSheet lines={lines} chords={chords} time={25} onSeek={vi.fn()} />);
    expect(sounding()).toEqual(["G"]);
  });

  it("seeks to a chord's own time and to a line", async () => {
    const seek = vi.fn();
    renderWithProviders(<SyncedSheet lines={lines} chords={chords} time={0} onSeek={seek} />);
    await userEvent.click(screen.getByRole("button", { name: "F" }));
    await userEvent.click(screen.getByRole("button", { name: "trei" }));
    expect(seek.mock.calls).toEqual([[14], [20]]);
  });

  it("does not claim a chord when sheet and timeline differ", () => {
    renderWithProviders(<SyncedSheet lines={lines} chords={chords.slice(0, 3)} time={10.5} onSeek={vi.fn()} />);
    expect(sounding()).toEqual([]);
    expect(screen.getByText(/număr diferit de acorduri/)).toBeInTheDocument();
  });

  it("shows corrected names without moving later chords", () => {
    const edited = chords.map((c) => ({ ...c, label: c.chord === "Am" ? "Am7" : c.chord }));
    renderWithProviders(<SyncedSheet lines={lines} chords={edited} time={0} onSeek={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Am7" }).parentElement!.textContent).toBe("Am7 F");
  });
});

describe("AnalysisPage", () => {
  const job: AnalysisJob = {
    id: "job-1", status: "processing", stage: "separating", progress: 0.4, display_filename: "Ana - Marea.mp3", method: "lv_chordia",
    error: null, created_at: "2026-12-20T10:00:00Z", finished_at: null, result: null,
  } as AnalysisJob;
  const done = {
    ...job, status: "done", stage: "done", progress: 1,
    result: {
      duration_seconds: 30, key: "C", tempo_bpm: 119.6, warnings: ["Verifică versurile."], metadata: {},
      method: { name: "lv_chordia", version: "1", kind: "model", description: "", confidence_meaning: "Cât de sigur e modelul." },
      events: [{ chord: "Am", start: 0, end: 10, confidence: 0.9, bar: 1, beat: 1 }, { chord: "N", start: 10, end: 30, confidence: null, uncertain: true, guess: "F" }],
      rhythm: { tempo_bpm: 119.6, beats_per_bar: 4, beats: [], tempo_changes: [], tracker: "t" },
      lyrics: { language: "ro", language_probability: 1, transcriber: "w", lines: [{ text: "salut lume", start: 1, end: 3, words: [] }] },
    },
  } as unknown as AnalysisJob;
  const base: MockRoute[] = [
    { path: "/api/health", body: {} },
    { path: "/api/audio/methods", body: [{ name: "lv_chordia", version: "1", kind: "model", description: "d", confidence_meaning: null, available: true, unavailable_reason: null, default: true, pipeline: true }] },
    { path: "/api/audio/capabilities", body: { separation: { available: true, reason: null }, lyrics: { available: true, reason: null }, lyrics_models: ["small"], languages: ["ro", "en"], extensions: ["mp3", "wav"], worker_known: true, worker_online: true } },
    { path: "/api/system/info", body: { max_upload_mb: 80, max_analysis_seconds: 600 } },
    { path: "/api/audio/jobs", body: [] },
  ];
  const sheet = (_: URL, init: RequestInit) => {
    const body = JSON.parse(init.body as string) as { events: { chord: string }[]; lines: { text: string }[] };
    return {
      text: `[00:00.00] ${body.events[0]!.chord}\n[00:01.00] ${body.lines[0]!.text}`,
      view: { semitones: 0, key: "C", lines: [chordLine(body.events[0]!.chord, 0), textLine(body.lines[0]!.text, 1)], sections: [], chords: [], chords_display: [], unsupported_chords: [] },
    };
  };
  const page = (route: string) =>
    renderWithProviders(
      <Routes>
        <Route path="/analysis" element={<AnalysisPage />} />
        <Route path="/player/:id" element={<p>player deschis</p>} />
      </Routes>,
      { route },
    );

  beforeEach(() => {
    localStorage.clear();
    setAuth(testUser);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("uploads with the chosen options only after rights are confirmed", async () => {
    const { calls } = mockFetch([...base, { method: "POST", path: "/api/audio/analyze", body: job }, { path: "/api/audio/jobs/job-1", body: job }]);
    page("/analysis");
    await screen.findByText("Transcrie și versurile");
    const start = screen.getByRole("button", { name: "Pornește analiza" });
    fireEvent.change(screen.getByLabelText("Fișier audio"), { target: { files: [new File(["x"], "Ana - Marea.mp3", { type: "audio/mpeg" })] } });
    expect(start).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/Confirm că am dreptul/));
    await userEvent.selectOptions(screen.getByLabelText("Limba versurilor"), "ro");
    await userEvent.click(start);
    expect(await screen.findByText("Separarea vocii de instrumente")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
    const form = calls.find((c) => c.method === "POST")!.init.body as FormData;
    expect([form.get("language"), form.get("lyrics"), form.get("chord_source"), form.get("rights_confirmed")]).toEqual(["ro", "true", "mix", "true"]);
  });

  it("lets an upload wait in the queue while the analysis computer is off", async () => {
    const offline = base.map((route) =>
      route.path === "/api/audio/capabilities" ? { ...route, body: { ...(route.body as object), worker_online: false } } : route,
    );
    const queued = { ...job, status: "queued", stage: "queued", progress: 0, queue_position: 2, worker_online: false };
    mockFetch([...offline, { path: "/api/audio/jobs/job-1", body: queued }]);
    page("/analysis?job=job-1");
    expect(await screen.findByText(/Poziția 2 în coadă/)).toBeInTheDocument();
    expect(screen.getByText(/Analiza pornește singură când revine/)).toBeInTheDocument();
    expect(screen.getByText(/Poți încărca înregistrarea: așteaptă în coadă/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pornește analiza" })).toBeInTheDocument();
  });

  it("explains that analysis is not configured before any worker connects", async () => {
    const none = base.map((route) =>
      route.path === "/api/audio/capabilities"
        ? { ...route, body: { separation: { available: false, reason: "Niciun worker conectat." }, lyrics: { available: false, reason: "Niciun worker conectat." }, lyrics_models: [], languages: ["ro"], extensions: [], worker_known: false, worker_online: false } }
        : route.path === "/api/audio/methods" ? { ...route, body: [] } : route,
    );
    mockFetch(none);
    page("/analysis");
    expect(await screen.findAllByText("Niciun worker conectat.")).not.toHaveLength(0);
    expect(screen.getByRole("button", { name: "Pornește analiza" })).toBeDisabled();
  });

  it("stops a running analysis", async () => {
    let cancelled = false;
    const stopped = { ...job, status: "failed", stage: "cancelled", error: "x" };
    mockFetch([
      ...base,
      { path: "/api/audio/jobs/job-1", handler: () => (cancelled ? stopped : job) },
      { method: "POST", path: "/api/audio/jobs/job-1/cancel", handler: () => ((cancelled = true), stopped) },
    ]);
    page("/analysis?job=job-1");
    await userEvent.click(await screen.findByRole("button", { name: "Oprește analiza" }));
    expect(await screen.findByText("Analiza a fost oprită.")).toBeInTheDocument();
  });

  it("corrects chords and lyrics and saves exactly the corrected version", async () => {
    const { calls } = mockFetch([
      ...base,
      { path: "/api/audio/jobs/job-1", body: done },
      { method: "POST", path: "/api/audio/sheet", handler: sheet },
      { method: "POST", path: "/api/arrangements", body: { id: 7, song_id: 3 } },
    ]);
    page("/analysis?job=job-1");
    expect(await screen.findByText("120 BPM")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "salut lume" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Corectează acordurile" }));
    await userEvent.click(screen.getByRole("button", { name: "nesigur, poate F" }));
    expect(screen.getByLabelText("Acord 2")).toHaveValue("F");
    const input = screen.getByLabelText("Acord 1");
    await userEvent.clear(input);
    await userEvent.type(input, "A7{Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Corectează versurile" }));
    const line = screen.getByLabelText("Versul 1");
    await userEvent.clear(line);
    await userEvent.type(line, "salut, mare{Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Acorduri și versuri" }));
    const preview = screen.getByTestId("synced-sheet");
    await waitFor(() => expect(within(preview).getByText("salut, mare")).toBeInTheDocument());
    expect(within(preview).getByRole("button", { name: "A7" })).toBeInTheDocument();

    expect(screen.getByLabelText("Titlul melodiei")).toHaveValue("Marea");
    await userEvent.click(screen.getByRole("button", { name: "Salvează ciorna" }));
    expect(await screen.findByText("player deschis")).toBeInTheDocument();
    const saved = JSON.parse(calls.find((c) => c.url.pathname === "/api/arrangements")!.init.body as string);
    expect(saved.tablature_content).toBe("[00:00.00] A7\n[00:01.00] salut, mare");
    expect(saved.chord_events.map((e: { chord_name: string }) => e.chord_name)).toEqual(["A7", "F"]);
    expect([saved.status, saved.analysis_job_id]).toEqual(["draft", "job-1"]);
  });
});
