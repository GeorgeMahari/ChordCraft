# Publish Analysis Results to the Catalog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** "Salvează" in the analysis result editor publishes the arrangement to the public Catalog. Chords are always published; lyrics only with an explicit rights confirmation, which the server enforces for every arrangement.

**Architecture:**
- The server stops refusing publication from an analysis.
- The "always confirm rights" check is replaced by a lyrics-aware check that uses the existing line classifier (`app.music.sheet.classify_line`).
- The result editor sends either a chords-only sheet or a sheet with lyrics plus `lyrics_rights_confirmed: true`.
- The manual editor shows the server's `lyrics_not_confirmed` error on its checkbox.

**Tech Stack:** FastAPI + Pydantic (backend), pytest; React 18 + TS + react-query, Vitest + Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-21-publish-analysis-to-catalog-design.md`

## Global Constraints

- Lyrics are published only with `lyrics_rights_confirmed: true`; chord-only content needs no confirmation. This applies to every arrangement, hand-written ones included.
- No automatic publishing of unsaved analyses, and no backfill of existing drafts or jobs.
- No lyrics fetched from anywhere; they come only from the user's own transcribed and edited recording.
- UI copy in Romanian; one small commit per change, pushed to `George`, no attribution lines.

## Review Focus

- A sheet with lyrics only in an `inline` line (`[Am]Ce frumos`) and no confirmation must be refused, not just plain `text` lines. Test: `test_inline_lyrics_need_confirmation` (Task 1).
- Updating a published, confirmed arrangement with new lyrics while sending `lyrics_rights_confirmed: false` must be refused. Test: `test_update_adding_lyrics_needs_confirmation` (Task 1).
- Time tags (`[00:01.00] salut`) must not hide a lyric line from the check. Covered: `classify_line` strips tags. Asserted in `test_timed_lyrics_need_confirmation` (Task 1).
- An analysis whose lyrics are all blank (no lyric lines) must not show the checkbox and must save chords-only. Test: `hides the lyrics confirmation when there are no lyrics` (Task 2).
- Ticking the box, then unticking it before saving, must send no lyrics. Covered by the unticked-path assertion order in Task 2's test (tick → untick → save).

---

### Task 1: Server: lyrics-aware publishing rule, analysis publishing allowed

**Files:**
- Modify: `backend/app/api/routes/arrangements.py` (`_check_publishable` lines 50-59; the `analysis_requires_review` block in `create_arrangement` ~117-121; the call in `update_arrangement` ~160)
- Create: helper `has_lyrics(text: str) -> bool` in `backend/app/music/sheet.py`
- Test: `backend/tests/test_api.py`, `backend/tests/test_audio.py`, `backend/tests/test_sheet_and_dictionary.py`

**Interfaces:**
- Produces: error code `lyrics_not_confirmed` (HTTP 400), message „Conținutul are versuri: confirmă că ai dreptul să le publici sau publică doar acordurile.”; `has_lyrics(text) -> bool` (true if any line classifies as `text` or `inline`).
- Removes: error codes `rights_not_confirmed` and `analysis_requires_review`.

- [ ] **Step 1: Write the failing tests**

In `test_sheet_and_dictionary.py`:
```python
def test_has_lyrics() -> None:
    assert not has_lyrics("[Strofa]\nAm   F   C   G\n\ne|--0--|\n")
    assert has_lyrics("Am F\nCe frumos e\n")
    assert has_lyrics("[Am]Ce frumos e")
    assert has_lyrics("[00:01.00] salut lume")
```
In `test_api.py`, replace `test_publish_requires_rights_confirmation` with:
```python
CHORDS_ONLY = "[Strofa]\nAm   F   C   G\n[Refren]\nC  G  Am  F\n"

