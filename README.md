# ChordCraft

A local-first, community-driven platform for guitar tablatures and chord sheets: a searchable catalog, multiple arrangements per song, correct transposition, a chord dictionary with verified fingerings, a YouTube-synchronized chord player, and audio chord estimation for recordings you have the right to process.

The UI is in Romanian, and the code is structured so other languages can be added. The project name lives in one place, [`branding.json`](branding.json), which both the backend and the frontend read.

---

## Quick start (Windows, PowerShell)

Prerequisites: **Python 3.11+**, **Node.js 20+**, and (optionally) **Git**. ffmpeg is **not** needed.

```powershell
cd "C:\Proiecte Personale\ChordCraft"

# 1. One-time setup: venv, backend + frontend deps, .env, database migrations, demo data
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -Seed

# 2. Start backend (port 8000) + frontend (port 5173); waits until both respond
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1 -Open

# 3. Stop both
powershell -ExecutionPolicy Bypass -File .\scripts\stop.ps1
```

Open **http://127.0.0.1:5173**. The API docs (OpenAPI/Swagger) are at **http://127.0.0.1:8000/api/docs**.

If your execution policy already allows local scripts, you can run `.\scripts\dev.ps1` directly.

| Script | Purpose |
|---|---|
| `scripts\setup.ps1 [-Seed] [-SkipAudio]` | Create the venv, install dependencies, create `.env`, run migrations, optionally load demo data |
| `scripts\dev.ps1 [-Open]` | Start backend and frontend in the background, check health, and print log tails if something fails |
| `scripts\stop.ps1` | Stop the processes started by `dev.ps1` or `serve.ps1` (including child processes) |
| `scripts\serve.ps1 [-Port 8000] [-SkipBuild]` | Single-process mode: build the frontend and serve it from FastAPI (closest to a packaged/desktop build) |
| `scripts\test.ps1` | Backend pytest, TypeScript strict check, and Vitest |
| `scripts\backup.ps1` | Consistent online copy of the SQLite DB into `data\backups\` |
| `scripts\reset-db.ps1 [-Seed]` | **Deletes all data** after you type `RESET` (a backup is made first) |

Logs from `dev.ps1` go to `.run\backend.log*` and `.run\frontend.log*`.

### Manual commands (equivalent)

```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m app.cli init-db        # alembic upgrade head
.\.venv\Scripts\python -m app.cli seed           # demo content (idempotent)
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
.\.venv\Scripts\python -m pytest -q

# Frontend
cd frontend
npm ci
npm run dev          # http://127.0.0.1:5173, proxies /api to :8000
npm test             # vitest
npm run typecheck
npm run build        # dist/
```

Other CLI commands: `python -m app.cli backup`, `python -m app.cli promote <username>` (grants the moderator role), and `python -m app.cli reset-db --confirm RESET`.

---

## Project structure

```
chordcraft/
├── branding.json              # app name/tagline (single source)
├── .env.example               # configuration template (copy to .env)
├── scripts/                   # PowerShell: setup, dev, stop, serve, test, backup, reset-db
├── data/                      # (git-ignored) SQLite DB, backups/, tmp/ (disposable audio)
├── backend/
│   ├── alembic/               # migrations
│   ├── app/
│   │   ├── main.py            # FastAPI factory, middleware, SPA serving
│   │   ├── cli.py             # init-db, seed, backup, reset-db, promote
│   │   ├── seed.py            # demo data (public-domain/traditional, flagged is_demo)
│   │   ├── core/              # config, security (sessions, CSRF), errors, rate limiting
│   │   ├── db/                # models, engine/session
│   │   ├── music/             # theory.py (parse/transpose), sheet.py, dictionary.py
│   │   ├── audio/             # types (stable interface), validation, baseline, registry, jobs
│   │   ├── services/          # domain logic: songs, arrangements, youtube, text
│   │   ├── schemas/           # Pydantic request/response models
│   │   └── api/routes/        # auth, songs, arrangements, chords, community, audio, system
│   └── tests/                 # pytest (temporary DBs only)
└── frontend/
    └── src/
        ├── config/  i18n/  stores/  lib/      # branding, ro messages, zustand, API client & hooks
        ├── components/ui/                     # design system: Button, Field, Card, Dialog, Toast, States
        ├── components/{layout,music,arrangement,editor,player,song}/
        ├── pages/                             # Home, Catalog, Song, Player, Editor, Dictionary, Analysis, Profile, User, Settings, Auth
        └── test/                              # Vitest + Testing Library
