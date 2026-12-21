-- ChordCraft on Supabase: one-time setup, run by hand in the Supabase SQL editor as `postgres`
-- BEFORE the schema (02_schema.sql / `python -m app.cli init-db`).
--
-- Two logins:
--   postgres        owns the tables; used ONLY to run migrations (CHORDCRAFT_MIGRATION_DATABASE_URL)
--   chordcraft_app  used by the running API (CHORDCRAFT_DATABASE_URL); can only read and write
--                   rows of the application tables: no DDL, no access to alembic_version
--
-- Passwords never go in files: type the generated password into the editor when running step 1,
-- then store it only in the API host's secret environment variables.

-- 1. The application's login (replace the placeholder in the editor; do not save it here).
CREATE ROLE chordcraft_app WITH LOGIN PASSWORD '<GENERATE A LONG RANDOM PASSWORD>'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;

-- Guards against runaway requests and forgotten transactions holding locks.
ALTER ROLE chordcraft_app SET statement_timeout = '15s';
ALTER ROLE chordcraft_app SET idle_in_transaction_session_timeout = '60s';

-- 2. Nobody but the owner creates objects in `public`.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- 3. Supabase grants its Data API roles (anon, authenticated) every privilege on new tables by
--    default. ChordCraft does not use the Data API, so future tables get nothing.
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM anon, authenticated;

-- 4. After the schema exists, every migration ends with the block in
--    backend/app/db/postgres_security.py (also at the end of 02_schema.sql), which:
--    - enables Row Level Security on every table;
--    - revokes all privileges of anon/authenticated on every table and sequence;
--    - grants chordcraft_app SELECT/INSERT/UPDATE/DELETE plus a policy `chordcraft_app_rows`
--      that applies to it alone.
--
-- 5. In the dashboard (Settings > API / Data API): remove `public` from the exposed schemas, or
--    disable the Data API. With step 3-4 it returns nothing anyway; this closes it twice.
--
-- Check afterwards (expected: 16 tables with RLS, 15 policies, no anon/authenticated grants):
--   SELECT count(*) FILTER (WHERE rowsecurity), count(*) FROM pg_tables WHERE schemaname = 'public';
--   SELECT count(*) FROM pg_policies WHERE policyname = 'chordcraft_app_rows';
--   SELECT grantee, count(*) FROM information_schema.role_table_grants
--    WHERE table_schema = 'public' AND grantee IN ('anon', 'authenticated') GROUP BY grantee;