def test_chords_publish_without_confirmation_lyrics_need_it(self, client) -> None:
    register(client)
    ok = client.post("/api/arrangements", json=arrangement_payload(tablature_content=CHORDS_ONLY, lyrics_rights_confirmed=False))
    assert ok.status_code == 201
    refused = client.post("/api/arrangements", json=arrangement_payload(lyrics_rights_confirmed=False))  # SHEET has "Ce frumos e"
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "lyrics_not_confirmed"
    assert client.post("/api/arrangements", json=arrangement_payload(lyrics_rights_confirmed=False, status="draft")).status_code == 201

def test_inline_lyrics_need_confirmation(self, client) -> None:
    register(client)
    r = client.post("/api/arrangements", json=arrangement_payload(tablature_content="[Am]Ce frumos [F]e", lyrics_rights_confirmed=False))
    assert r.json()["error"]["code"] == "lyrics_not_confirmed"

def test_timed_lyrics_need_confirmation(self, client) -> None:
    register(client)
    r = client.post("/api/arrangements", json=arrangement_payload(tablature_content="[00:00.00] Am\n[00:01.00] salut lume", lyrics_rights_confirmed=False))
    assert r.json()["error"]["code"] == "lyrics_not_confirmed"

def test_update_adding_lyrics_needs_confirmation(self, client) -> None:
    register(client)
    created = client.post("/api/arrangements", json=arrangement_payload(tablature_content=CHORDS_ONLY, lyrics_rights_confirmed=False)).json()
    update = {k: v for k, v in arrangement_payload().items() if k not in ("new_song", "status")}
    r = client.patch(f"/api/arrangements/{created['id']}", json={**update, "expected_version": created["version"], "lyrics_rights_confirmed": False})
    assert r.status_code == 400 and r.json()["error"]["code"] == "lyrics_not_confirmed"
