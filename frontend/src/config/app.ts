import branding from "../../../branding.json";

/** Central project identity, shared with the backend via /branding.json at the repo root. */
export const APP = {
  name: branding.name,
  tagline: branding.tagline,
  description: branding.description,
} as const;

export const STANDARD_TUNING = "E A D G B E";
