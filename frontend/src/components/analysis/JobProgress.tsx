import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useT } from "../../i18n";
import { api, errorMessage } from "../../lib/api";
import type { AnalysisJob } from "../../lib/types";
import { Button } from "../ui/Button";
import { toast } from "../ui/Toast";

/** Real progress reported by the worker, with the option to stop it.
 *  While the job waits, it shows its place in the queue and whether a worker is connected. */
export function JobProgress({ job }: { job: AnalysisJob }) {
  const t = useT();
  const client = useQueryClient();
  const cancel = useMutation({
    mutationFn: () => api<AnalysisJob>(`/api/audio/jobs/${job.id}/cancel`, { method: "POST" }),
    onSuccess: (updated) => {
      client.setQueryData(["audio-job", job.id], updated);
      void client.invalidateQueries({ queryKey: ["audio-jobs"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const percent = Math.round(job.progress * 100);
  const waiting = job.status === "queued";
  return (
    <div className="flex flex-col gap-3">
      <div className="flex justify-between text-sm">
        <span aria-live="polite">
          {t.analysis.stages[job.stage] ?? job.stage}
          {waiting && job.queue_position ? <span className="text-muted"> · {t.analysis.queuePosition(job.queue_position)}</span> : null}
        </span>
        {!waiting && <span className="tabular-nums text-muted">{percent}%</span>}
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-surface-3" role="progressbar" aria-label={t.analysis.progress} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full w-full origin-left rounded-full bg-accent transition-transform duration-300" style={{ transform: `scaleX(${Math.max(0.02, job.progress)})` }} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted">{waiting && !job.worker_online ? t.analysis.waitingForWorker : t.analysis.progressHint}</p>
        <Button size="sm" variant="secondary" onClick={() => cancel.mutate()} loading={cancel.isPending}>
          {t.analysis.cancel}
        </Button>
      </div>
    </div>
  );
}
