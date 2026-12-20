import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../../lib/api";
import type { ArrangementDetail, Correction, Proposal, Revision } from "../../lib/types";
import { useT } from "../../i18n";
import { useAuth } from "../../stores/auth";
import { formatDate } from "../../lib/format";
import { useInvalidateArrangement } from "../../lib/hooks";
import { Dialog } from "../ui/Dialog";
import { Button } from "../ui/Button";
import { Badge } from "../ui/Card";
import { Select, Textarea } from "../ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../ui/States";
import { toast } from "../ui/Toast";

export function ReportDialog({ arrangementId, open, onClose }: { arrangementId: number; open: boolean; onClose: () => void }) {
  const t = useT();
  const [reason, setReason] = useState("incorrect");
  const [details, setDetails] = useState("");
  const send = useMutation({
    mutationFn: () => api(`/api/arrangements/${arrangementId}/reports`, { body: { reason, details: details || null } }),
    onSuccess: () => {
      toast.success(t.report.sent);
      setDetails("");
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.report.title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t.common.cancel}</Button>
          <Button onClick={() => send.mutate()} loading={send.isPending}>{t.report.submit}</Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <Select label={t.report.reason} value={reason} onChange={(e) => setReason(e.target.value)}>
          {Object.entries(t.report.reasons).map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </Select>
        <Textarea label={t.report.details} rows={4} maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} />
      </div>
    </Dialog>
  );
}

export function HistoryDialog({ arrangement, open, onClose }: { arrangement: ArrangementDetail; open: boolean; onClose: () => void }) {
  const t = useT();
  const user = useAuth((s) => s.user);
  const invalidate = useInvalidateArrangement();
  const revisions = useQuery({
    queryKey: ["revisions", arrangement.id],
    queryFn: () => api<Revision[]>(`/api/arrangements/${arrangement.id}/revisions`),
    enabled: open,
  });
  const [selected, setSelected] = useState<number | null>(null);
  const restore = useMutation({
    mutationFn: (n: number) => api(`/api/arrangements/${arrangement.id}/revisions/${n}/restore`, { method: "POST" }),
    onSuccess: () => {
      toast.success(t.history.restored);
      invalidate(arrangement.id);
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const isOwner = user?.id === arrangement.contributor.id;
  const current = revisions.data?.find((r) => r.revision_number === selected);

  return (
    <Dialog open={open} onClose={onClose} title={t.song.history} wide>
      {revisions.isLoading && <LoadingState />}
      {revisions.error && <ErrorState error={revisions.error} compact />}
      {revisions.data?.length === 0 && <EmptyState title={t.history.empty} />}
      <div className="grid gap-4 md:grid-cols-[16rem_1fr]">
        <ol className="flex flex-col gap-1">
          {revisions.data?.map((rev) => (
            <li key={rev.id}>
              <button
                onClick={() => setSelected(rev.revision_number)}
                className={`w-full rounded-lg px-3 py-2 text-left text-sm ${selected === rev.revision_number ? "bg-accent-soft" : "hover:bg-surface-2"}`}
              >
                <span className="font-semibold">v{rev.revision_number}</span>
                {rev.revision_number === arrangement.version && <span className="text-xs text-accent-strong"> · {t.history.current}</span>}
                <span className="block truncate text-muted">{rev.change_summary}</span>
                <span className="block text-xs text-subtle">
                  {rev.user?.username ?? "—"} · {formatDate(rev.created_at)}
                </span>
              </button>
            </li>
          ))}
        </ol>
        {current && (
          <div className="flex min-w-0 flex-col gap-3">
            <p className="text-xs text-muted">
              {current.snapshot.original_key ?? "—"} · capo {current.snapshot.capo_fret} · {t.history.events(current.snapshot.chord_events.length)}
            </p>
            <pre className="sheet max-h-80 overflow-auto rounded-lg bg-surface-2 p-3 text-xs">{current.snapshot.tablature_content || "—"}</pre>
            {isOwner && current.revision_number !== arrangement.version && (
              <Button variant="secondary" onClick={() => restore.mutate(current.revision_number)} loading={restore.isPending}>
                {t.history.restore}
              </Button>
            )}
          </div>
        )}
      </div>
    </Dialog>
  );
}

export function ProposalsDialog({ arrangement, open, onClose }: { arrangement: ArrangementDetail; open: boolean; onClose: () => void }) {
  const t = useT();
  const user = useAuth((s) => s.user);
  const invalidate = useInvalidateArrangement();
  const proposals = useQuery({
    queryKey: ["proposals", arrangement.id],
    queryFn: () => api<Proposal[]>(`/api/arrangements/${arrangement.id}/proposals`),
    enabled: open,
  });
  const review = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: "accept" | "reject" }) => api(`/api/proposals/${id}/review`, { body: { decision } }),
    onSuccess: (_, vars) => {
      toast.success(vars.decision === "accept" ? t.proposals.accepted : t.proposals.rejected);
      invalidate(arrangement.id);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const isOwner = user?.id === arrangement.contributor.id;
  return (
    <Dialog open={open} onClose={onClose} title={t.song.proposals} wide>
      {proposals.isLoading && <LoadingState />}
      {proposals.error && <ErrorState error={proposals.error} compact />}
      {proposals.data?.length === 0 && <EmptyState title={t.proposals.empty} />}
      <ul className="flex flex-col gap-3">
        {proposals.data?.map((p) => (
          <li key={p.id} className="rounded-lg border border-border p-3">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-semibold">{p.change_summary}</span>
              <Badge tone={p.status === "accepted" ? "success" : p.status === "rejected" ? "danger" : "warning"}>{t.proposals.status[p.status]}</Badge>
              <span className="text-xs text-muted">
                {p.user.username} · {formatDate(p.created_at)} · {t.proposals.basedOn(p.base_version)}
              </span>
            </div>
            <pre className="sheet mt-2 max-h-56 overflow-auto rounded-lg bg-surface-2 p-3 text-xs">{p.snapshot.tablature_content || "—"}</pre>
            {isOwner && p.status === "pending" && (
              <div className="mt-2 flex gap-2">
                <Button size="sm" onClick={() => review.mutate({ id: p.id, decision: "accept" })} loading={review.isPending}>{t.proposals.accept}</Button>
                <Button size="sm" variant="ghost" onClick={() => review.mutate({ id: p.id, decision: "reject" })}>{t.proposals.reject}</Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

export function CorrectionsDialog({ arrangement, open, onClose }: { arrangement: ArrangementDetail; open: boolean; onClose: () => void }) {
  const t = useT();
  const user = useAuth((s) => s.user);
  const invalidate = useInvalidateArrangement();
  const corrections = useQuery({
    queryKey: ["corrections", arrangement.id],
    queryFn: () => api<Correction[]>(`/api/arrangements/${arrangement.id}/corrections`),
    enabled: open,
  });
  const review = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: "accept" | "reject" }) => api(`/api/corrections/${id}/review`, { body: { decision } }),
    onSuccess: () => invalidate(arrangement.id),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const isOwner = user?.id === arrangement.contributor.id;
  return (
    <Dialog open={open} onClose={onClose} title={t.song.corrections}>
      {corrections.isLoading && <LoadingState />}
      {corrections.data?.length === 0 && <EmptyState title={t.proposals.empty} />}
      <ul className="flex flex-col gap-2">
        {corrections.data?.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-border p-3 text-sm">
            <span className="font-mono">{c.original_chord}</span> → <span className="font-mono font-semibold text-chord">{c.proposed_chord}</span>
            <Badge tone={c.review_status === "accepted" ? "success" : c.review_status === "rejected" ? "danger" : "warning"}>{t.proposals.status[c.review_status]}</Badge>
            <span className="text-xs text-muted">{c.user.username}</span>
            {c.comment && <p className="w-full text-xs text-muted">{c.comment}</p>}
            {isOwner && c.review_status === "pending" && (
              <div className="flex w-full gap-2">
                <Button size="sm" onClick={() => review.mutate({ id: c.id, decision: "accept" })}>{t.proposals.accept}</Button>
                <Button size="sm" variant="ghost" onClick={() => review.mutate({ id: c.id, decision: "reject" })}>{t.proposals.reject}</Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
