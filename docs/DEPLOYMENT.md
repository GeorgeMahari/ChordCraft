# Public deployment plan

Status (2026-12-21): **prepared, not deployed.** The code, migrations, SQL and migration tool are
ready and tested. Nothing has been hosted, and the existing data has not been migrated.
Every step below that changes a database needs the owner's confirmation first.

## Architecture

```
 Browser ──HTTPS──> chordcraft.<domain>  (one origin: SPA + /api)
                     API server: FastAPI + built frontend, Caddy for TLS
                     │   - sessions, permissions, uploads, queue, upkeep every 30 s
                     │   - private audio store (persistent disk), audio deleted when a job ends
                     ├──TLS──> Supabase PostgreSQL (Frankfurt), as `chordcraft_app`
                     │
 Analysis worker ──HTTPS (outgoing only)──> /api/worker/*   (bearer token)
   owner's Windows PC now; any server later. Models, FFmpeg, PyTorch live only here.
```

- **One origin for site and API.** The session cookie stays first-party with `SameSite=Lax`,
  so there is no CORS and no third-party cookie that browsers block. The API already
  serves `frontend/dist`. A separate static host would need a proxy for `/api` to keep that.
- **Supabase only as PostgreSQL.** Authentication stays as it is: argon2 password hashes, an
  opaque session cookie, CSRF double-submit. The Supabase Data API gets no access (RLS +
  revoked privileges, see Security).
- **The API never analyses.** It needs neither numpy nor the models (checked: it starts and
  answers with the audio libraries blocked). What can be analysed comes from the workers'
  reports.

## Analysis queue (implemented)

| Requirement | How |
|---|---|
| Asynchronous processing | Upload returns at once (`202`, status `queued`); workers process in the background. |
| Job queue | The `analysis_jobs` table. Claiming is a conditional `UPDATE … WHERE status='queued'`, so two workers never get the same job (tested). |
| Real progress | The worker relays the pipeline's stages; at most every 2 s, at least every 5 s. |
| Cancellation | Waiting job: ends at once, audio deleted. Running job: ends at once for the user; the worker learns it within 5 s and kills the analysis process. |
| Recovery after restart | Leases: a worker renews its job while working. If it stops (PC off, network lost, crash), the lease expires (90 s), and the upkeep returns the job to the queue. After 3 attempts the job fails with an explanation. A worker that restarts returns its own jobs at once. API restarts lose nothing (database + disk). |
| Separation from the API | Workers use only `/api/worker/*` over HTTPS with a token. They have no database credentials. |
| More workers later | Run another worker with its own token. `CHORDCRAFT_ANALYSIS_WORKERS` also runs N analyses on one machine. |
| PC off for a long time | Site, login, songs, player and editor keep working (they never touch the worker). Uploads are still accepted and wait; the page says the analysis computer is off and the job starts by itself. A job nobody takes within 7 days fails with a message, and its audio is deleted. Each user can have at most 3 waiting jobs (bounded disk use). |

Measured end to end with real processes (API + worker, 2-minute recording): worker killed
mid-analysis, job back in the queue after 19 s (8 s lease in the test), finished correctly
after the worker restarted, and no audio left on either side.

## Recommended hosting and estimated cost

Prices were checked 2026-12-21 from public pricing pages and reviews. They are excluding
VAT, change often, and must be confirmed before ordering.

