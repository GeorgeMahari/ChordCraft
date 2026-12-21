"""Row Level Security and privileges for the application tables on PostgreSQL (Supabase).

Supabase publishes every table of the `public` schema through its Data API to the `anon` and
`authenticated` roles. ChordCraft does not use that API: the browser only talks to the
FastAPI backend, which checks sessions and permissions itself. So:

- every table has RLS enabled and the Supabase API roles get no privileges on it, so the Data
  API returns nothing even if it stays enabled;
- the backend connects as `chordcraft_app`, a login that can only read and write rows of the
  application tables (no DDL, no access to `alembic_version`), through a policy that applies
  to it alone;
- migrations run as the table owner (`postgres` on Supabase), a separate login used only at
  deployment.

`SECURE_TABLES_SQL` is idempotent and contains no `%` (Alembic's offline SQL output would
double it inside format() strings). Alembic runs it after every migration on PostgreSQL, so
tables added by future migrations are covered automatically. The role itself, with its
password, is created by hand once (db/supabase/01_setup.sql): passwords never go in files.
"""

from __future__ import annotations

APP_ROLE = "chordcraft_app"

SECURE_TABLES_SQL = r"""
DO $$
DECLARE
    t record;
    s record;
    api_role text;
    app_role constant text := 'chordcraft_app';
    has_app_role boolean := EXISTS (SELECT 1 FROM pg_roles WHERE rolname = app_role);
BEGIN
    IF has_app_role THEN
        EXECUTE 'GRANT USAGE ON SCHEMA public TO ' || quote_ident(app_role);
    END IF;

    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
        EXECUTE 'ALTER TABLE public.' || quote_ident(t.tablename) || ' ENABLE ROW LEVEL SECURITY';
        FOREACH api_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = api_role) THEN
                EXECUTE 'REVOKE ALL ON TABLE public.' || quote_ident(t.tablename) || ' FROM ' || quote_ident(api_role);
            END IF;
        END LOOP;
        IF has_app_role AND t.tablename <> 'alembic_version' THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.' || quote_ident(t.tablename) || ' TO ' || quote_ident(app_role);
            IF NOT EXISTS (
                SELECT 1 FROM pg_policies
                WHERE schemaname = 'public' AND tablename = t.tablename AND policyname = 'chordcraft_app_rows'
            ) THEN
                EXECUTE 'CREATE POLICY chordcraft_app_rows ON public.' || quote_ident(t.tablename)
                    || ' FOR ALL TO ' || quote_ident(app_role) || ' USING (true) WITH CHECK (true)';
            END IF;
        END IF;
    END LOOP;

    FOR s IN SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' LOOP
        FOREACH api_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = api_role) THEN
                EXECUTE 'REVOKE ALL ON SEQUENCE public.' || quote_ident(s.sequencename) || ' FROM ' || quote_ident(api_role);
            END IF;
        END LOOP;
        IF has_app_role THEN
            EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE public.' || quote_ident(s.sequencename) || ' TO ' || quote_ident(app_role);
        END IF;
    END LOOP;
END
$$
"""
