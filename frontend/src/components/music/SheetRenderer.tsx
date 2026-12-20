import type { SheetLine } from "../../lib/types";

interface Props {
  lines: SheetLine[];
  onChordClick?: (chord: string) => void;
  activeChord?: string | null;
}

/** Renders a server-classified sheet. Whitespace is preserved; chords are clickable. */
export function SheetRenderer({ lines, onChordClick, activeChord }: Props) {
  return (
    <div className="sheet overflow-x-auto text-[13px] leading-6 sm:text-sm" data-testid="sheet">
      {lines.map((line, index) => {
        if (line.kind === "section") {
          return (
            <div key={index} className="mt-4 mb-1 font-sans text-xs font-semibold uppercase tracking-wider text-accent-strong first:mt-0">
              {line.text.trim().replace(/^\[|\]$/g, "")}
            </div>
          );
        }
        if (line.kind === "blank") return <div key={index}>{" "}</div>;
        const lineClass = line.kind === "tab" ? "text-muted" : line.kind === "chord" ? "font-semibold" : "";
        return (
          <div key={index} className={lineClass}>
            {line.segments.map((segment, i) =>
              segment.chord ? (
                <button
                  key={i}
                  type="button"
                  onClick={() => onChordClick?.(segment.value ?? segment.text)}
                  className={`rounded px-0 font-semibold text-chord hover:underline ${activeChord === (segment.value ?? segment.text) ? "bg-accent-soft" : ""}`}
                >
                  {line.kind === "inline" ? `[${segment.text}]` : segment.text}
                </button>
              ) : (
                <span key={i}>{segment.text}</span>
              ),
            )}
          </div>
        );
      })}
    </div>
  );
}