```

**Stack:** React 18 + TypeScript (strict) + Vite 6 + React Router 7 + Tailwind CSS 4 + TanStack Query + Zustand + Lucide · FastAPI + Pydantic 2 + SQLAlchemy 2 + Alembic + SQLite · librosa 0.10 / NumPy for audio · pytest, Vitest, Testing Library.

---

## Configuration

All settings come from environment variables or `.env` in the project root (see [`.env.example`](.env.example)):

| Variable | Default | Meaning |
|---|---|---|
| `CHORDCRAFT_ENV` | `development` | Set to `production` to hide local storage paths |
| `CHORDCRAFT_DATA_DIR` | `data` | Persistent data + `tmp/` + `backups/` |
| `CHORDCRAFT_DATABASE_URL` | SQLite in data dir | Any SQLAlchemy URL (e.g. PostgreSQL later) |
| `CHORDCRAFT_CORS_ORIGINS` | localhost:5173 | Only needed if the UI is served from another origin |
| `CHORDCRAFT_COOKIE_SECURE` | `false` | Must be `true` behind HTTPS |
| `CHORDCRAFT_SESSION_HOURS` | `336` | Session lifetime |
| `CHORDCRAFT_MAX_UPLOAD_MB` | `25` | Audio upload limit |
| `CHORDCRAFT_MAX_ANALYSIS_SECONDS` | `600` | Only the first N seconds are analyzed |
| `CHORDCRAFT_ANALYSIS_WORKERS` | `1` | Background analysis threads |
| `YOUTUBE_API_KEY` | *(empty)* | Optional, server-side only (see below) |

### YouTube Data API key (optional)

Without a key, **embedding and playback work fully**. Only video titles/channels and the `/api/youtube/search` endpoint are unavailable, and the UI says so. To enable them:

1. In Google Cloud Console, create a project and enable **YouTube Data API v3**.
2. Create an API key and restrict it to that API.
3. Put `YOUTUBE_API_KEY=...` in `.env` and restart the backend.

The key is used only by the backend and never reaches the browser bundle.

---

## Feature status (honest summary)

| Area | Status |
|---|---|
| Catalog: search by title/artist (diacritics-insensitive), by chord (enharmonic-aware: `A#` finds `Bb`), by key; filters for difficulty/type; sort by relevance/newest/popularity/title; pagination | ✅ Working |
| Songs with multiple arrangements; duplicate-song prevention (normalized title + artist) | ✅ |
| Song/arrangement page: key, tempo, tuning, capo, difficulty, sections, sheet, progression, contributor, version, validation status, rating, favorites, report, history, proposals, corrections | ✅ |
| Transposition engine (pitch classes 0–11, sharp/flat/key-aware spelling, slash chords, extensions preserved, unsupported chords left untouched and flagged); Latin (Do Re Mi) and German (H) naming | ✅ Server-side, single source of truth |
| Tablature editor: monospace, whitespace preserved exactly, `[Section]` headers, add/reorder sections, live preview, timeline editor, local draft autosave, validation, edit & propose modes | ✅ |
| Chord dictionary: 12 roots × 17 qualities, notes (spelled by degree), intervals, diagrams; **every voicing is checked automatically** against the chord tones; chords without a verified voicing show notes and say so | ✅ |
| Auth: register/login/logout, Argon2 hashing, HttpOnly session cookie, server-side sessions, CSRF double-submit, rate limits | ✅ |
| Ownership & contributions: owner-only edits with optimistic locking (no silent overwrites), full revision snapshots + restore, proposals (accept/reject; outdated proposals refused), per-chord corrections, ratings, reports, duplicate-submission protection, moderator validation API | ✅ (moderation has an API but no dedicated UI yet) |
| Profile: saved songs/arrangements, my arrangements, contribution history, JSON export; public profiles | ✅ |
| YouTube: URL parsing/validation (watch, youtu.be, embed, shorts, live, mobile), linking videos to songs, official IFrame player, metadata via Data API when configured | ✅ (live playback not verifiable in this environment; see limitations) |
| Player: current/next chords, timeline, pause stops advancing, seeks resync, clear "not synchronized" state, tap-to-sync ("Mark"/`M`), timeline editing with one revision per save, corrections for non-owners, chord diagrams, structure, tempo + metronome | ✅ |
| Audio analysis: authorized upload, content sniffing, size limit, random internal filenames, private temp storage, deletion after analysis, background jobs with progress, review/correction UI, saved as **draft** with method/version provenance | ✅ Classical baseline (see next section) |
| Settings: theme (dark/light), language readiness, notation, default tuning/capo, preferred analysis method, storage info | ✅ |

