# Fingerstyle Exercises Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A section "Exerciții fingerstyle" on the chord dictionary page with six established exercises: tablature, what each one trains, and how and at what tempo to practise it.

**Architecture:**
- Static, typed content lives in `frontend/src/config/exercises.ts`.
- A presentational component, `frontend/src/components/music/Exercises.tsx`, renders it.
- `DictionaryPage` includes the component below the chord search and detail.
- No backend.

**Tech Stack:** React 18 + TS + Tailwind v4, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-22-fingerstyle-exercises-design.md`

## Global Constraints

- Only exercises established in guitar teaching; nothing invented. The Giuliani material is in the public domain (op. 1, 120 right-hand studies).
- Standard tuning; tablature as plain text, top line high e, six lines `e B G D A E`.
- Right-hand fingers in Spanish notation: p (thumb), i, m, a.
- Romanian copy; read `~/.claude/FRONTEND.md` before UI work and record any new pattern in §5 and §7.

## Review Focus

- Tab lines of unequal length would misalign the columns. Test: `every tab has six equal-length lines` (Task 1).
- A wrong string order (low E on top) would teach the wrong thing. Test: the first character of each line, in order, is `e B G D A E` (Task 1).
- On narrow phones a wide tab would overflow the page. Test: the `<pre>` has `overflow-x-auto`, asserted by class in Task 2.
- Screen readers would read dashes. Test: each `<pre>` has an `aria-label` naming the exercise (Task 2).
- The tempo text must not read "undefined". Test: every exercise has numeric `startBpm < targetBpm` (Task 1).

---

### Task 1: Exercise content module

**Files:**
- Create: `frontend/src/config/exercises.ts`
- Test: `frontend/src/test/unit.test.ts` (add a `describe("fingerstyle exercises")`)

**Interfaces:**
- Produces:
```ts
export interface Exercise {
  id: string;            // kebab-case, unique
  title: string;
  trains: string;        // what it improves
  tab: string;           // six lines e B G D A E, "|" bar lines, equal length
  fingers?: string;      // right-hand pattern line, e.g. "p i m a m i"
  howTo: string[];       // practice steps
  startBpm: number;
  targetBpm: number;
  source?: string;       // e.g. "M. Giuliani, op. 1 (domeniu public)"
}
export const EXERCISES: Exercise[];       // exactly 6, in the order of the spec
export const PRACTICE_TIPS: string[];     // the shared advice from the spec
```

- [ ] **Step 1: Write the failing test**

```ts
it("has the six exercises in order with valid tabs", () => {
  expect(EXERCISES.map((e) => e.id)).toEqual(["pima-arpeggio", "travis-thumb", "string-skipping", "spider", "giuliani-arpeggios", "tremolo-pami"]);
  for (const e of EXERCISES) {
    const lines = e.tab.split("\n");
    expect(lines.map((l) => l[0])).toEqual(["e", "B", "G", "D", "A", "E"]);
    expect(new Set(lines.map((l) => l.length)).size).toBe(1);
    expect(lines.every((l) => /^[eBGDAE]\|[-0-9|]+\|$/.test(l))).toBe(true);
    expect(e.startBpm).toBeLessThan(e.targetBpm);
  }
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd frontend; npx vitest run src/test/unit.test.ts`
Expected: FAIL (module missing).

- [ ] **Step 3: Write the content**

The musical content each tab must hold:
1. **p-i-m-a arpeggio.** Am: p on A string fret 0, then i on G (2), m on B (1), a on e (0). Then E: p on low E (0), with the same i/m/a shapes on G (1), B (0), e (0). Two bars, 60 → 100 BPM.
2. **Travis thumb.** C: thumb alternates A (3) and D (2), then low E (3)/D on the G chord. Fingers pluck B and e on the off-beats. 50 → 90 BPM.
3. **String skipping.** p on A or D strings, alternating i on G and a on e (skipping B), open strings. 60 → 110 BPM.
4. **Spider 1-2-3-4.** Frets 1-2-3-4 on each string from low E to high e and back, one finger per fret. Then shift up one fret. 60 → 120 BPM.
5. **Giuliani arpeggios.** C–G7 arpeggio p-i-m-a-m-i, after op. 1 no. 1-style patterns. Mark `source`. 60 → 100 BPM.
6. **Tremolo p-a-m-i.** Bass note on the A string (p), then a-m-i repeated on the open e string. 50 → 100 BPM.

`PRACTICE_TIPS`:
- start slowly with a metronome;
- raise the tempo by 4–5 BPM only when it sounds clean three times in a row;
- keep the hand relaxed;
- practise 5–10 minutes daily rather than one long session;
- stop if it hurts.

- [ ] **Step 4: Run test**

Run: `cd frontend; npx vitest run src/test/unit.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

`git commit -m "Add six fingerstyle exercises as typed content"`

---

### Task 2: Exercises section on the dictionary page

**Files:**
- Create: `frontend/src/components/music/Exercises.tsx`
- Modify: `frontend/src/pages/DictionaryPage.tsx` (render `<Exercises />` after the chord detail card)
- Modify: `frontend/src/i18n/ro.ts` (`dictionary.exercises: { title: "Exerciții fingerstyle", subtitle: "Exerciții consacrate pentru dexteritatea degetelor. Cântă-le cu metronomul.", trains: "Antrenează", howTo: "Cum exersezi", tempo: (a: number, b: number) => \`Tempo: de la ${a} la ${b} BPM\`, fingers: "Mâna dreaptă", tips: "Sfaturi" }`)
- Test: `frontend/src/test/components.test.tsx`

**Interfaces:**
- Consumes: `EXERCISES`, `PRACTICE_TIPS`, `Exercise` from Task 1.
- Produces: `export function Exercises(): JSX.Element`.

- [ ] **Step 1: Write the failing test**

```tsx
it("shows the fingerstyle exercises with accessible tabs", () => {
  renderWithProviders(<Exercises />);
  expect(screen.getByRole("heading", { name: "Exerciții fingerstyle" })).toBeInTheDocument();
  for (const e of EXERCISES) {
    expect(screen.getByRole("heading", { name: e.title })).toBeInTheDocument();
    const tab = screen.getByLabelText(`Tabulatură: ${e.title}`);
    expect(tab.tagName).toBe("PRE");
    expect(tab.className).toContain("overflow-x-auto");
  }
  expect(screen.getByText("Tempo: de la 60 la 100 BPM", { exact: false })).toBeInTheDocument();
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd frontend; npx vitest run src/test/components.test.tsx`
Expected: FAIL (component missing).

- [ ] **Step 3: Implement**

Use the existing `Card` and `SectionHeader` from `components/ui/Card`. The layout:
- a tips list;
- a grid of cards (`lg:grid-cols-2`);
- in each card: an `h3` title, the "Antrenează" line, `<pre className="overflow-x-auto font-mono text-sm" aria-label={...}>`, the right-hand fingers line, the how-to as an ordered list, the tempo, and the source in muted text.

Follow `FRONTEND.md` §1 rules (tokens, spacing, contrast).

- [ ] **Step 4: Run tests, typecheck and build**

Run: `cd frontend; npx tsc -b; npx vitest run; npm run build`
Expected: all pass.

- [ ] **Step 5: Commit, and update FRONTEND.md if a new pattern was used**

`git commit -m "Show fingerstyle exercises on the chord dictionary page"`