```
In `test_audio.py::test_full_analysis_job_and_save_as_draft`, rename it to `test_full_analysis_job_saved_and_published`. Replace the `analysis_requires_review` assertion with: publishing (`status` "published", `tablature_content=""`, `lyrics_rights_confirmed=False`) returns 201 with `source_type == "analysis_baseline"`, and `GET /api/songs?q=Cântec de test` lists the song. Keep the draft assertions on a second save.

- [ ] **Step 2: Run them to verify they fail**

Run: `cd backend; .venv\Scripts\python -m pytest -q tests/test_api.py tests/test_audio.py tests/test_sheet_and_dictionary.py -k "lyrics or published or has_lyrics"`
Expected: FAIL (`has_lyrics` missing; codes `rights_not_confirmed` / `analysis_requires_review` returned).

- [ ] **Step 3: Implement**

- Add `has_lyrics` next to `classify_line`.
- Make `_check_publishable(status, rights, content, events)` raise `lyrics_not_confirmed` when `status == "published" and not rights and has_lyrics(content)`. Keep the `empty_arrangement` check.
- Delete the `analysis_requires_review` block.

- [ ] **Step 4: Run the whole backend suite**

Run: `cd backend; .venv\Scripts\python -m pytest -q`
Expected: all pass. Grep that nothing else expects `rights_not_confirmed`.

- [ ] **Step 5: Commit**

`git commit -m "Publish chords without a rights tick, require it only for lyrics; allow publishing analysis results"`

---

### Task 2: Result editor: "Salvează și publică" with the lyrics checkbox

**Files:**
- Modify: `frontend/src/components/analysis/ResultEditor.tsx` (save mutation ~187-220, the save form markup)
- Modify: `frontend/src/i18n/ro.ts` (`analysis` block: `saveAction`, `saved`; new keys)
- Test: `frontend/src/test/analysis.test.tsx`

**Interfaces:**
- Consumes: server rule from Task 1 (`status: "published"`, `lyrics_rights_confirmed`).
- New strings in `t.analysis`:
  - `saveAction: "Salvează și publică în Catalog"`;
  - `saved: "Publicat în Catalog."`;
  - `publishNote: "Ce salvezi apare public în Catalog, marcat „Estimare automată”. Acordurile se publică mereu; versurile doar dacă bifezi confirmarea."`;
  - `lyricsRights: "Confirm că am dreptul să public versurile (de ex. sunt ale mele sau din domeniul public)."`;
  - `lyricsOmitted: "Fără bifă, se publică doar acordurile."`.

- [ ] **Step 1: Update the existing test and add two**

In `corrects chords and lyrics and saves exactly the corrected version`:
- click `"Salvează și publică în Catalog"`;
- first tick, then untick, `"Confirm că am dreptul să public versurile (de ex. sunt ale mele sau din domeniul public)."`;
- save, and expect `saved.tablature_content` to be `"[00:00.00] A7"` (no lyric line), `saved.status === "published"` and `saved.lyrics_rights_confirmed === false`.

New `it("publishes lyrics only when the rights box is ticked")`: the same flow with the box ticked. Expect `tablature_content` to be `"[00:00.00] A7\n[00:01.00] salut, mare"` and `lyrics_rights_confirmed === true`.

New `it("hides the lyrics confirmation when there are no lyrics")`: a done job whose result has `lyrics: { lines: [] }`. Expect no checkbox, and the save payload to have `lyrics_rights_confirmed === false`.

- [ ] **Step 2: Run to verify failure**

Run: `cd frontend; npx vitest run src/test/analysis.test.tsx`
Expected: FAIL (button still "Salvează ciorna").

- [ ] **Step 3: Implement**

- Add a `lyricsRights` state (`useState(false)`). `hasLyrics` is `lines.some(l => l.text.trim())`.
- Build the saved sheet with `/api/audio/sheet` and `{ ...body, lines: hasLyrics && lyricsRights ? body.lines : [] }`.
- Send `status: "published"` and `lyrics_rights_confirmed: hasLyrics && lyricsRights`.
- Above the button, render the existing `Checkbox` component (only when `hasLyrics`), with `lyricsOmitted` as hint text while unticked, and `publishNote` as muted text.
- Keep saving the audio and the video offset as today.

- [ ] **Step 4: Run tests and typecheck**

Run: `cd frontend; npx tsc -b; npx vitest run`
Expected: all pass.

- [ ] **Step 5: Commit**

`git commit -m "Save and publish analysis results to the Catalog; include lyrics only with the rights confirmation"`

---

### Task 3: Manual editor follows the same rule

**Files:**
- Modify: `frontend/src/pages/EditorPage.tsx` (~226 client check; error handling of the save mutation; ~435 checkbox)
- Modify: `frontend/src/i18n/ro.ts` (`editor.rights`, `editor.rightsRequired`)
- Test: `frontend/src/test/components.test.tsx` (or the existing editor test file, if the editor is tested there)

**Interfaces:**
- Consumes: `lyrics_not_confirmed` from Task 1.
- Strings:
  - `editor.rights: "Confirm că am dreptul să public versurile incluse (necesar doar dacă textul are versuri)."`;
  - `editor.rightsRequired: "Textul are versuri: bifează confirmarea sau păstrează doar acordurile."`.

- [ ] **Step 1: Write the failing test**

Render the editor in create mode. Fill in a chords-only sheet and publish without ticking: the POST is sent (no client-side block).

Mock the POST to return 400 `{error:{code:"lyrics_not_confirmed"}}`. Then the text `editor.rightsRequired` appears at the checkbox.

- [ ] **Step 2: Run to verify failure**

Run: `cd frontend; npx vitest run`
Expected: FAIL (the client blocks before the POST).

- [ ] **Step 3: Implement**

- Remove the client-side `rights` requirement at line 226.
- In the save mutation's `onError`, map `ApiError.code === "lyrics_not_confirmed"` to `errors.rights = t.editor.rightsRequired`. Leave other errors as they are.

- [ ] **Step 4: Run tests**

Run: `cd frontend; npx tsc -b; npx vitest run`
Expected: all pass.

- [ ] **Step 5: Commit**

`git commit -m "Editor: ask for the rights tick only when the text has lyrics"`