### About chord recognition

**Candidates evaluated in this environment** (Windows, Python 3.11, CPU):

- **madmom** (CNN+CRF chord recognizer, BSD): no Python 3.11 wheels; the source build failed with *"Microsoft Visual C++ 14.0 or greater is required"*. The last release is from 2018.
- **chord-extractor** (Chordino/NNLS-Chroma via Vamp, GPL): also needs a native build, and failed the same way.
- **autochord / crema**: depend on old TensorFlow/Keras versions and are unmaintained, so they were not pursued.

**What ships:** `chroma_template_hmm`, a **classical signal-processing baseline, not a trained model**. The pipeline is HPSS → CQT chromagram → cosine match against 24 major/minor triad templates plus a no-chord state → HMM/Viterbi smoothing → beat-snapped segments. It also gives a Krumhansl–Schmuckler key estimate and a librosa beat-tracker tempo. Its "confidence" is the mean cosine similarity to the chosen template, documented as **not a probability**. The UI labels every result as an approximate classical estimate, and results can only be saved as private **drafts**. Analysis provenance is decided server-side by comparing submitted events with the stored job result, so a client cannot fake "analysis" labels. Events the user edits are marked `corrected`.

**Tested:** real inference runs in the test suite and in an end-to-end check on synthesized audio, recovering C → Am → F → G with boundaries within about 0.6 s. Accuracy on real mixed recordings is **not benchmarked** and will be noticeably lower. It handles only major/minor triads, with no 7ths, sus or slash chords.

**Adding a real model later:** implement the `Analyzer` protocol in `backend/app/audio/types.py` and register it in `audio/registry.py`. Mark its `kind="model"`, and the UI and provenance handling pick it up automatically. GPU support is not required anywhere.

**YouTube and audio:** ChordCraft never downloads or extracts audio from YouTube. The official API doesn't provide audio, and doing so would violate YouTube's terms. Analysis only works on files the user uploads after confirming they have the right to process them.

---

## Security notes and production checklist

Already in place: Argon2 password hashing; opaque session tokens stored only as SHA-256 hashes; an HttpOnly, SameSite=Lax cookie (`Secure` via config); CSRF double-submit on every unsafe `/api` request; strict Pydantic input models (`extra="forbid"` against mass assignment); backend authorization checks everywhere; parameterized queries only (LIKE input escaped); request-size limits; in-memory rate limits on login/register/uploads/contributions; consistent error bodies without stack traces; upload sniffing, random file names and path-traversal guard; uploads deleted after analysis; secrets only in `.env` (git-ignored).

Before deploying publicly:

- [ ] Serve over HTTPS and set `CHORDCRAFT_COOKIE_SECURE=true` and `CHORDCRAFT_ENV=production`.
- [ ] Use PostgreSQL (`CHORDCRAFT_DATABASE_URL`) with regular backups.
- [ ] Replace the in-memory rate limiter with a shared store (e.g. Redis) when running multiple workers.
- [ ] Restrict `CHORDCRAFT_CORS_ORIGINS` to your domain (or serve UI and API from the same origin via `serve.ps1`).
- [ ] Put a reverse proxy in front (request-size limits, timeouts, security headers, CSP).
- [ ] Add email verification and password reset, which are not implemented yet.
- [ ] Build a moderation UI and a copyright takedown process (`python -m app.cli promote <user>` and the `/api/reports` endpoints exist).
- [ ] Review YouTube API quota and policy compliance if you enable the key.

## Data, backups and reset

- Everything persistent lives in `data\` (configurable). `data\tmp\` holds only disposable analysis uploads, which are cleared at startup. User data is never deleted on startup.
- Backup: `scripts\backup.ps1`, which uses SQLite's online backup API and is safe while running.
- Restore: stop the app, then copy a file from `data\backups\` over `data\chordcraft.db`.
- Personal export: Profile → "Exportă datele mele (JSON)".
- Reset: `scripts\reset-db.ps1` (you must type `RESET`; it makes a backup first).

## Tests

`scripts\test.ps1` runs everything. Results at the time of writing:

- **Backend:** 336 passed. Covers music theory (positive/negative/octave shifts, flats/sharps, minor/7th/sus/slash, invalid and unsupported chords), sheet parsing and whitespace preservation, validity of every dictionary voicing, auth/CSRF/rate limits, authorization, search and pagination, validation, revisions/proposals/corrections/conflicts, uploads, real baseline inference, YouTube parsing and missing-key fallback, and Alembic migrations matching the models.
- **Frontend:** 22 passed, plus strict `tsc`. Covers navigation, protected-route redirect, catalog search, empty/error states, transpose control, auth-dependent actions, editor validation, server errors and whitespace preservation, the API client/CSRF, and sync logic.

## Troubleshooting

- **"Portul 8000/5173 este deja folosit"**: run `scripts\stop.ps1`, or close the other program using the port.
- **Scripts blocked by execution policy**: use `powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1`.
- **Analysis says unavailable**: run `backend\.venv\Scripts\python -m pip install -r backend\requirements-audio.txt`.
- **MP3 not decoded**: `soundfile` bundles libsndfile ≥ 1.1 with MP3 support. If it still fails, convert to WAV or FLAC. M4A/AAC needs ffmpeg and is not accepted.
- **YouTube player doesn't load**: it needs internet access to `youtube.com`. Some videos disallow embedding; the player shows a message.
- **"Token CSRF lipsă"**: reload the page (the CSRF cookie is issued on the first request).

## Known limitations

- YouTube playback sync was implemented against the official IFrame API and unit-tested (active-chord logic). In this headless environment the embed didn't finish loading, so live playback should be checked in a normal browser.
- Chord recognition is a classical baseline, triads only. No pretrained model could be installed without MSVC Build Tools.
- The editor is text-based. The design leaves room for a visual fretboard editor, but none exists yet.
- There is no email verification, password reset, moderation UI, or i18n catalog other than Romanian.
- The rate limiter and job runner are single-process (fine for local use).

## Suggested next steps

1. Integrate a pretrained recognizer (e.g. madmom after installing MSVC Build Tools, or an ONNX chord model) behind the `Analyzer` interface, and benchmark it against labeled data.
2. Add a moderation dashboard (reports, validation status, proposals queue).
3. Add a visual fretboard/tab editor and inline diff view for proposals and revisions.
4. Add an English message catalog and a locale switch.
5. Package as a desktop app (Tauri) using the single-process `serve` mode.
6. Move to PostgreSQL plus a shared rate limiter for public deployment.
