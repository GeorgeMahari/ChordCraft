/**
 * Cloudflare Pages function behind `/api/*`: forwards requests to the ChordCraft API on the
 * owner's PC (published with Tailscale Funnel) and adds the origin secret.
 *
 * Why a proxy and not calling the PC directly from the browser: the site and its API keep one
 * origin (`*.pages.dev`), so the HttpOnly session cookie stays first-party and the existing
 * CSRF protection works unchanged.
 *
 * Security:
 * - Answers only on the production host. Preview deployments of other branches never forward
 *   anything, so they cannot use the secret.
 * - Drops every `X-ChordCraft-*`, `CF-*` and forwarding header sent by the visitor, then
 *   adds the secret and the visitor's IP as Cloudflare saw it.
 * - Never puts the secret (or any configuration) in a response or a log.
 * - Bodies are streamed both ways (uploads up to the API's 80 MB limit), never buffered.
 * - PC off or unreachable: `503 server_offline`, which the site shows as a banner.
 *
 * Configuration (Pages > Settings > Variables, Production only, ORIGIN_SECRET encrypted):
 *   ORIGIN_URL       https://<machine>.<tailnet>.ts.net
 *   ORIGIN_SECRET    the value of CHORDCRAFT_ORIGIN_SECRET on the PC
 *   PRODUCTION_HOST  e.g. chordcraft.pages.dev
 */

export interface ProxyEnv {
  ORIGIN_URL?: string;
  ORIGIN_SECRET?: string;
  PRODUCTION_HOST?: string;
}

type Fetcher = (input: Request | string | URL, init?: RequestInit) => Promise<Response>;

/** Time to wait for the PC to start answering; uploads get longer (they stream first). */
export const HEADERS_TIMEOUT_MS = 20_000;
export const UPLOAD_TIMEOUT_MS = 10 * 60_000;

const DROPPED_REQUEST = new Set([
  "host", "connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade",
  "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip", "forwarded", "true-client-ip",
]);
const DROPPED_RESPONSE = new Set(["connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade"]);
const OFFLINE_STATUSES = new Set([502, 504, 520, 521, 522, 523, 524, 530]);

function errorResponse(status: number, code: string, message: string, extra: Record<string, string> = {}): Response {
  return new Response(JSON.stringify({ error: { code, message, details: null } }), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...extra },
  });
}

export const offline = () =>
  errorResponse(503, "server_offline", "Serverul ChordCraft este oprit momentan. Încearcă din nou puțin mai târziu.", { "retry-after": "60" });

export async function proxy(request: Request, env: ProxyEnv, fetcher: Fetcher = fetch): Promise<Response> {
  const url = new URL(request.url);
  if (!env.ORIGIN_URL || !env.ORIGIN_SECRET || !env.PRODUCTION_HOST || url.host !== env.PRODUCTION_HOST) {
    return errorResponse(404, "not_available", "API-ul este disponibil doar pe adresa principală a site-ului.");
  }

  const headers = new Headers();
  request.headers.forEach((value, key) => {
    const name = key.toLowerCase();
    if (DROPPED_REQUEST.has(name) || name.startsWith("x-chordcraft-") || name.startsWith("cf-")) return;
    headers.set(key, value);
  });
  headers.set("X-ChordCraft-Origin", env.ORIGIN_SECRET);
  const visitor = request.headers.get("cf-connecting-ip");
  if (visitor) headers.set("X-ChordCraft-Client-IP", visitor);

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), hasBody ? UPLOAD_TIMEOUT_MS : HEADERS_TIMEOUT_MS);
  let upstream: Response;
  try {
    const target = new URL(url.pathname + url.search, env.ORIGIN_URL);
    upstream = await fetcher(target.toString(), {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      redirect: "manual",
      signal: controller.signal,
      // Needed by Node's fetch for a streamed body; ignored by Cloudflare.
      ...(hasBody ? { duplex: "half" } : {}),
    } as RequestInit);
  } catch {
    return offline(); // PC off, Funnel down, network error or timeout
  } finally {
    clearTimeout(timer);
  }
  if (OFFLINE_STATUSES.has(upstream.status)) return offline();

  const out = new Headers();
  upstream.headers.forEach((value, key) => {
    if (!DROPPED_RESPONSE.has(key.toLowerCase()) && key.toLowerCase() !== "set-cookie") out.append(key, value);
  });
  // Several cookies (session + CSRF) must stay separate headers.
  const cookies = typeof upstream.headers.getSetCookie === "function" ? upstream.headers.getSetCookie() : [];
  for (const cookie of cookies) out.append("set-cookie", cookie);
  if (!out.has("cache-control")) out.set("cache-control", "no-store");
  return new Response(upstream.body, { status: upstream.status, statusText: upstream.statusText, headers: out });
}
