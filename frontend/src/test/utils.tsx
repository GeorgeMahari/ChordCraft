import type { ReactElement } from "react";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { vi } from "vitest";
import { useAuth } from "../stores/auth";
import type { User } from "../lib/types";

type Handler = (url: URL, init: RequestInit) => unknown | Promise<unknown>;
export interface MockRoute {
  method?: string;
  path: string | RegExp;
  status?: number;
  body?: unknown;
  handler?: Handler;
}

/** Replace global fetch with a route table. Unmatched requests fail the test loudly. */
export function mockFetch(routes: MockRoute[]) {
  const calls: { method: string; url: URL; init: RequestInit }[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
    const method = (init.method ?? "GET").toUpperCase();
    calls.push({ method, url, init });
    const route = routes.find(
      (r) => (r.method ?? "GET") === method && (typeof r.path === "string" ? r.path === url.pathname : r.path.test(url.pathname)),
    );
    if (!route) return new Response(JSON.stringify({ error: { code: "not_mocked", message: `${method} ${url.pathname}` } }), { status: 599 });
    const body = route.handler ? await route.handler(url, init) : route.body;
    return new Response(body === undefined ? "" : JSON.stringify(body), { status: route.status ?? 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return { fn, calls };
}

export function renderWithProviders(ui: ReactElement, { route = "/" }: { route?: string } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

export const testUser: User = {
  id: 1,
  username: "ana",
  email: "ana@example.com",
  role: "user",
  display_name: null,
  bio: null,
  created_at: "2026-01-01T00:00:00Z",
};

export function setAuth(user: User | null) {
  useAuth.setState({ user, status: "ready" });
}
