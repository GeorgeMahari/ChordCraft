import { useState } from "react";
import { ArrowDown, ArrowUp, Plus } from "lucide-react";
import type { SheetSection } from "../../lib/types";
import { useT } from "../../i18n";
import { Button, IconButton } from "../ui/Button";

/** Move a section's lines (as reported by the server parser) up or down by one block. */
export function moveSection(text: string, sections: SheetSection[], index: number, delta: -1 | 1): string {
  const target = index + delta;
  if (target < 0 || target >= sections.length) return text;
  const lines = text.split("\n");
  const blocks = sections.map((s) => lines.slice(s.start_line, s.start_line + s.line_count));
  const prefix = lines.slice(0, sections[0]!.start_line);
  const last = sections[sections.length - 1]!;
  const suffix = lines.slice(last.start_line + last.line_count);
  [blocks[index], blocks[target]] = [blocks[target]!, blocks[index]!];
  // Keep a blank line at the end of each block so moved sections stay separated.
  const normalized = blocks.map((block, i) => (i < blocks.length - 1 && block[block.length - 1]?.trim() ? [...block, ""] : block));
  return [...prefix, ...normalized.flat(), ...suffix].join("\n");
}

interface Props {
  text: string;
  sections: SheetSection[];
  onChange: (text: string) => void;
}

export function SectionsPanel({ text, sections, onChange }: Props) {
  const t = useT();
  const [name, setName] = useState(t.editor.sectionNames[1]!);
  const addSection = () => {
    const clean = name.replace(/[[\]\n]/g, "").trim();
    if (!clean) return;
    const separator = text === "" || text.endsWith("\n\n") ? "" : text.endsWith("\n") ? "\n" : "\n\n";
    onChange(`${text}${separator}[${clean}]\n`);
  };
  return (
    <div className="flex flex-col gap-3">
      {sections.length === 0 ? (
        <p className="text-xs text-muted">{t.editor.noSections}</p>
      ) : (
        <ol className="flex flex-col gap-1">
          {sections.map((section, index) => (
            <li key={`${section.title}-${section.start_line}`} className="flex items-center justify-between gap-2 rounded-md bg-surface-2 px-2 py-1 text-sm">
              <span className="truncate">
                {index + 1}. {section.title}
              </span>
              <span className="flex">
                <IconButton size="sm" label={t.editor.moveUp} disabled={index === 0} onClick={() => onChange(moveSection(text, sections, index, -1))}>
                  <ArrowUp size={14} />
                </IconButton>
                <IconButton size="sm" label={t.editor.moveDown} disabled={index === sections.length - 1} onClick={() => onChange(moveSection(text, sections, index, 1))}>
                  <ArrowDown size={14} />
                </IconButton>
              </span>
            </li>
          ))}
        </ol>
      )}
      <div className="flex gap-2">
        <input
          list="section-names"
          aria-label={t.editor.sectionName}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="h-8 min-w-0 flex-1 rounded-md border border-border bg-surface px-2 text-sm"
        />
        <datalist id="section-names">
          {t.editor.sectionNames.map((n) => (
            <option key={n} value={n} />
          ))}
        </datalist>
        <Button size="sm" variant="secondary" onClick={addSection}>
          <Plus size={14} aria-hidden="true" /> {t.editor.addSection}
        </Button>
      </div>
    </div>
  );
}
