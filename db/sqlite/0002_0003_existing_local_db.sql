-- ChordCraft: what migrations 0002-0003 do to the EXISTING local SQLite database
-- (data/chordcraft.db, currently at revision 0001). NOT applied yet.
--
-- Captured by running the real migration on a copy of that database (the original was not
-- touched). SQLite cannot add constrained columns in place, so analysis_jobs is rebuilt:
-- new table -> copy every row -> drop old -> rename. Other tables only gain an index.
-- Migration 0003 does nothing on SQLite (its search indexes exist only on PostgreSQL).
-- For each finished analysis the migration also copies its reuse key out of result_json into
-- the new cache_key column (one UPDATE per finished job; the current database has none).
--
-- To apply (after a backup):
--   cd backend
--   .venv\Scripts\python -m app.cli backup
--   .venv\Scripts\python -m app.cli init-db --apply

CREATE TABLE _alembic_tmp_analysis_jobs (
	id VARCHAR(36) NOT NULL, 
	user_id INTEGER NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	stage VARCHAR(32) NOT NULL, 
	progress FLOAT NOT NULL, 
	display_filename VARCHAR(120) NOT NULL, 
	method VARCHAR(64), 
	result_json TEXT, 
	error VARCHAR(500), 
	finished_at DATETIME, 
	created_at DATETIME NOT NULL, 
	cache_key VARCHAR(64), 
	options_json TEXT, 
	audio_key VARCHAR(64), 
	worker_id VARCHAR(64), 
	lease_expires_at DATETIME, 
	attempts INTEGER DEFAULT '0' NOT NULL, 
	cancel_requested BOOLEAN DEFAULT (0) NOT NULL, 
	started_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_job_status CHECK (status IN ('queued', 'processing', 'done', 'failed')), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

INSERT INTO _alembic_tmp_analysis_jobs (id, user_id, status, stage, progress, display_filename, method, result_json, error, finished_at, created_at) SELECT analysis_jobs.id, analysis_jobs.user_id, analysis_jobs.status, analysis_jobs.stage, analysis_jobs.progress, analysis_jobs.display_filename, analysis_jobs.method, analysis_jobs.result_json, analysis_jobs.error, analysis_jobs.finished_at, analysis_jobs.created_at 
FROM analysis_jobs;

DROP TABLE analysis_jobs;

ALTER TABLE _alembic_tmp_analysis_jobs RENAME TO analysis_jobs;

CREATE INDEX ix_analysis_jobs_user_id ON analysis_jobs (user_id);

CREATE INDEX ix_analysis_jobs_cache_key ON analysis_jobs (cache_key);

CREATE INDEX ix_analysis_jobs_status_created ON analysis_jobs (status, created_at);

CREATE TABLE analysis_workers (
	id VARCHAR(64) NOT NULL, 
	version VARCHAR(32), 
	capabilities_json TEXT, 
	current_job_id VARCHAR(36), 
	last_seen_at DATETIME NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_auth_sessions_expires_at ON auth_sessions (expires_at);

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';

