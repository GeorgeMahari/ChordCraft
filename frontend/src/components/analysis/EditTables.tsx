import { memo, useEffect, useState } from "react";
import { Crosshair, Play, Trash2 } from "lucide-react";
import { useT } from "../../i18n";
import { formatTime, parseTime } from "../../lib/format";
import { NO_CHORD, type EditableChord, type EditableLine } from "../../lib/timeline";
import { IconButton } from "../ui/Button";
import { Badge } from "../ui/Card";

interface CommitProps {
  value: string;
  label: string;
  className: string;
  invalid?: boolean;
  onCommit: (value: string) => void;
}

/** Text input that reports its value on blur or Enter, so half-typed values are never applied. */
function CommitInput({ value, label, className, invalid, onCommit }: CommitProps) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return (
    <input
      aria-label={label}
      aria-invalid={invalid || undefined}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => {
        if (text !== value) onCommit(text);
        setText(value); // a refused value snaps back; an accepted one arrives as the new `value`
      }}
      onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
      className={`h-9 rounded border border-border bg-surface px-2 text-sm aria-[invalid=true]:border-danger ${className}`}
    />
  );
}

interface RowActions {
  onSeek: (seconds: number) => void;
  onRemove: (key: string) => void;
  /** Move the row's start to the current playback position. */
  onStartNow: (key: string) => void;
}

function Actions({ rowKey, start, name, onSeek, onRemove, onStartNow }: RowActions & { rowKey: string; start: number; name: string }) {
  const t = useT();
  return (
    <div className="flex justify-end">
      <IconButton label={`${t.analysis.playFromHere}: ${name}`} onClick={() => onSeek(start)}>
        <Play size={15} />
      </IconButton>
      <IconButton label={`${t.analysis.startNow}: ${name}`} onClick={() => onStartNow(rowKey)}>
        <Crosshair size={15} />
      </IconButton>
      <IconButton label={`${t.common.delete}: ${name}`} onClick={() => onRemove(rowKey)}>
        <Trash2 size={15} />
      </IconButton>
    </div>
  );
}

type ChordPatch = { chord?: string; start?: number };

interface ChordRowProps extends RowActions {
  chord: EditableChord;
  index: number;
  active: boolean;
  invalid: boolean;
  onChange: (key: string, patch: ChordPatch) => void;
}

const ChordRow = memo(function ChordRow({ chord, index, active, invalid, onChange, ...actions }: ChordRowProps) {
  const t = useT();
  return (
    <tr className={`border-t border-border ${active ? "bg-accent-soft" : ""}`}>
      <td className="px-3 py-1">
        <CommitInput
          label={`${t.player.start} ${index + 1}`}
          value={formatTime(chord.start, true)}
          className="w-20 font-mono tabular-nums"
          onCommit={(text) => {
            const start = parseTime(text);
            if (start !== null) onChange(chord.key, { start });
          }}
        />
      </td>
      <td className="px-3 py-1">
        <CommitInput
          label={`${t.player.chord} ${index + 1}`}
          value={chord.chord}
          invalid={invalid}
          className="w-28 font-mono font-semibold"
          onCommit={(text) => text.trim() && onChange(chord.key, { chord: text.trim() })}
        />
      </td>
      <td className="whitespace-nowrap px-3 py-1 text-xs tabular-nums text-muted">{chord.bar ? `${chord.bar}.${chord.beat}` : "—"}</td>
      <td className="whitespace-nowrap px-3 py-1 text-xs tabular-nums text-muted">
        {chord.uncertain && chord.guess ? (
          <button
            type="button"
            onClick={() => onChange(chord.key, { chord: chord.guess! })}
            className="min-h-9 rounded-md border border-warning/30 bg-warning/10 px-2 font-medium text-warning transition-colors duration-150 hover:bg-warning/20"
          >
            {t.analysis.maybe(chord.guess)}
          </button>
        ) : chord.uncertain ? <Badge tone="warning">{t.analysis.uncertain}</Badge> : chord.confidence !== null ? `${Math.round(chord.confidence * 100)}%` : "—"}
      </td>
      <td className="px-1 py-1">
        <Actions rowKey={chord.key} start={chord.start} name={`${chord.chord} ${formatTime(chord.start, true)}`} {...actions} />
      </td>
    </tr>
  );
});

interface ChordTableProps extends RowActions {
  chords: EditableChord[];
  activeIndex: number;
  invalidKeys: Set<string>;
  onChange: (key: string, patch: ChordPatch) => void;
}

export const ChordTable = memo(function ChordTable({ chords, activeIndex, invalidKeys, ...handlers }: ChordTableProps) {
  const t = useT();
  return (
    <div className="max-h-[28rem] overflow-auto rounded-lg border border-border">
      <table className="w-full text-sm">
        <thead className="sticky top-0 z-10 bg-surface text-left text-xs text-muted">
          <tr>
            <th className="px-3 py-2 font-medium">{t.player.start}</th>
            <th className="px-3 py-2 font-medium">{t.player.chord}</th>
            <th className="px-3 py-2 font-medium">{t.analysis.barBeat}</th>
            <th className="px-3 py-2 font-medium">{t.player.confidence}</th>
            <th className="px-3 py-2">
              <span className="sr-only">{t.analysis.actions}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {chords.map((chord, i) => (
            <ChordRow key={chord.key} chord={chord} index={i} active={i === activeIndex} invalid={invalidKeys.has(chord.key)} {...handlers} />
          ))}
        </tbody>
      </table>
      {!chords.some((c) => c.chord !== NO_CHORD) && <p className="p-4 text-sm text-muted">{t.analysis.noChords}</p>}
    </div>
  );
});

interface LyricsTableProps extends RowActions {
  lines: EditableLine[];
  activeIndex: number;
  onChange: (key: string, patch: { text?: string; start?: number }) => void;
}

export const LyricsTable = memo(function LyricsTable({ lines, activeIndex, onChange, ...actions }: LyricsTableProps) {
  const t = useT();
  if (lines.length === 0) return <p className="rounded-lg border border-border p-4 text-sm text-muted">{t.analysis.noLyrics}</p>;
  return (
    <ul className="max-h-[28rem] overflow-auto rounded-lg border border-border">
      {lines.map((line, i) => (
        <li key={line.key} className={`flex flex-wrap items-center gap-2 border-t border-border px-3 py-1 first:border-t-0 ${i === activeIndex ? "bg-accent-soft" : ""}`}>
          <CommitInput
            label={`${t.player.start} ${t.analysis.line} ${i + 1}`}
            value={formatTime(line.start, true)}
            className="w-20 font-mono tabular-nums"
            onCommit={(text) => {
              const start = parseTime(text);
              if (start !== null) onChange(line.key, { start });
            }}
          />
          <CommitInput label={`${t.analysis.line} ${i + 1}`} value={line.text} className="min-w-[10rem] flex-1" onCommit={(text) => onChange(line.key, { text })} />
          <Actions rowKey={line.key} start={line.start} name={`${t.analysis.line} ${i + 1}`} {...actions} />
        </li>
      ))}
    </ul>
  );
});
