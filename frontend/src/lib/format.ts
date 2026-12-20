import { ro } from "../i18n/ro";

const dateFormatter = new Intl.DateTimeFormat("ro-RO", { day: "numeric", month: "short", year: "numeric" });

export function formatDate(iso: string): string {
  const date = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return Number.isNaN(date.getTime()) ? iso : dateFormatter.format(date);
}

/** Seconds -> m:ss.t */
export function formatTime(seconds: number | null | undefined, precise = false): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "—";
  const total = Math.max(0, seconds);
  const minutes = Math.floor(total / 60);
  const rest = total - minutes * 60;
  const secs = precise ? rest.toFixed(1).padStart(4, "0") : String(Math.floor(rest)).padStart(2, "0");
  return `${minutes}:${secs}`;
}

/** Parses "1:23.4" or "83.4" into seconds; returns null if invalid. */
export function parseTime(text: string): number | null {
  const value = text.trim();
  if (!value) return null;
  const match = /^(?:(\d+):)?(\d+(?:[.,]\d+)?)$/.exec(value);
  if (!match) return null;
  const minutes = match[1] ? Number(match[1]) : 0;
  const seconds = Number(match[2]!.replace(",", "."));
  return minutes * 60 + seconds;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function difficultyLabel(value: string): string {
  return ro.enums.difficulty[value as keyof typeof ro.enums.difficulty] ?? value;
}

export function typeLabel(value: string): string {
  return ro.enums.arrangementType[value as keyof typeof ro.enums.arrangementType] ?? value;
}

export function semitoneLabel(value: number): string {
  return value > 0 ? `+${value}` : String(value);
}
