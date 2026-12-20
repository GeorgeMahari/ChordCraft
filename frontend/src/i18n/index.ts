import { ro, type Messages } from "./ro";
import { useSettings } from "../stores/settings";

const catalogs: Record<string, Messages> = { ro };

/** Messages for the active locale (currently only Romanian is shipped). */
export function useT(): Messages {
  const locale = useSettings((s) => s.locale);
  return catalogs[locale] ?? ro;
}

export const availableLocales = Object.keys(catalogs);
