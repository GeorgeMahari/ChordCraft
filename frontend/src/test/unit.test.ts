import { describe, expect, it, vi, afterEach } from "vitest";
import { ApiError, api } from "../lib/api";
import { formatTime, parseTime, semitoneLabel } from "../lib/format";
import { activeEventIndex } from "../lib/youtube";
import { moveSection } from "../components/editor/SectionsPanel";
import { mockFetch } from "./utils";

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("sends the CSRF header on state-changing requests only", async () => {
    const { calls } = mockFetch([
      { method: "POST", path: "/api/x", body: { ok: true } },
      { path: "/api/y", body: { ok: true } },
    ]);
    await api("/api/x", { body: { a: 1 } });
    await api("/api/y");
    expect((calls[0]!.init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("test-token");
    expect((calls[1]!.init.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
    expect(calls[0]!.init.credentials).toBe("same-origin");
  });

  it("turns error responses into ApiError with field errors", async () => {
    mockFetch([
      {
        method: "POST",
        path: "/api/x",
        status: 422,
        body: { error: { code: "validation_error", message: "Date invalide", details: [{ field: "title", message: "obligatoriu" }] } },
      },
    ]);
    const error = await api("/api/x", { body: {} }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(422);
    expect((error as ApiError).fieldErrors()).toEqual({ title: "obligatoriu" });
  });

  it("reports network failures clearly", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const error = (await api("/api/x").catch((e: unknown) => e)) as ApiError;
    expect(error.code).toBe("network_error");
  });

  it("omits empty query parameters", async () => {
    const { calls } = mockFetch([{ path: "/api/songs", body: {} }]);
    await api("/api/songs", { query: { q: "", chord: "Am", page: 2, key: undefined } });
    expect(calls[0]!.url.search).toBe("?chord=Am&page=2");
  });
});

describe("time formatting", () => {
  it("parses and formats timestamps", () => {
    expect(parseTime("1:23.5")).toBe(83.5);
    expect(parseTime("12,5")).toBe(12.5);
    expect(parseTime("abc")).toBeNull();
    expect(parseTime("")).toBeNull();
    expect(formatTime(83.5, true)).toBe("1:23.5");
    expect(formatTime(null)).toBe("—");
    expect(semitoneLabel(2)).toBe("+2");
    expect(semitoneLabel(-3)).toBe("-3");
  });
});

describe("chord synchronization", () => {
  const starts = [0, 2, null, 4.5, 8];
  it("finds the active chord for a playback position", () => {
    expect(activeEventIndex(starts, -1)).toBe(-1);
    expect(activeEventIndex(starts, 0)).toBe(0);
    expect(activeEventIndex(starts, 3.9)).toBe(1);
    expect(activeEventIndex(starts, 4.5)).toBe(3);
    expect(activeEventIndex(starts, 100)).toBe(4);
  });
  it("does not advance while time is constant (paused) and follows seeks", () => {
    expect(activeEventIndex(starts, 5)).toBe(activeEventIndex(starts, 5));
    expect(activeEventIndex(starts, 1)).toBe(0); // seek backwards
  });
  it("returns -1 when nothing is synchronized", () => {
    expect(activeEventIndex([null, null], 10)).toBe(-1);
  });
});

describe("section reordering", () => {
  it("swaps section blocks while preserving their content exactly", () => {
    const text = "Titlu\n[A]\n  a1  \n\n[B]\nb1\n";
    const sections = [
      { title: "A", start_line: 1, line_count: 3 },
      { title: "B", start_line: 4, line_count: 2 },
    ];
    expect(moveSection(text, sections, 1, -1)).toBe("Titlu\n[B]\nb1\n\n[A]\n  a1  \n\n");
    expect(moveSection(text, sections, 0, -1)).toBe(text);
  });
});
