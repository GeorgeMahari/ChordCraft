# ChordCraft

A local-first, community-driven platform for guitar tablatures and chord sheets: a searchable catalog, multiple arrangements per song, correct transposition, a chord dictionary with verified fingerings, a YouTube-synchronized chord player, and analysis of chords, lyrics, beats and key for recordings you have the right to process.

The UI is in Romanian, and the code is structured so other languages can be added. The project name lives in one place, [`branding.json`](branding.json), which both the backend and the frontend read.

---

## Quick start (Windows, PowerShell)

Prerequisites: **Python 3.11+**, **Node.js 20+**, and (optionally) **Git**. The pretrained audio models also need **FFmpeg** on `PATH` (`winget install Gyan.FFmpeg`) and about 3 GB of disk space.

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
| `scripts\setup.ps1 [-Seed] [-SkipAudio] [-SkipModels]` | Create the venv, install dependencies, download the audio models, create `.env`, run migrations, optionally load demo data. `-SkipModels` keeps only the classical chord estimator |
| `scripts\dev.ps1 [-Open]` | Start backend and frontend in the background, check health, and print log tails if something fails |
| `scripts\stop.ps1` | Stop the processes started by `dev.ps1` or `serve.ps1` (including child processes) |
| `scripts\serve.ps1 [-Port 8000] [-NoWorker]` | Production mode for the public site: API on 127.0.0.1 plus the local worker, restarted if they stop. Needs the secrets and a migrated database |
| `scripts\setup-secrets.ps1 [-Rotate]` | Create the origin secret and worker token as Windows user variables; prints the value for Cloudflare Pages once |
| `scripts\update.ps1 [-ApplyMigrations]` | Stop, back up (`before-update`), `git pull`, install, migrate only on request, start again |
| `scripts\install-autostart.ps1 [-WhatIf]` | Register the "ChordCraft Server" (at logon) and "ChordCraft Backup" (daily 03:00) scheduled tasks; `uninstall-autostart.ps1` removes them |
| `scripts\test.ps1` | Backend pytest, TypeScript strict check, and Vitest |
| `scripts\backup.ps1` / `backup-daily.ps1` | Verified copy of the SQLite DB into `data\backups\`; the daily one also rotates (14 daily, 8 weekly), copies off-site if configured, and logs to `data\logs\backup.log` |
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

Other CLI commands: `python -m app.cli download-models`, `python -m app.cli backup`, `python -m app.cli promote <username>` (grants the moderator role), and `python -m app.cli reset-db --confirm RESET`.

---

## Project structure

```
chordcraft/
├── branding.json              # app name/tagline (single source)
├── .env.example               # configuration template (copy to .env)
├── scripts/                   # PowerShell: setup, dev, stop, serve, secrets, backup, autostart, update, test, reset-db
├── data/                      # (git-ignored) SQLite DB, backups/, models/, tmp/ (disposable audio)
├── backend/
│   ├── alembic/               # migrations
│   ├── app/
│   │   ├── main.py            # FastAPI factory, middleware, SPA serving
│   │   ├── cli.py             # init-db, seed, backup, reset-db, promote
│   │   ├── seed.py            # demo data (public-domain/traditional, flagged is_demo)
│   │   ├── core/              # config, security (sessions, CSRF), errors, rate limiting
│   │   ├── db/                # models, engine/session
│   │   ├── music/             # theory.py (parse/transpose), sheet.py, dictionary.py
│   │   ├── audio/             # analysis pipeline, see docs/AUDIO_ENGINE.md
│   │   ├── services/          # domain logic: songs, arrangements, youtube, text
│   │   ├── schemas/           # Pydantic request/response models
│   │   └── api/routes/        # auth, songs, arrangements, chords, community, audio, system
│   └── tests/                 # pytest (temporary DBs only)
└── frontend/
    ├── edge/proxy.ts                          # Cloudflare Pages proxy /api -> this PC (adds the origin secret)
    ├── functions/api/[[path]].ts              # Pages function entry for /api/*
    ├── public/_headers                        # CSP, HSTS and caching for the static site
    └── src/
        ├── config/  i18n/  stores/  lib/      # branding, ro messages, zustand, API client & hooks
        ├── components/ui/                     # design system: Button, Field, Card, Dialog, Toast, States
        ├── components/{layout,music,arrangement,analysis,editor,player,song}/
        ├── pages/                             # Home, Catalog, Song, Player, Editor, Dictionary, Analysis, Profile, User, Settings, Auth
        └── test/                              # Vitest + Testing Library
