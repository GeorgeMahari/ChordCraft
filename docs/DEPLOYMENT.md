# Public deployment (free setup)

Status (2026-12-21): **code ready and tested; services not yet configured.** The owner sets up
the Cloudflare and Tailscale accounts and installs the scheduled tasks. Nothing in this
repository does that by itself.

Budget: **€0**. No subscription, card or trial is needed. The PostgreSQL/Supabase code stays in
the project as a future option (appendix B). It is not active.

## Architecture

```
 Visitor ──HTTPS──> chordcraft.pages.dev                  (Cloudflare Pages, free)
                     ├── /*      static site (frontend/dist), served by Cloudflare
                     └── /api/*  Pages function frontend/functions/api/[[path]].ts
                                   adds X-ChordCraft-Origin: <secret>
                                   │
                                   └──HTTPS──> https://chordcraft.<tailnet>.ts.net  (Tailscale Funnel, free)
                                                 │  TLS ends on the PC; no port opened on the router
                                                 └──> 127.0.0.1:8000  FastAPI + SQLite (data/chordcraft.db)
                                                        └── local analysis worker (same PC, outgoing only)
```

- **One origin for site and API** (`chordcraft.pages.dev`). The session cookie stays
  first-party (`pages.dev` is on the Public Suffix List, so the cookie belongs to this site
  only). The existing CSRF double-submit works unchanged, and there is no CORS.
- **The PC is the API, the database and the analysis worker.** If it is off, the static site
  still loads (from Cloudflare) and shows "server offline". Nothing else works until the PC is
  back: songs, login and analysis all live on the PC.
- **Why not call the Funnel address from the browser directly:** the cookie would belong to
  `ts.net`, which is a third-party cookie for the site and is blocked by browsers. The secret
  would also have to be in the browser.

## Services and their free limits (checked 2026-12-21)

| Service | Free plan | What matters here |
|---|---|---|
| Cloudflare Pages | Unlimited static requests and bandwidth; 500 builds/month; files ≤ 25 MiB | Builds from GitHub `main`. |
| Pages Functions (Workers Free) | 100 000 requests/day (shared), 10 ms CPU per request; request body ≤ 100 MB | Only `/api/*` counts. The proxy uses well under 1 ms of CPU; waiting for the PC does not count as CPU. Over the daily quota, `/api` answers an error until midnight UTC. The static site keeps working. |
| Tailscale Personal | Free, 3 users, 100 devices; Funnel included | Funnel is **beta**. Its bandwidth limits are not published. Ports 443/8443/10000 only. Personal, non-commercial use. |
| GitHub | Free repository | Source for Pages builds. |

Rejected for this setup:
- **Cloudflare Tunnel** needs a domain on Cloudflare: a paid domain, or a free one that takes
  weeks to approve. Quick tunnels get a random URL on every start.
- **ngrok Free:** 1 GB/month and an interstitial page.
- **GitHub Pages:** static only, and its terms exclude this kind of SaaS use.
- **Supabase Free:** pauses after 7 days without activity. Not needed while the PC holds
  SQLite.

## Security

