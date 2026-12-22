# Fingerstyle exercises in the chord dictionary

Date: 2026-12-22. Status: approved by the owner in conversation.

## Intent

Add guitar exercises to the chord dictionary page that genuinely improve finger dexterity.
"Genuinely" matters: use only exercises established in guitar teaching. Invent nothing.

## Approaches considered

| Approach | Trade-off | Chosen |
|---|---|---|
| Static section on the Dictionary page (content in the frontend) | Simple, no schema change, versioned with the code | **Yes** |
| Exercises stored in the database, editable by moderators | Flexible, but a migration and an admin UI for six fixed texts | No |
| A separate "Exerciții" page | Cleaner navigation, but the owner asked for them in the dictionary | No |

## Design

- A new section "Exerciții fingerstyle" on `DictionaryPage`, below the chord search and detail.
- Six exercises, easy to hard. Each has:
  - a title;
  - what it trains;
  - the tablature in standard tuning (monospace, read-only), with right-hand fingers
    (p-i-m-a) shown where relevant;
  - how to practise it;
  - a metronome start and target tempo.

  The exercises:
  1. p-i-m-a arpeggios on Am and E: right-hand finger independence.
  2. Alternating thumb bass (Travis picking) on C and G: thumb independence.
  3. String skipping: accuracy.
  4. "Spider" 1-2-3-4 chromatic exercise: left-hand strength and coordination.
  5. Arpeggios after Giuliani's right-hand studies (public domain, op. 1).
  6. Tremolo p-a-m-i: speed and evenness.
- The content lives in a typed module (`frontend/src/config/exercises.ts`), with Romanian text.
  Tablature is plain text, so it stays exact and copyable.
- Shared advice at the top of the section: start slowly, increase the tempo only once the
  exercise sounds clean, keep the hand relaxed, and stop on pain.
- Accessibility: each tab is a `<pre>` with an `aria-label` describing it. The page works
  without JavaScript-heavy widgets.

## Non-goals

- No audio playback or tab animation.
- No progress tracking.

## Left to the builder

The exact tab bars, the wording, and a test that every tab line is a valid six-string line of
equal length.
