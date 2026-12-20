import type { Voicing } from "../../lib/types";

const STRINGS = 6;
const FRETS = 5;
const W = 120;
const H = 150;
const LEFT = 18;
const TOP = 28;
const GAP_X = (W - LEFT * 2) / (STRINGS - 1);
const GAP_Y = (H - TOP - 14) / FRETS;

/** SVG fretboard diagram for one voicing (low E string on the left). */
export function ChordDiagram({ voicing, label, size = 120 }: { voicing: Voicing; label: string; size?: number }) {
  const base = voicing.base_fret;
  const relative = (fret: number) => fret - base + 1; // 1..5 within the window
  const x = (string: number) => LEFT + string * GAP_X;
  const y = (row: number) => TOP + (row - 0.5) * GAP_Y;
  const description = `${label}: ${voicing.frets.map((f) => (f < 0 ? "x" : f)).join(" ")}`;

  const barre = voicing.barre_fret;
  const barreStrings = barre
    ? voicing.frets.map((f, i) => (f === barre ? i : -1)).filter((i) => i >= 0)
    : [];

  return (
    <svg viewBox={`0 0 ${W} ${H}`} width={size} height={(size * H) / W} role="img" aria-label={description} className="text-text">
      <title>{description}</title>
      {/* nut or base fret label */}
      {base === 1 ? (
        <rect x={LEFT - 1} y={TOP - 4} width={W - LEFT * 2 + 2} height={4} rx={1} fill="currentColor" />
      ) : (
        <text x={4} y={TOP + GAP_Y * 0.65} fontSize="10" fill="var(--muted)">
          {base}
        </text>
      )}
      {Array.from({ length: FRETS + 1 }, (_, i) => (
        <line key={`f${i}`} x1={LEFT} x2={W - LEFT} y1={TOP + i * GAP_Y} y2={TOP + i * GAP_Y} stroke="var(--border)" strokeWidth={1.2} />
      ))}
      {Array.from({ length: STRINGS }, (_, i) => (
        <line key={`s${i}`} x1={x(i)} x2={x(i)} y1={TOP} y2={TOP + FRETS * GAP_Y} stroke="var(--subtle)" strokeWidth={1} />
      ))}
      {barre && barreStrings.length > 1 && (
        <rect
          x={x(Math.min(...barreStrings)) - 6}
          y={y(relative(barre)) - 6}
          width={x(Math.max(...barreStrings)) - x(Math.min(...barreStrings)) + 12}
          height={12}
          rx={6}
          fill="var(--accent)"
          opacity={0.85}
        />
      )}
      {voicing.frets.map((fret, string) => {
        if (fret < 0)
          return (
            <text key={string} x={x(string)} y={TOP - 10} fontSize="11" textAnchor="middle" fill="var(--muted)">
              ×
            </text>
          );
        if (fret === 0)
          return <circle key={string} cx={x(string)} cy={TOP - 14} r={4} fill="none" stroke="var(--muted)" strokeWidth={1.3} />;
        const finger = voicing.fingers?.[string];
        return (
          <g key={string}>
            <circle cx={x(string)} cy={y(relative(fret))} r={7} fill="var(--accent)" />
            {finger ? (
              <text x={x(string)} y={y(relative(fret)) + 3.5} fontSize="9.5" fontWeight="600" textAnchor="middle" fill="var(--on-accent)">
                {finger}
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}
