import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import type { ChordEventInput } from "../../lib/types";
import { useT } from "../../i18n";
import { formatTime, parseTime } from "../../lib/format";
import { Button, IconButton } from "../ui/Button";

export interface EditableEvent extends ChordEventInput {
  key: string;
}

let counter = 0;
export const newEventKey = () => `e${Date.now()}-${counter++}`;

interface Props {
  events: EditableEvent[];
  onChange: (events: EditableEvent[]) => void;
  errors?: Record<number, string>;
}

/** Simple list editor for the chord timeline (chord + optional start time). */
export function TimelineEditor({ events, onChange, errors = {} }: Props) {
  const t = useT();
  const update = (index: number, patch: Partial<EditableEvent>) => onChange(events.map((e, i) => (i === index ? { ...e, ...patch } : e)));
  const move = (index: number, delta: number) => {
    const next = [...events];
    const [item] = next.splice(index, 1);
    next.splice(index + delta, 0, item!);
    onChange(next);
  };
  return (
    <div className="flex flex-col gap-2">
      {events.length > 0 && (
        <div className="grid grid-cols-[2.5rem_1fr_6rem_auto] gap-2 px-1 text-xs text-subtle">
          <span>#</span>
          <span>{t.player.chord}</span>
          <span>{t.player.start}</span>
          <span />
        </div>
      )}
      <ol className="flex max-h-80 flex-col gap-1.5 overflow-y-auto">
        {events.map((event, index) => (
          <li key={event.key} className="grid grid-cols-[2.5rem_1fr_6rem_auto] items-center gap-2">
            <span className="text-xs tabular-nums text-subtle">{index + 1}</span>
            <div>
              <input
                aria-label={`${t.player.chord} ${index + 1}`}
                value={event.chord_name}
                onChange={(e) => update(index, { chord_name: e.target.value })}
                aria-invalid={errors[index] ? true : undefined}
                className="h-8 w-full rounded-md border border-border bg-surface px-2 font-mono text-sm aria-[invalid=true]:border-danger"
              />
              {errors[index] && <p className="mt-0.5 text-xs text-danger">{errors[index]}</p>}
            </div>
            <input
              aria-label={`${t.player.start} ${index + 1}`}
              placeholder="m:ss"
              defaultValue={event.start_time_seconds != null ? formatTime(event.start_time_seconds, true) : ""}
              onBlur={(e) => update(index, { start_time_seconds: parseTime(e.target.value) })}
              className="h-8 w-full rounded-md border border-border bg-surface px-2 font-mono text-sm tabular-nums"
            />
            <div className="flex">
              <IconButton size="sm" label={t.editor.moveUp} disabled={index === 0} onClick={() => move(index, -1)}>
                <ArrowUp size={14} />
              </IconButton>
              <IconButton size="sm" label={t.editor.moveDown} disabled={index === events.length - 1} onClick={() => move(index, 1)}>
                <ArrowDown size={14} />
              </IconButton>
              <IconButton size="sm" label={t.common.delete} onClick={() => onChange(events.filter((_, i) => i !== index))}>
                <Trash2 size={14} />
              </IconButton>
            </div>
          </li>
        ))}
      </ol>
      <Button variant="ghost" size="sm" className="self-start" onClick={() => onChange([...events, { key: newEventKey(), chord_name: "" }])}>
        <Plus size={14} aria-hidden="true" /> {t.player.addChord}
      </Button>
    </div>
  );
}
