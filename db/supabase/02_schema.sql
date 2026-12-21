-- ChordCraft: full PostgreSQL schema (migrations 0001-0003 + RLS/privileges), generated with
--   CHORDCRAFT_MIGRATION_DATABASE_URL=postgresql+psycopg://offline@localhost/x python -m alembic upgrade head --sql
-- Normally you do not run this by hand: `python -m app.cli init-db` applies the same migrations
-- and records them. It is here so every schema change can be read (and run from the Supabase
-- SQL editor if needed) before anything touches the database.
-- Run AFTER 01_setup.sql, as the `postgres` user.

BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE users (
    id SERIAL NOT NULL, 
    username VARCHAR(32) NOT NULL, 
    email VARCHAR(254) NOT NULL, 
    password_hash VARCHAR(255) NOT NULL, 
    display_name VARCHAR(64), 
    bio VARCHAR(500), 
    role VARCHAR(16) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_users_role CHECK (role IN ('user', 'moderator'))
);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE UNIQUE INDEX ix_users_username ON users (username);

CREATE TABLE analysis_jobs (
    id VARCHAR(36) NOT NULL, 
    user_id INTEGER NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    stage VARCHAR(32) NOT NULL, 
    progress FLOAT NOT NULL, 
    display_filename VARCHAR(120) NOT NULL, 
    method VARCHAR(64), 
    result_json TEXT, 
    error VARCHAR(500), 
    finished_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_job_status CHECK (status IN ('queued', 'processing', 'done', 'failed')), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_analysis_jobs_user_id ON analysis_jobs (user_id);

CREATE TABLE auth_sessions (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (token_hash)
);

CREATE INDEX ix_auth_sessions_user_id ON auth_sessions (user_id);

CREATE TABLE songs (
    id SERIAL NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    artist VARCHAR(200) NOT NULL, 
    normalized_title VARCHAR(200) NOT NULL, 
    normalized_artist VARCHAR(200) NOT NULL, 
    created_by_id INTEGER, 
    is_demo BOOLEAN NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_songs_identity UNIQUE (normalized_title, normalized_artist)
);

CREATE INDEX ix_songs_normalized_artist ON songs (normalized_artist);

CREATE INDEX ix_songs_normalized_title ON songs (normalized_title);

CREATE TABLE arrangements (
    id SERIAL NOT NULL, 
    song_id INTEGER NOT NULL, 
    contributor_id INTEGER NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    arrangement_type VARCHAR(24) NOT NULL, 
    original_key VARCHAR(8), 
    tempo_bpm FLOAT, 
    tuning VARCHAR(64) NOT NULL, 
    capo_fret INTEGER NOT NULL, 
    difficulty VARCHAR(16) NOT NULL, 
    tablature_content TEXT NOT NULL, 
    lyrics_rights_confirmed BOOLEAN NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    validation_status VARCHAR(24) NOT NULL, 
    source_type VARCHAR(24) NOT NULL, 
    analysis_method VARCHAR(64), 
    analysis_version VARCHAR(32), 
    content_hash VARCHAR(64) NOT NULL, 
    chord_index TEXT NOT NULL, 
    version INTEGER NOT NULL, 
    view_count INTEGER NOT NULL, 
    is_demo BOOLEAN NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_arrangement_difficulty CHECK (difficulty IN ('beginner', 'intermediate', 'advanced')), 
    CONSTRAINT ck_arrangement_source CHECK (source_type IN ('user', 'analysis_baseline', 'analysis_model')), 
    CONSTRAINT ck_arrangement_status CHECK (status IN ('draft', 'published')), 
    CONSTRAINT ck_arrangement_validation CHECK (validation_status IN ('unreviewed', 'community_verified', 'disputed')), 
    CONSTRAINT ck_arrangement_capo CHECK (capo_fret >= 0 AND capo_fret <= 12), 
    FOREIGN KEY(contributor_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(song_id) REFERENCES songs (id) ON DELETE CASCADE, 
    CONSTRAINT uq_arrangement_duplicate UNIQUE (song_id, contributor_id, content_hash)
);

CREATE INDEX ix_arrangements_contributor_id ON arrangements (contributor_id);

CREATE INDEX ix_arrangements_song_id ON arrangements (song_id);

CREATE INDEX ix_arrangements_status_created ON arrangements (status, created_at);

CREATE TABLE media_references (
    id SERIAL NOT NULL, 
    song_id INTEGER NOT NULL, 
    provider VARCHAR(16) NOT NULL, 
    external_id VARCHAR(64) NOT NULL, 
    title VARCHAR(300), 
    channel VARCHAR(200), 
    added_by_id INTEGER, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_media_provider CHECK (provider IN ('youtube')), 
    FOREIGN KEY(added_by_id) REFERENCES users (id) ON DELETE SET NULL, 
    FOREIGN KEY(song_id) REFERENCES songs (id) ON DELETE CASCADE, 
    CONSTRAINT uq_media_song_external UNIQUE (song_id, provider, external_id)
);

CREATE INDEX ix_media_references_song_id ON media_references (song_id);

CREATE TABLE chord_events (
    id SERIAL NOT NULL, 
    arrangement_id INTEGER NOT NULL, 
    section_title VARCHAR(80), 
    chord_name VARCHAR(32) NOT NULL, 
    start_time_seconds FLOAT, 
    duration_seconds FLOAT, 
    event_order INTEGER NOT NULL, 
    confidence_score FLOAT, 
    source_type VARCHAR(24) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_chord_event_source CHECK (source_type IN ('manual', 'analysis_baseline', 'analysis_model', 'corrected')), 
    CONSTRAINT ck_chord_event_start CHECK (start_time_seconds IS NULL OR start_time_seconds >= 0), 
    FOREIGN KEY(arrangement_id) REFERENCES arrangements (id) ON DELETE CASCADE
);

CREATE INDEX ix_chord_events_arrangement_id ON chord_events (arrangement_id);

CREATE TABLE favorites (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    song_id INTEGER, 
    arrangement_id INTEGER, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_favorite_exactly_one_target CHECK ((song_id IS NULL) <> (arrangement_id IS NULL)), 
    FOREIGN KEY(arrangement_id) REFERENCES arrangements (id) ON DELETE CASCADE, 
    FOREIGN KEY(song_id) REFERENCES songs (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_favorite_arrangement UNIQUE (user_id, arrangement_id), 
    CONSTRAINT uq_favorite_song UNIQUE (user_id, song_id)
);

CREATE INDEX ix_favorites_user_id ON favorites (user_id);

CREATE TABLE proposals (
    id SERIAL NOT NULL, 
    arrangement_id INTEGER NOT NULL, 
    user_id INTEGER NOT NULL, 
    base_version INTEGER NOT NULL, 
    change_summary VARCHAR(300) NOT NULL, 
    snapshot_json TEXT NOT NULL, 
    content_hash VARCHAR(64) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    reviewed_by_id INTEGER, 
    reviewed_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_proposal_status CHECK (status IN ('pending', 'accepted', 'rejected')), 
    FOREIGN KEY(arrangement_id) REFERENCES arrangements (id) ON DELETE CASCADE, 
    FOREIGN KEY(reviewed_by_id) REFERENCES users (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_proposal_duplicate UNIQUE (arrangement_id, user_id, content_hash)
);

CREATE INDEX ix_proposals_arrangement_id ON proposals (arrangement_id);

CREATE INDEX ix_proposals_user_id ON proposals (user_id);

CREATE TABLE ratings (
    id SERIAL NOT NULL, 
    arrangement_id INTEGER NOT NULL, 
    user_id INTEGER NOT NULL, 
    value INTEGER NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_rating_value CHECK (value >= 1 AND value <= 5), 
    FOREIGN KEY(arrangement_id) REFERENCES arrangements (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_rating_user UNIQUE (arrangement_id, user_id)
);

CREATE INDEX ix_ratings_arrangement_id ON ratings (arrangement_id);

CREATE TABLE reports (
    id SERIAL NOT NULL, 
    arrangement_id INTEGER NOT NULL, 
    user_id INTEGER NOT NULL, 
    reason VARCHAR(16) NOT NULL, 
    details VARCHAR(1000), 
    status VARCHAR(16) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_report_reason CHECK (reason IN ('copyright', 'abuse', 'incorrect', 'other')), 
    CONSTRAINT ck_report_status CHECK (status IN ('open', 'resolved', 'dismissed')), 
    FOREIGN KEY(arrangement_id) REFERENCES arrangements (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_reports_arrangement_id ON reports (arrangement_id);

CREATE TABLE revisions (
    id SERIAL NOT NULL, 
    arrangement_id INTEGER NOT NULL, 
    user_id INTEGER, 
    revision_number INTEGER NOT NULL, 
    change_summary VARCHAR(300) NOT NULL, 
    snapshot_json TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(arrangement_id) REFERENCES arrangements (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_revision_number UNIQUE (arrangement_id, revision_number)
);

CREATE INDEX ix_revisions_arrangement_id ON revisions (arrangement_id);

CREATE TABLE song_sections (
    id SERIAL NOT NULL, 
    arrangement_id INTEGER NOT NULL, 
    title VARCHAR(80) NOT NULL, 
    section_order INTEGER NOT NULL, 
    start_line INTEGER NOT NULL, 
    line_count INTEGER NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(arrangement_id) REFERENCES arrangements (id) ON DELETE CASCADE
);

CREATE INDEX ix_song_sections_arrangement_id ON song_sections (arrangement_id);

CREATE TABLE corrections (
    id SERIAL NOT NULL, 
    chord_event_id INTEGER NOT NULL, 
    arrangement_id INTEGER NOT NULL, 
    user_id INTEGER NOT NULL, 
    original_chord VARCHAR(32) NOT NULL, 
    proposed_chord VARCHAR(32) NOT NULL, 
    comment VARCHAR(500), 
    review_status VARCHAR(16) NOT NULL, 
    reviewed_by_id INTEGER, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_correction_status CHECK (review_status IN ('pending', 'accepted', 'rejected')), 
    FOREIGN KEY(arrangement_id) REFERENCES arrangements (id) ON DELETE CASCADE, 
    FOREIGN KEY(chord_event_id) REFERENCES chord_events (id) ON DELETE CASCADE, 
    FOREIGN KEY(reviewed_by_id) REFERENCES users (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_corrections_arrangement_id ON corrections (arrangement_id);

CREATE INDEX ix_corrections_chord_event_id ON corrections (chord_event_id);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

ALTER TABLE analysis_jobs ADD COLUMN cache_key VARCHAR(64);

ALTER TABLE analysis_jobs ADD COLUMN options_json TEXT;

ALTER TABLE analysis_jobs ADD COLUMN audio_key VARCHAR(64);

ALTER TABLE analysis_jobs ADD COLUMN worker_id VARCHAR(64);

ALTER TABLE analysis_jobs ADD COLUMN lease_expires_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE analysis_jobs ADD COLUMN attempts INTEGER DEFAULT '0' NOT NULL;

ALTER TABLE analysis_jobs ADD COLUMN cancel_requested BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE analysis_jobs ADD COLUMN started_at TIMESTAMP WITH TIME ZONE;

CREATE INDEX ix_analysis_jobs_cache_key ON analysis_jobs (cache_key);

CREATE INDEX ix_analysis_jobs_status_created ON analysis_jobs (status, created_at);

CREATE TABLE analysis_workers (
    id VARCHAR(64) NOT NULL, 
    version VARCHAR(32), 
    capabilities_json TEXT, 
    current_job_id VARCHAR(36), 
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_auth_sessions_expires_at ON auth_sessions (expires_at);

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

-- Running upgrade 0002 -> 0003

CREATE SCHEMA IF NOT EXISTS extensions;

CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions;

CREATE INDEX IF NOT EXISTS ix_songs_normalized_title_trgm ON songs USING gin (normalized_title "extensions".gin_trgm_ops);

CREATE INDEX IF NOT EXISTS ix_songs_normalized_artist_trgm ON songs USING gin (normalized_artist "extensions".gin_trgm_ops);

CREATE INDEX IF NOT EXISTS ix_arrangements_chord_index_trgm ON arrangements USING gin (chord_index "extensions".gin_trgm_ops);

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';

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
$$;

COMMIT;

