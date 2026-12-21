import { act, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OFFLINE_CHECK_MS, ServerStatus } from "../components/layout/ServerStatus";
import { api, ApiError } from "../lib/api";
import { useServer } from "../stores/server";
import { mockFetch, renderWithProviders } from "./utils";

const OFFLINE = { error: { code: "server_offline", message: "Serverul ChordCraft este oprit momentan.", details: null } };

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useServer.setState({ offline: false });
});

describe("server offline banner", () => {
  it("appears when the proxy reports the PC is off, and goes away when it is back", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let up = false;
    const { calls } = mockFetch([
      { path: "/api/songs", status: 503, body: OFFLINE },
      { path: "/api/health", handler: () => (up ? { status: "ok" } : undefined), status: 200 },
    ]);
    renderWithProviders(<ServerStatus />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();

    const failure = await api("/api/songs").catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect((failure as ApiError).code).toBe("server_offline");
    expect(await screen.findByRole("status")).toHaveTextContent("Serverul ChordCraft este oprit momentan.");

    up = true;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(OFFLINE_CHECK_MS);
    });
    expect(calls.some((c) => c.url.pathname === "/api/health")).toBe(true);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("is not shown for ordinary API errors", async () => {
    mockFetch([{ path: "/api/audio/analyze", method: "POST", status: 503, body: { error: { code: "analyzer_unavailable", message: "x", details: null } } }]);
    renderWithProviders(<ServerStatus />);
    await api("/api/audio/analyze", { method: "POST" }).catch(() => undefined);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});
