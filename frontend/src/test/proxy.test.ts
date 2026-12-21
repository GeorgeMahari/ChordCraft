// @vitest-environment node
import { describe, expect, it, vi } from "vitest";
import { proxy, type ProxyEnv } from "../../edge/proxy";

const SECRET = "origin-secret-for-tests";
const env: ProxyEnv = { ORIGIN_URL: "https://chordcraft.tail1234.ts.net", ORIGIN_SECRET: SECRET, PRODUCTION_HOST: "chordcraft.pages.dev" };

function upstream(response: Response) {
  return vi.fn(async (_input: Request | string | URL, _init?: RequestInit) => response);
}

describe("Pages proxy to the PC", () => {
  it("refuses preview deployments and missing configuration without contacting the PC", async () => {
    const fetcher = upstream(new Response("{}"));
    for (const [url, config] of [
      ["https://abc123.chordcraft.pages.dev/api/health", env],
      ["https://chordcraft.pages.dev/api/health", { ...env, ORIGIN_SECRET: undefined }],
      ["https://chordcraft.pages.dev/api/health", { ...env, ORIGIN_URL: "" }],
    ] as const) {
      const response = await proxy(new Request(url), config, fetcher);
      expect(response.status).toBe(404);
      expect(await response.text()).not.toContain(SECRET);
    }
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("adds the secret and the visitor IP, and drops headers a visitor could forge", async () => {
    const fetcher = upstream(new Response("{}"));
    const request = new Request("https://chordcraft.pages.dev/api/songs?q=marea&page=2", {
      headers: {
        cookie: "cc_session=abc; cc_csrf=xyz", "x-csrf-token": "xyz", accept: "application/json",
        "cf-connecting-ip": "203.0.113.9",
        "x-chordcraft-origin": "forged", "x-chordcraft-client-ip": "10.0.0.1", "x-forwarded-for": "10.0.0.2", "cf-ray": "1",
      },
    });
    await proxy(request, env, fetcher);
    const [target, init] = fetcher.mock.calls[0]!;
    const sent = new Headers(init!.headers);
    expect(target).toBe("https://chordcraft.tail1234.ts.net/api/songs?q=marea&page=2");
    expect(sent.get("x-chordcraft-origin")).toBe(SECRET);
    expect(sent.get("x-chordcraft-client-ip")).toBe("203.0.113.9");
    expect([sent.get("cookie"), sent.get("x-csrf-token"), sent.get("accept")]).toEqual(["cc_session=abc; cc_csrf=xyz", "xyz", "application/json"]);
    for (const name of ["x-forwarded-for", "cf-ray", "cf-connecting-ip", "host"]) expect(sent.has(name)).toBe(false);
    expect(init!.redirect).toBe("manual");
  });

  it("streams an upload body instead of buffering it", async () => {
    const fetcher = upstream(new Response("{}", { status: 202 }));
    const body = new ReadableStream<Uint8Array>({ start: (c) => (c.enqueue(new Uint8Array(8)), c.close()) });
    const request = new Request("https://chordcraft.pages.dev/api/audio/analyze", { method: "POST", body, duplex: "half" } as RequestInit);
    await proxy(request, env, fetcher);
    expect(fetcher.mock.calls[0]![1]!.body).toBe(request.body); // the same stream, passed through
  });

  it("reads the upload only as fast as the PC takes it (never buffers it)", async () => {
    let pulled = 0;
    const source = new ReadableStream<Uint8Array>(
      { pull: (c) => { pulled += 1; if (pulled > 80) c.close(); else c.enqueue(new Uint8Array(1024 * 1024)); } },
      { highWaterMark: 0 },
    );
    const observed: number[] = [];
    const slowPc = async (_input: Request | string | URL, init?: RequestInit) => {
      const reader = (init!.body as ReadableStream<Uint8Array>).getReader();
      for (let taken = 1; taken <= 5; taken += 1) {
        await reader.read();
        await new Promise((r) => setTimeout(r, 5));
        observed.push(pulled - taken); // chunks read from the visitor but not yet taken by the PC
      }
      await reader.cancel();
      return new Response("{}", { status: 202 });
    };
    const request = new Request("https://chordcraft.pages.dev/api/audio/analyze", { method: "POST", body: source, duplex: "half" } as RequestInit);
    expect((await proxy(request, env, slowPc)).status).toBe(202);
    expect(Math.max(...observed)).toBeLessThanOrEqual(1); // at most one 1 MB chunk ahead, not 80
  });

  it("keeps every cookie of the answer separate and marks the answer uncacheable", async () => {
    const headers = new Headers({ "content-type": "application/json" });
    headers.append("set-cookie", "cc_session=s1; HttpOnly; Secure; SameSite=Lax; Path=/");
    headers.append("set-cookie", "cc_csrf=c1; Secure; SameSite=Lax; Path=/");
    const response = await proxy(new Request("https://chordcraft.pages.dev/api/auth/login", { method: "POST", body: "{}" }), env, upstream(new Response('{"id":1}', { headers })));
    expect(response.headers.getSetCookie()).toEqual(["cc_session=s1; HttpOnly; Secure; SameSite=Lax; Path=/", "cc_csrf=c1; Secure; SameSite=Lax; Path=/"]);
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(await response.json()).toEqual({ id: 1 });
  });

  it("reports the PC as offline when it cannot be reached", async () => {
    const failures: ((input: Request | string | URL, init?: RequestInit) => Promise<Response>)[] = [
      async () => Promise.reject(new TypeError("fetch failed")),
      async () => new Response("Bad gateway", { status: 502 }),
      async () => new Response("", { status: 530 }),
    ];
    for (const fetcher of failures) {
      const response = await proxy(new Request("https://chordcraft.pages.dev/api/songs"), env, fetcher);
      expect(response.status).toBe(503);
      expect(response.headers.get("retry-after")).toBe("60");
      const body = await response.text();
      expect(JSON.parse(body).error.code).toBe("server_offline");
      expect(body).not.toContain(SECRET);
      expect(body).not.toContain("ts.net");
    }
  });

  it("passes the API's own errors through unchanged", async () => {
    const own = new Response('{"error":{"code":"analyzer_unavailable","message":"x","details":null}}', { status: 503, headers: { "content-type": "application/json" } });
    const response = await proxy(new Request("https://chordcraft.pages.dev/api/audio/analyze", { method: "POST", body: "x" }), env, upstream(own));
    expect(response.status).toBe(503);
    expect((await response.json()).error.code).toBe("analyzer_unavailable");
  });

  it("gives up waiting when the PC does not answer", async () => {
    vi.useFakeTimers();
    const hanging = (_input: Request | string | URL, init?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => init!.signal!.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))));
    const pending = proxy(new Request("https://chordcraft.pages.dev/api/songs"), env, hanging);
    await vi.advanceTimersByTimeAsync(20_000);
    expect((await pending).status).toBe(503);
    vi.useRealTimers();
  });
});