| Threat | Protection |
|---|---|
| Someone finds the `*.ts.net` address (it is public and appears in certificate logs) and calls the API directly | `backend/app/core/origin.py`: every request without the exact secret (`hmac.compare_digest`) gets a bare `404 Not Found` before routing, sessions or upload handling. Nothing reveals that ChordCraft is there. |
| "Requests from 127.0.0.1 are local" | Not trusted: Funnel delivers public traffic from 127.0.0.1. There is no localhost exception; the local worker sends the secret too. |
| The secret leaks through an error, log or response | The header is removed from the request before the application sees it. Tests check bodies, headers and logs for it (`tests/test_origin.py`). The real processes were scanned too: 0 occurrences in the uvicorn, worker and backup logs. |
| Visitor forges `X-ChordCraft-*` or `X-Forwarded-For` | The proxy drops every `X-ChordCraft-*`, `CF-*` and forwarding header from the visitor before adding its own. uvicorn runs with `--no-proxy-headers`. |
| Rate limits: everyone looks like the proxy | The proxy sends the visitor's IP (`CF-Connecting-IP`) as `X-ChordCraft-Client-IP`. The API trusts it only together with a valid secret, and the limits count it per visitor (tested). |
| Preview deployments of other branches use the secret | The function answers only on `PRODUCTION_HOST`. Also set the variables for the Production environment only, and disable preview builds. |
| Login and CSRF through the proxy | Cookies pass through unchanged (several `Set-Cookie` headers stay separate), with `Secure` in production. Tested end to end against a real uvicorn: register, session, a forged or missing CSRF token gives 403. |
| Caching personal answers | API answers carry `Cache-Control: no-store` (API middleware and proxy). |
| API documentation | `/api/docs` and `/api/openapi.json` are off in production. |
| Static site | `frontend/public/_headers`: CSP (own origin, YouTube iframe/thumbnails, Google Fonts), HSTS, `frame-ancestors 'none'`, nosniff, Referrer-Policy, Permissions-Policy. |
| Local network | The API listens only on 127.0.0.1. Funnel publishes only port 8000 of this PC. |
| Secrets in Git or the frontend | Only in Windows user environment variables (PC) and the Pages secret `ORIGIN_SECRET` (encrypted). Neither is in the repository or the built site. |

Production settings (set by `scripts/serve.ps1`): `CHORDCRAFT_ENV=production`,
`CHORDCRAFT_COOKIE_SECURE=true`, `CHORDCRAFT_CORS_ORIGINS=` (empty). The API refuses to start
in production without `CHORDCRAFT_ORIGIN_SECRET`.

### Uploads up to 80 MB

The limit stays at 80 MB. Every hop streams the upload:
- Cloudflare's request body limit is 100 MB on the free plan.
- The proxy passes the request stream on as it is. A test checks that it reads at most one
  chunk ahead of the PC.
- The API spools the upload to disk.

Measured with real processes: an 80 MB upload through the proxy into uvicorn was accepted
(202) in about 2 s. The file arrived complete in the private queue. The API's peak memory
rose by about 1 MB. Over 80 MB is refused with 413.

Note on the measurement: Node's own `fetch` (undici) holds the whole upload in memory when it
forwards a stream. That affects only a Node test harness, not Cloudflare, whose runtime streams
request bodies. With a fetch that respects backpressure, the proxy held about 10 MB at peak,
the same as a plain Node pipe.

Home upload speed matters more than any limit. At 10 Mbit/s upload, sending an 80 MB file
on to the PC takes about a minute.

## Availability

| PC state | What visitors get |
|---|---|
| On, logged in, server task running | Everything. |
| Off, asleep, no network, or server stopped | The site loads; a banner says the server is off, and the page checks again every 30 s (one request each time). API calls answer `503 server_offline` within 20 s at most. |
| PC back on | The scheduled task starts the server at logon. Waiting analysis jobs continue from the queue, and nothing is lost. |

- **Power settings:** set "Sleep: Never" while plugged in (Settings > System > Power). The
  scheduled task runs only while the user is logged in; a locked screen is fine.
- Single machine: a disk failure loses everything since the last off-site backup.
- Two vendors (Cloudflare and Tailscale) must both work. Funnel is beta and could change its
  terms or limits.
- Personal, non-commercial project only: that is a condition of Tailscale's free plan.

## Backups

`python -m app.cli backup` (`backend/app/dbtools/backup.py`), run daily by
`scripts/backup-daily.ps1`:
1. A consistent copy with SQLite's online backup API, safe while the server writes. Each
   backup is one self-contained file in `data/backups/`.
2. Verified before it counts: `integrity_check`, `foreign_key_check`, and the row count of
   every table compared with the source. A bad copy is renamed `*.invalid` and the command
   fails (exit 1).
3. Rotation keeps the newest copy of each of the last 14 days and of each of the last 8 weeks.
   Labelled copies (`*-before-update.db`, `*-before-migration-*.db`, `*-before-reset.db`) are
   never deleted.
