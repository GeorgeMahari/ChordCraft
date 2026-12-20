import { Minus, Plus, RotateCcw } from "lucide-react";
import { useT } from "../../i18n";
import { semitoneLabel } from "../../lib/format";
import type { Naming, Spelling } from "../../lib/types";
import { useSettings } from "../../stores/settings";
import { IconButton } from "../ui/Button";

interface Props {
  semitones: number;
  onChange: (value: number) => void;
  originalKey?: string | null;
  currentKey?: string | null;
}

/** Semitone stepper with reset, plus accidental-spelling and naming-system preferences. */
export function TransposeControl({ semitones, onChange, originalKey, currentKey }: Props) {
  const t = useT();
  const { spelling, naming, set } = useSettings();
  return (
    <div className="flex flex-wrap items-center gap-3">
      <div className="flex items-center gap-1 rounded-lg border border-border bg-surface-2 p-1" role="group" aria-label={t.transpose.label}>
        <IconButton size="sm" label={t.transpose.down} onClick={() => onChange(Math.max(-11, semitones - 1))}>
          <Minus size={16} />
        </IconButton>
        <output className="min-w-[4.5rem] text-center text-sm font-semibold tabular-nums" aria-live="polite" aria-label={t.transpose.label}>
          {semitones === 0 ? t.transpose.original : semitoneLabel(semitones)}
        </output>
        <IconButton size="sm" label={t.transpose.up} onClick={() => onChange(Math.min(11, semitones + 1))}>
          <Plus size={16} />
        </IconButton>
        <IconButton size="sm" label={t.transpose.reset} onClick={() => onChange(0)} disabled={semitones === 0}>
          <RotateCcw size={15} />
        </IconButton>
      </div>
      {(originalKey || currentKey) && (
        <span className="text-sm text-muted">
          {originalKey && semitones !== 0 ? (
            <>
              <span className="font-mono">{originalKey}</span> → <span className="font-mono font-semibold text-chord">{currentKey}</span>
            </>
          ) : (
            <span className="font-mono font-semibold text-chord">{currentKey ?? originalKey}</span>
          )}
        </span>
      )}
      <label className="flex items-center gap-2 text-xs text-muted">
        {t.transpose.spelling}
        <select value={spelling} onChange={(e) => set({ spelling: e.target.value as Spelling })} className="h-8 rounded-md border border-border bg-surface px-2 text-xs text-text">
          <option value="auto">{t.transpose.spellingAuto}</option>
          <option value="sharp">{t.transpose.spellingSharp}</option>
          <option value="flat">{t.transpose.spellingFlat}</option>
        </select>
      </label>
      <label className="flex items-center gap-2 text-xs text-muted">
        {t.transpose.naming}
        <select value={naming} onChange={(e) => set({ naming: e.target.value as Naming })} className="h-8 rounded-md border border-border bg-surface px-2 text-xs text-text">
          <option value="standard">{t.transpose.namingStandard}</option>
          <option value="latin">{t.transpose.namingLatin}</option>
          <option value="german">{t.transpose.namingGerman}</option>
        </select>
      </label>
    </div>
  );
}