| Part | Choice | Monthly |
|---|---|---|
| Database | Supabase Free, Frankfurt (500 MB; pauses after 7 days of inactivity; no downloadable backups) | €0 |
| API + frontend | Hetzner Cloud CX23 (2 vCPU, 4 GB, 40 GB disk, 20 TB traffic), Germany, + IPv4 | ≈ €6 |
| TLS | Caddy (automatic Let's Encrypt) | €0 |
| Domain | `.ro` / `.com` ≈ €10–15 per year | ≈ €1 |
| Analysis worker | owner's PC (electricity only) | €0 |
| **Total** | | **≈ €7 / month** |

Options:
- **Supabase Pro** ($25/month): projects never pause, daily backups. Recommended once
  real users depend on the site. Total ≈ €30/month.
- **Fly.io** instead of Hetzner: 512 MB machine ≈ $3.7 + 10 GB volume ≈ $1.5. Cheaper, but
  512 MB is tight for 80 MB uploads, and more pieces to configure. **Render** Starter $7 +
  disk $0.25/GB.
- **Dedicated worker later:** a 4 GB VPS can run chord analysis only. Separation + lyrics
  needs about 2 GB free per analysis, so plan 8 GB (≈ €10–15/month in 2026 prices) or a GPU
  machine billed per hour.

Why Hetzner: always on (no sleeping), a real persistent disk for waiting audio, enough memory
for uploads, EU location next to Supabase Frankfurt (low database latency), and a flat price.

Free-plan safeguards: the API's upkeep queries the database every 30 s, which normally counts
as activity. Still check that the project is not paused, and keep the nightly `pg_dump`
(below), since the free plan has no downloadable backups.

## Security

- **Secrets only in environment variables** of the API host (systemd `EnvironmentFile`
  with mode 600, outside the repository) and in the Windows user environment on the worker.
  Never in Git, in `frontend/`, or in a file of the project. The frontend receives no key at all:
  it only calls its own origin.
- **Database roles** (`db/supabase/01_setup.sql`, `backend/app/db/postgres_security.py`):
  - `postgres`: owner, used only for migrations (`CHORDCRAFT_MIGRATION_DATABASE_URL`).
  - `chordcraft_app`: the API's login. It can only `SELECT/INSERT/UPDATE/DELETE` rows. It has no
    DDL and no access to `alembic_version`. It has statement and idle-transaction timeouts.
  - `anon`, `authenticated` (Supabase Data API): no privileges on any table or sequence, and
    no RLS policy applies to them. Default privileges are revoked for future tables too.
  - RLS is enabled on every table. The only policy, `chordcraft_app_rows`, applies to
    `chordcraft_app`. It is reapplied after every migration, so new tables are covered.
  - Verified on PostgreSQL 17 with Supabase-like roles: the app role is refused DDL,
    `DROP` and `alembic_version`.
- **Workers:** 256-bit random tokens. The API stores only their SHA-256 hashes and derives the
  worker's name from them. A worker can touch only the job it holds. Audio is never served to
  browsers. Failed token attempts are rate-limited.
- **Production settings:** `CHORDCRAFT_ENV=production`, `CHORDCRAFT_COOKIE_SECURE=true`,
  `CHORDCRAFT_EXPOSE_SYSTEM_INFO=false`, `CHORDCRAFT_CORS_ORIGINS=` (same origin).
  uvicorn behind Caddy needs `--proxy-headers --forwarded-allow-ips 127.0.0.1`, otherwise
  every visitor has Caddy's IP and the login rate limit would block everyone at once.

## SQLite → PostgreSQL compatibility (checked)

| Topic | Finding |
|---|---|
| Types | Only portable SQLAlchemy types; `Boolean`, `DateTime(timezone=True)`, `Text`, `Float`. |
| Dates | SQLite stores them without a time zone; they were written in UTC and are copied as UTC (`timestamptz`). |
| Text length | SQLite does not enforce `VARCHAR(n)`; the tool checks every value first. Current data: all fit. |
| NUL characters | PostgreSQL refuses them in text; checked first. Current data: none. |
| LIKE | Case-sensitive in PostgreSQL, case-insensitive in SQLite. Search compares lowercase `normalized_*` columns and canonical chord tokens, so the results are the same (tested). |
| IDs | Copied as they are; sequences are moved past the largest ID (tested: the next user gets ID 3). |
| Search speed | `LIKE '%…%'` read whole tables; PostgreSQL gets `pg_trgm` GIN indexes (migration 0003). |
| Full test suite | 395 tests pass on SQLite **and** on PostgreSQL 17 (`CHORDCRAFT_TEST_DATABASE_URL`). |

## Data migration (prepared, tested on a disposable PostgreSQL)

`python -m app.cli migrate-to-postgres --check | --execute`
(`backend/app/dbtools/migrate_to_postgres.py`):

1. Copies the SQLite file with the online backup API. The original is never opened for
   writing; checked: its hash was unchanged afterwards.
2. Brings the **copy** to the latest schema.
3. Refuses a target that is not at the same revision or that already holds data.
4. Copies every table, parents first, in **one transaction**, then reads every table back and
   compares the row count and a SHA-256 of all values in primary-key order.
5. `--check` rolls back (nothing written). `--execute` commits only if every table matches.
6. Writes a report (tables, rows, checksums; no data, no secrets) to `data/backups/`.

Dry run of the real data (159 rows in 15 tables): every table matched.

## Steps to go live (each needs the owner's go-ahead)

1. **Local database** (schema change, confirm first): `python -m app.cli backup`, then
   `python -m app.cli init-db --apply`. SQL: `db/sqlite/0002_0003_existing_local_db.sql`. The launch
   scripts no longer migrate an existing database on their own; until this step, `dev.ps1`
   stops with this message.
2. **Supabase:** create the project (region Frankfurt `eu-central-1`) → SQL editor: run
   `db/supabase/01_setup.sql`, typing a generated password for `chordcraft_app`. → Disable or
   restrict the Data API.
3. **Schema** (confirm first): with `CHORDCRAFT_MIGRATION_DATABASE_URL` = the `postgres`
   connection string of the **session pooler** (port 5432, IPv4, `?sslmode=require`), run
   `python -m app.cli init-db`. SQL: `db/supabase/02_schema.sql`.
4. **Data:** `migrate-to-postgres --check`, review the report, then `--execute` (confirm first).
5. **Server:** CX23 Ubuntu LTS, SSH keys only, firewall 22/80/443, unattended upgrades.
   Python venv with `requirements.txt` (not `requirements-ml.txt`), `npm run build`,
   systemd unit for uvicorn (`--proxy-headers`, 2 workers), Caddy for
   `chordcraft.<domain>` → `127.0.0.1:8000`, `/var/lib/chordcraft` as `CHORDCRAFT_DATA_DIR`.
6. **Worker token:** `python -m app.cli worker-token pc` → hash into the server environment,
   token into the PC's user environment → `.\scripts\worker.ps1`. Optionally a Task Scheduler
   task "at log on" to start it automatically.
7. **Backups:** nightly `pg_dump` (as `postgres`, password from the environment) on the server,
   7 days kept; weekly copy off the server.
8. **Check:** register, publish, search, player; upload while the worker is off (queued),
   start the worker (done); cancel; restart the API during a job (job continues).

## Environment variables

API server:

| Variable | Value |
|---|---|
| `CHORDCRAFT_ENV` | `production` |
| `CHORDCRAFT_DATABASE_URL` | Supabase session pooler, user `chordcraft_app.<project-ref>`, `sslmode=require` |
| `CHORDCRAFT_MIGRATION_DATABASE_URL` | same, user `postgres.<project-ref>` (only while migrating) |
| `CHORDCRAFT_DATA_DIR` | `/var/lib/chordcraft` (audio queue + backups; persistent) |
| `CHORDCRAFT_COOKIE_SECURE` | `true` |
| `CHORDCRAFT_CORS_ORIGINS` | empty (same origin) |
| `CHORDCRAFT_EXPOSE_SYSTEM_INFO` | `false` |
| `CHORDCRAFT_WORKER_TOKEN_HASHES` | `pc:<sha256>[,server2:<sha256>]` |
| `CHORDCRAFT_JOB_LEASE_SECONDS` / `_MAX_ATTEMPTS` / `QUEUE_TTL_HOURS` / `MAX_PENDING_JOBS_PER_USER` | 90 / 3 / 168 / 3 |
| `YOUTUBE_API_KEY` | optional |

Worker: `CHORDCRAFT_API_URL` (https), `CHORDCRAFT_WORKER_TOKEN`, optionally
`CHORDCRAFT_ANALYSIS_WORKERS`, `CHORDCRAFT_MODELS_DIR`.

## Known limits

- A worker counts as "online" for 45 s after its last contact, so for up to 45 s after the PC
  goes off the page may still say it is connected. The job itself is requeued when its lease
  expires (90 s) plus at most one upkeep cycle (30 s).
- Three interruptions of the same job (e.g. the PC turned off three times during it) make it
  fail. The user can upload it again.
- The waiting audio lives on the API server's disk. A second API server would need shared
  storage. `app/audio/store.py` is the place to add S3-compatible storage.
- The rate limiter is in memory (per API process), which is enough for one server.
