import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CloudOff } from "lucide-react";
import { useT } from "../../i18n";
import { useServer } from "../../stores/server";

/** Seconds between checks while the server is off. Each check is one request to the proxy,
 *  which counts against its free daily quota, so it is deliberately slow. */
export const OFFLINE_CHECK_MS = 30_000;

/** Banner shown while the server is off; checks quietly until it is back, then reloads data. */
export function ServerStatus() {
  const t = useT();
  const offline = useServer((s) => s.offline);
  const setOffline = useServer((s) => s.setOffline);
  const client = useQueryClient();

  useEffect(() => {
    if (!offline) return;
    const timer = window.setInterval(async () => {
      try {
        const response = await fetch("/api/health", { credentials: "same-origin", cache: "no-store" });
        if (response.ok) {
          setOffline(false);
          void client.invalidateQueries();
        }
      } catch {
        /* still off */
      }
    }, OFFLINE_CHECK_MS);
    return () => window.clearInterval(timer);
  }, [offline, setOffline, client]);

  if (!offline) return null;
  return (
    <div role="status" className="border-b border-warning/30 bg-warning/10">
      <div className="mx-auto flex max-w-7xl items-start gap-3 px-4 py-3 text-sm">
        <CloudOff size={18} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />
        <p>
          <strong>{t.server.offlineTitle}</strong> {t.server.offlineBody}
        </p>
      </div>
    </div>
  );
}
