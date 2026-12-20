import type { ReactNode } from "react";
import { AlertTriangle, Music2 } from "lucide-react";
import { Button } from "./Button";
import { Spinner } from "./Spinner";
import { errorMessage } from "../../lib/api";
import { useT } from "../../i18n";

export function LoadingState({ label }: { label?: string }) {
  const t = useT();
  return (
    <div className="flex items-center justify-center gap-3 py-16 text-muted" role="status" aria-live="polite">
      <Spinner />
      <span>{label ?? t.common.loading}</span>
    </div>
  );
}

export function ErrorState({ error, onRetry, compact }: { error: unknown; onRetry?: () => void; compact?: boolean }) {
  const t = useT();
  return (
    <div role="alert" className={`flex flex-col items-center gap-3 rounded-xl border border-danger/30 bg-danger/5 text-center ${compact ? "p-4" : "px-6 py-12"}`}>
      <AlertTriangle className="text-danger" size={compact ? 20 : 28} aria-hidden="true" />
      <p className="max-w-md text-sm text-text">{errorMessage(error)}</p>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          {t.common.retry}
        </Button>
      )}
    </div>
  );
}

export function EmptyState({ title, body, action, icon }: { title: ReactNode; body?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-border px-6 py-12 text-center">
      <div className="rounded-full bg-accent-soft p-3 text-accent-strong">{icon ?? <Music2 size={22} aria-hidden="true" />}</div>
      <p className="font-medium">{title}</p>
      {body && <p className="max-w-md text-sm text-muted">{body}</p>}
      {action}
    </div>
  );
}

export function InlineAlert({ tone = "info", children }: { tone?: "info" | "warning" | "danger" | "success"; children: ReactNode }) {
  const styles = {
    info: "border-accent/30 bg-accent-soft text-text",
    warning: "border-warning/30 bg-warning/10 text-text",
    danger: "border-danger/30 bg-danger/10 text-text",
    success: "border-success/30 bg-success/10 text-text",
  }[tone];
  return <div className={`rounded-lg border px-4 py-3 text-sm ${styles}`} role={tone === "danger" ? "alert" : "note"}>{children}</div>;
}
