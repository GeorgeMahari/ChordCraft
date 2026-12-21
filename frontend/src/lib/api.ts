/**
 * Minimal API client.
 *
 * Authentication is an HttpOnly session cookie set by the backend — no token is ever stored
 * in JavaScript or localStorage. State-changing requests echo the `cc_csrf` cookie in the
 * `X-CSRF-Token` header (double-submit CSRF protection).
 */

import { useServer } from "../stores/server";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: unknown = null,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** Field-level messages from validation errors, keyed by field path. */
  fieldErrors(): Record<string, string> {
    if (this.code !== "validation_error" || !Array.isArray(this.details)) return {};
    const out: Record<string, string> = {};
    for (const item of this.details as { field: string; message: string }[]) out[item.field] = item.message;
    return out;
  }
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function readCookie(name: string): string | null {
  const match = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

async function ensureCsrf(): Promise<string> {
  let token = readCookie("cc_csrf");
  if (!token) {
    await fetch("/api/health", { credentials: "same-origin" });
    token = readCookie("cc_csrf");
  }
  return token ?? "";
}

type Query = Record<string, string | number | boolean | null | undefined>;

export interface RequestOptions {
  method?: string;
  body?: unknown;
  query?: Query;
  form?: FormData;
  signal?: AbortSignal;
}

function buildUrl(path: string, query?: Query): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = (options.method ?? (options.body !== undefined || options.form ? "POST" : "GET")).toUpperCase();
  const headers: Record<string, string> = { Accept: "application/json" };
  if (UNSAFE.has(method)) headers["X-CSRF-Token"] = await ensureCsrf();
  let body: BodyInit | undefined;
  if (options.form) body = options.form;
  else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), { method, headers, body, credentials: "same-origin", signal: options.signal });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError(0, "network_error", "Serverul nu poate fi contactat. Verifică dacă backend-ul rulează.");
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  const error = (data as { error?: { code: string; message: string; details: unknown } } | null)?.error;
  // The proxy answers server_offline when the owner's PC is off; anything else means it is up.
  useServer.getState().setOffline(error?.code === "server_offline");
  if (!response.ok) {
    throw new ApiError(response.status, error?.code ?? "http_error", error?.message ?? `Eroare ${response.status}`, error?.details ?? null);
  }
  return data as T;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "A apărut o eroare neașteptată.";
}