```

**Stack:** React 18 + TypeScript (strict) + Vite 6 + React Router 7 + Tailwind CSS 4 + TanStack Query + Zustand + Lucide · FastAPI + Pydantic 2 + SQLAlchemy 2 + Alembic + SQLite · PyTorch, lv-chordia, BTC, Demucs, beat_this and faster-whisper for audio · pytest, Vitest, Testing Library.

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
| `CHORDCRAFT_MAX_UPLOAD_MB` | `80` | Audio upload limit |
| `CHORDCRAFT_MODELS_DIR` | `models` in data dir | Pretrained models |
| `CHORDCRAFT_MAX_ANALYSIS_SECONDS` | `600` | Only the first N seconds are analyzed |
| `CHORDCRAFT_ANALYSIS_WORKERS` | `1` | Analyses running at the same time (about 1.5 GB RAM each) |
| `YOUTUBE_API_KEY` | *(empty)* | Optional, server-side only (see below) |

### YouTube Data API key (optional)

Without a key, embedding, playback and video titles work (titles come from YouTube's public oEmbed endpoint). Only the `/api/youtube/search` endpoint needs a key. To enable it:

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
| YouTube: URL parsing/validation (watch, youtu.be, embed, shorts, live, mobile), linking videos to songs, official IFrame player, title and channel | ✅ |
| Player: current/next chords, timeline, pause stops advancing, seeks resync, clear "not synchronized" state, tap-to-sync ("Mark"/`M`), timeline editing with one revision per save, corrections for non-owners, chord diagrams, structure, tempo + metronome; synced chords above lyrics with auto-scroll; playback from YouTube or a local file | ✅ |
| Audio analysis: authorized upload, content sniffing, size limit, random internal filenames, private temp storage, deletion after analysis, cancellable background jobs with real progress, reuse of identical analyses, chord/lyric/timing editor, saved as **draft** with method/version provenance | ✅ Estimates; see measured accuracy below |
| Settings: theme (dark/light), language readiness, notation, default tuning/capo, preferred analysis method, storage info | ✅ |

### Audio analysis

Upload a recording you have the right to process (MP3, WAV, FLAC, M4A, OGG and other formats FFmpeg reads). ChordCraft returns timed chords, lyrics transcribed from the recording, beats, tempo and key. You can correct chords, lyrics and timings while listening, transpose, and save the result as a private draft.

Architecture, measured accuracy, limitations and licences: [`docs/AUDIO_ENGINE.md`](docs/AUDIO_ENGINE.md).

Analyses run on a separate **analysis worker** (`python -m app.worker_agent`), not in the API. Uploads wait in a queue that survives restarts, and a worker that disappears has its job requeued. `scripts/dev.ps1` starts a local worker automatically.

### Public site (free)

The site can go public at no cost. Cloudflare Pages serves the frontend, and a Pages function forwards `/api` through Tailscale Funnel to this PC. The PC runs the API, SQLite and the worker (`scripts/serve.ps1`). The API answers only requests that carry the proxy's secret. Backups are daily, verified and rotated. Setup, limits, security, backups and updates: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md). PostgreSQL/Supabase support is kept there as an inactive option.

**YouTube and audio:** ChordCraft never downloads or extracts audio from YouTube, whose official API does not provide it. A linked video plays in sync with the chords, and the analysis uses the file you upload.

---

## Security notes and production checklist

Already in place: Argon2 password hashing; opaque session tokens stored only as SHA-256 hashes; an HttpOnly, SameSite=Lax cookie (`Secure` via config); CSRF double-submit on every unsafe `/api` request; strict Pydantic input models (`extra="forbid"` against mass assignment); backend authorization checks everywhere; parameterized queries only (LIKE input escaped); request-size limits; in-memory rate limits on login/register/uploads/contributions; consistent error bodies without stack traces; upload sniffing, random file names and path-traversal guard; uploads deleted after analysis; secrets only in environment variables or `.env` (git-ignored); analysis workers authenticated by hashed bearer tokens. For the public site there is also an origin secret: requests without it get a bare 404. The visitor's IP is trusted only from the proxy, API answers are `no-store`, the API docs are off in production, and the static site has a CSP and HSTS (`frontend/public/_headers`). On PostgreSQL there is RLS on every table and a least-privilege application role.

Before deploying publicly:

- [x] HTTPS, `Secure` cookies, production mode, same origin, security headers: `scripts/serve.ps1` + Cloudflare Pages (see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)).
- [x] Daily verified backups with rotation and an optional off-site copy (`scripts/backup-daily.ps1`).
- [ ] Configure the free services and the secrets ([`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md), "Manual setup").
- [ ] Replace the in-memory rate limiter with a shared store (e.g. Redis) if more than one API process is ever run.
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

- **Backend:** 377 passed, plus 2 with the real models (`pytest -m models`). Covers music theory (positive/negative/octave shifts, flats/sharps, minor/7th/sus/slash, invalid and unsupported chords), sheet parsing and whitespace preservation, validity of every dictionary voicing, auth/CSRF/rate limits, authorization, search and pagination, validation, revisions/proposals/corrections/conflicts, uploads, the analysis pipeline, synchronization, cancel and reuse, real baseline inference, YouTube parsing and missing-key fallback, and Alembic migrations matching the models.
- **Frontend:** 33 passed, plus strict `tsc`. Covers navigation, protected-route redirect, catalog search, empty/error states, transpose control, auth-dependent actions, editor validation, server errors and whitespace preservation, the API client/CSRF, sync logic, and the analysis page from upload to saved draft.

## Troubleshooting

- **"Portul 8000/5173 este deja folosit"**: run `scripts\stop.ps1`, or close the other program using the port.
- **Scripts blocked by execution policy**: use `powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1`.
- **Only the classical method is available**: run `backend\.venv\Scripts\python -m pip install -r backend\requirements-ml.txt` and make sure `ffmpeg -version` works in a new terminal.
- **YouTube player doesn't load**: it needs internet access to `youtube.com`. Some videos disallow embedding; the player shows a message.
- **"Token CSRF lipsă"**: reload the page (the CSRF cookie is issued on the first request).

## Known limitations

- Chords, lyrics and tempo are estimates and need review; fast chord changes are the weakest case. Details in [`docs/AUDIO_ENGINE.md`](docs/AUDIO_ENGINE.md#known-limitations).
- The editor is text-based. The design leaves room for a visual fretboard editor, but none exists yet.
- There is no email verification, password reset, moderation UI, or i18n catalog other than Romanian.
- The rate limiter is single-process (fine for one API process).

## Suggested next steps

1. Measure accuracy on more genres and on Romanian songs.
2. Add a moderation dashboard (reports, validation status, proposals queue).
3. Add a visual fretboard/tab editor and inline diff view for proposals and revisions.
4. Add an English message catalog and a locale switch.
5. Package as a desktop app (Tauri).
6. If the site must work while the PC is off: an always-on API host (appendix A of `docs/DEPLOYMENT.md`), with PostgreSQL already prepared.