4. Off-site copy (optional) to `CHORDCRAFT_BACKUP_OFFSITE_DIR`, e.g. a OneDrive folder or a
   USB drive. The folder must already exist; it is never created, to avoid writing to the
   wrong disk. If it is missing or the copy fails, the local backup still stands and the exit
   code is **2** (Task Scheduler shows it as the last result). Tested: folder missing, a file
   in its place, disk full.
5. Log: `data/logs/backup.log`.

### Restore

1. `.\scripts\stop.ps1`. If the scheduled task is installed, first run
   `Stop-ScheduledTask -TaskName 'ChordCraft Server'`.
2. Make a copy of the current state anyway: `.\scripts\backup.ps1`.
3. Delete `data\chordcraft.db-wal` and `data\chordcraft.db-shm`, and copy the chosen backup
   over `data\chordcraft.db`.
4. Start the server again. If the backup is from an older version, `serve.ps1` lists the
   migrations to apply.

## Updates without data loss

`.\scripts\update.ps1` does the following:
1. Refuses if there are uncommitted changes.
2. Stops the server.
3. Makes a labelled, verified backup (`before-update`). If it fails, nothing changes.
4. Runs `git pull --ff-only` and installs the requirements.
5. Lists new migrations and applies them only with `-ApplyMigrations`.
6. Starts the server again.

The frontend updates itself: Cloudflare Pages builds `main` after every merge.

## Manual setup (by the owner)

1. **Secrets:** `.\scripts\setup-secrets.ps1` creates the origin secret and the worker token
   as Windows user variables. It prints the origin secret once, for Cloudflare.
2. **Database:** already migrated (2026-12-21, backup
   `data/backups/chordcraft-20261221-224925-before-migration-0002-0003.db`).
3. **Test locally:** `.\scripts\serve.ps1`. It should print "ChordCraft ruleaza (productie)".
   Stop it with `.\scripts\stop.ps1`. Development (`dev.ps1`) keeps working as before, without
   the secret.
4. **Tailscale:**
   1. Install Tailscale for Windows and sign in. Use a sign-in method whose name you do not
      mind appearing in the tailnet name.
   2. Admin console > Machines: rename this PC to `chordcraft`.
   3. Admin console > DNS: check the tailnet name (`*.ts.net`). Choose a random-looking one
      without personal information.
   4. Enable HTTPS certificates. In Access controls, allow Funnel for this machine; the
      console offers it the first time.
   5. In a terminal: `tailscale funnel --bg 127.0.0.1:8000`. Then run `tailscale funnel status`
      to note the URL (`https://chordcraft.<tailnet>.ts.net`).
   6. Check: opening that URL in a browser must show only `Not Found`.
5. **Cloudflare Pages:**
   1. Go to Workers & Pages > Create > Pages > Connect to Git, and choose the GitHub repository.
   2. Production branch: `main`. Root directory: `frontend`. Build command: `npm run build`.
      Output: `dist`.
   3. Settings > Variables and Secrets, environment **Production**:
      - `ORIGIN_URL` = the Funnel URL;
      - `PRODUCTION_HOST` = `<project>.pages.dev`;
      - `ORIGIN_SECRET` = the value from step 1, as an **encrypted secret**.
   4. Settings > Builds: disable automatic preview deployments, or limit them to no branches.
   5. Merge `George` into `main` (on request) and wait for the build. Then check the site:
      register, log in, search, player, and an analysis.
6. **Autostart** (when you decide to): `.\scripts\install-autostart.ps1`. Use `-WhatIf` first
   to see the two tasks. To remove them: `.\scripts\uninstall-autostart.ps1`.
7. **Off-site backups** (recommended):
   `[Environment]::SetEnvironmentVariable('CHORDCRAFT_BACKUP_OFFSITE_DIR', '<folder>', 'User')`.

Rotating the origin secret: run `.\scripts\setup-secrets.ps1 -Rotate`. Then update
`ORIGIN_SECRET` in Pages, redeploy (Deployments > Retry), and restart `serve.ps1`.

