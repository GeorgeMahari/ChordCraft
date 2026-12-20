import { create } from "zustand";
import { CheckCircle2, AlertTriangle, Info, X } from "lucide-react";

type ToastTone = "success" | "error" | "info";
interface Toast {
  id: number;
  tone: ToastTone;
  message: string;
}

interface ToastState {
  toasts: Toast[];
  push: (tone: ToastTone, message: string) => void;
  dismiss: (id: number) => void;
}

let nextId = 1;

export const useToasts = create<ToastState>()((set, get) => ({
  toasts: [],
  push: (tone, message) => {
    const id = nextId++;
    set({ toasts: [...get().toasts, { id, tone, message }].slice(-4) });
    window.setTimeout(() => get().dismiss(id), tone === "error" ? 7000 : 4000);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}));

export const toast = {
  success: (message: string) => useToasts.getState().push("success", message),
  error: (message: string) => useToasts.getState().push("error", message),
  info: (message: string) => useToasts.getState().push("info", message),
};

const icons = { success: CheckCircle2, error: AlertTriangle, info: Info };
const tones = { success: "text-success", error: "text-danger", info: "text-accent-strong" };

export function ToastViewport() {
  const { toasts, dismiss } = useToasts();
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2" aria-live="polite">
      {toasts.map((item) => {
        const Icon = icons[item.tone];
        return (
          <div key={item.id} role={item.tone === "error" ? "alert" : "status"} className="animate-fade-in pointer-events-auto flex items-start gap-3 rounded-xl border border-border bg-surface-2 px-4 py-3 text-sm shadow-xl">
            <Icon size={18} className={`mt-0.5 shrink-0 ${tones[item.tone]}`} aria-hidden="true" />
            <p className="flex-1">{item.message}</p>
            <button onClick={() => dismiss(item.id)} className="text-muted hover:text-text" aria-label="Închide notificarea">
              <X size={16} />
            </button>
          </div>
        );
      })}
    </div>
  );
}
