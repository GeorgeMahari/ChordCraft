# Publish analysis results to the Catalog

Date: 2026-12-21. Status: approved by the owner, including the general rule for hand-written arrangements (2026-12-22).

## Intent

Song analyses should be kept and appear in the public Catalog. Today a finished analysis is
kept only in the owner's job list. "Save" creates a private draft, and the Catalog shows only
published arrangements, so analyses never reach it.

## Decisions (owner)

- **Public**: saved analyses appear in the Catalog for every visitor.
- **Chords always; lyrics only with confirmation.** Transcribed lyrics of commercial songs are
  copyrighted, so they are published only when the user ticks "Confirm că am dreptul să
  public versurile".
- **When**: on "Salvează" in the result editor, after the user has checked the title and artist
  and corrected the chords. Unsaved analyses stay private in "Analize recente".

## Approaches considered

| Approach | Trade-off | Chosen |
|---|---|---|
| A. Publish on Save, with a lyrics tick box | One click more, but the title/artist are checked and the chords reviewed; clean Catalog | **Yes** |
| B. Publish automatically when the job finishes | No action needed, but titles come from file names, duplicates, unreviewed chords | No |
| C. Private "Analizele mele" section only | No copyright exposure, but not public | No (owner wants public) |

## Design

Backend (`app/api/routes/arrangements.py`):
- Drop the `analysis_requires_review` refusal. The result editor is now the review step.
- Publishing rule. Without `lyrics_rights_confirmed`, a published arrangement may contain only
  chord lines, section headers, tab lines and blank lines (`app.music.sheet.classify_line`).
  Any `text` or `inline` line (lyrics) needs the confirmation. The error is
  `lyrics_not_confirmed`, and the check applies to create and update alike. This replaces
  today's "always confirm" rule, so chord-only arrangements written by hand can also be
  published without the tick.
- Duplicates are handled already: `create_song(..., reuse_existing=True)` attaches the new
  arrangement to an existing song with the same normalized title and artist.

Frontend (`components/analysis/ResultEditor.tsx`):
- "Salvează" becomes "Salvează și publică în Catalog".
- A checkbox "Confirm că am dreptul să public versurile" is shown only when there are lyric
  lines. Unticked: the sheet is built with `lines: []` (chords only) and
  `lyrics_rights_confirmed: false`. Ticked: lyrics included and confirmed.
- A short note says that what is saved becomes public, and how lyrics are handled.
- After saving, open the player as today. The arrangement shows the existing "Estimare
  automată" badge (`source_type` analysis_*).

Unchanged:
- Existing drafts: the owner can publish them from the editor.
- Reports (including "Drepturi de autor") and moderation.
- The "Estimare automată" badges in the cards and the player.

## Non-goals

- No automatic publishing of unsaved analyses.
- No backfill of past analyses or drafts.
- No lyrics fetched from anywhere. They come only from the user's own recording, as
  transcribed and edited.

## Left to the builder

The exact Romanian copy for the button, checkbox and note. Tests: backend rules (chords-only
publish without confirmation, lyrics refused without it, analysis publish allowed), frontend
(payload without lyrics when unticked, with lyrics when ticked).