## Environment variables (PC, Windows user environment)

| Variable | Set by | Purpose |
|---|---|---|
| `CHORDCRAFT_ORIGIN_SECRET` | `setup-secrets.ps1` | Shared with the Pages function (`ORIGIN_SECRET`). |
| `CHORDCRAFT_WORKER_TOKEN` | `setup-secrets.ps1` | Local worker's token. |
| `CHORDCRAFT_WORKER_TOKEN_HASHES` | `setup-secrets.ps1` | `local:<sha256>`; add `name:<sha256>` for other workers. |
| `CHORDCRAFT_BACKUP_OFFSITE_DIR` | owner, optional | Off-site backup folder. |
| `CHORDCRAFT_BACKUP_KEEP_DAILY` / `_WEEKLY` | optional | 14 / 8. |

`serve.ps1` sets `CHORDCRAFT_ENV`, `CHORDCRAFT_COOKIE_SECURE`, `CHORDCRAFT_CORS_ORIGINS` and the
worker's `CHORDCRAFT_API_URL`.

## Analysis queue

| Requirement | How |
|---|---|
| Asynchronous processing | Upload returns at once (`202`, status `queued`); the worker processes in the background. |
| Job queue | The `analysis_jobs` table. Claiming is a conditional `UPDATE … WHERE status='queued'`, so two workers never get the same job. |
| Real progress | The worker relays the pipeline's stages, at most every 2 s and at least every 5 s. |
| Cancellation | A waiting job ends at once and its audio is deleted. A running job ends at once for the user; the worker learns it within 5 s and kills the analysis process. |
| Recovery after restart | The worker holds a lease on its job and renews it while working. If the worker stops, the lease expires after 90 s and the upkeep returns the job to the queue. After 3 attempts the job fails with an explanation. |
| More workers | Another PC can run `scripts\worker.ps1` with its own token (`CHORDCRAFT_API_URL` = the site, which goes through the proxy). |

## Known limits

- A worker counts as "online" for 45 s after its last contact.
- Three interruptions of the same job make it fail. The user can upload it again.
- The rate limiter is in memory, which is enough for one API process.
- The offline check costs one Pages Function request every 30 s per open tab while the PC is
  off.

---

## Appendix A: paid options (not used)

Kept for reference; none of these is active or needed.

| Option | Monthly (2026-12) | When it would make sense |
|---|---|---|
| Hetzner Cloud CX23 (API always on) + domain | ≈ €7 | The site must work while the PC is off. |
| Supabase Pro | ≈ $25 | Managed PostgreSQL with backups and no pausing. |
| A dedicated analysis server (8 GB) | ≈ €10–15 | Analyses without the PC. |
| A domain on Cloudflare + Cloudflare Tunnel | ≈ €1 (domain only) | A stable own address instead of `ts.net`, without Funnel's beta limits. |

## Appendix B: PostgreSQL / Supabase (prepared, inactive)

The code is kept and tested, but nothing uses it unless `CHORDCRAFT_DATABASE_URL` points to
PostgreSQL.

- psycopg 3 support, pool settings, and Supavisor transaction mode on port 6543.
- Migration 0003 adds `pg_trgm` indexes on PostgreSQL only.
- RLS on every table and a least-privilege role `chordcraft_app`
  (`db/supabase/01_setup.sql`, `backend/app/db/postgres_security.py`).
- Offline schema SQL: `db/supabase/02_schema.sql`.
- Data copy with verification: `python -m app.cli migrate-to-postgres --check | --execute`.
  It copies everything in one transaction, checks row counts and a SHA-256 per table, and
  never writes to the original.
- The full test suite passes on SQLite and on PostgreSQL 17 (`CHORDCRAFT_TEST_DATABASE_URL`).

Compatibility findings:
- Dates are stored as UTC.
- `VARCHAR` lengths and NUL characters are checked before copying.
- `LIKE` case behaviour matches because search uses the lowercase `normalized_*` columns.
- Sequences are reset after the copy.
