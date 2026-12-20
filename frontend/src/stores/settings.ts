import { create } from "zustand";
import { createJSONStorage, persist, type StateStorage } from "zustand/middleware";
import type { Naming, Spelling } from "../lib/types";
import { STANDARD_TUNING } from "../config/app";

/** Per-browser preferences. Never holds credentials or anything that must persist reliably. */
export interface SettingsState {
  theme: "dark" | "light";
  locale: string;
  naming: Naming;
  spelling: Spelling;
  defaultTuning: string;
  defaultCapo: number;
  analysisMethod: string | null;
  set: (patch: Partial<Omit<SettingsState, "set" | "reset">>) => void;
  reset: () => void;
}

const defaults = {
  theme: "dark" as const,
  locale: "ro",
  naming: "standard" as Naming,
  spelling: "auto" as Spelling,
  defaultTuning: STANDARD_TUNING,
  defaultCapo: 0,
  analysisMethod: null,
};

// localStorage may be unavailable (private mode, blocked storage) — fall back silently.
const safeStorage: StateStorage = {
  getItem: (name) => {
    try {
      return localStorage.getItem(name);
    } catch {
      return null;
    }
  },
  setItem: (name, value) => {
    try {
      localStorage.setItem(name, value);
    } catch {
      /* ignore */
    }
  },
  removeItem: (name) => {
    try {
      localStorage.removeItem(name);
    } catch {
      /* ignore */
    }
  },
};

export const useSettings = create<SettingsState>()(
  persist(
    (set) => ({
      ...defaults,
      set: (patch) => set(patch),
      reset: () => set(defaults),
    }),
    { name: "chordcraft-settings", storage: createJSONStorage(() => safeStorage) },
  ),
);
