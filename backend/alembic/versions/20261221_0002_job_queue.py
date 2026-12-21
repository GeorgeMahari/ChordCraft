"""job queue for separate analysis workers

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21

- analysis_jobs becomes the queue: what to run (options_json), where the audio waits
  (audio_key), which worker holds it and until when (worker_id, lease_expires_at), how many
  times it was tried (attempts), and whether its owner asked to stop it (cancel_requested).
- cache_key moves out of result_json into its own indexed column (it was found by a text
  search over every result); existing finished jobs get it copied over.
- analysis_workers records when each worker was last seen and what it can run.
- auth_sessions.expires_at gets an index so expired sessions can be removed cheaply.
"""
from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("analysis_jobs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("cache_key", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("options_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("audio_key", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("worker_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("attempts", sa.Integer(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("cancel_requested", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_analysis_jobs_cache_key", ["cache_key"], unique=False)
        batch_op.create_index("ix_analysis_jobs_status_created", ["status", "created_at"], unique=False)

    op.create_table(
        "analysis_workers",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=True),
        sa.Column("capabilities_json", sa.Text(), nullable=True),
        sa.Column("current_job_id", sa.String(length=36), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    with op.batch_alter_table("auth_sessions", schema=None) as batch_op:
        batch_op.create_index("ix_auth_sessions_expires_at", ["expires_at"], unique=False)

    # Copy the reuse key of finished analyses into the new column. (Skipped when only printing
    # the SQL: there are no rows to read then.)
    if op.get_context().as_sql:
        return
    jobs =sa.table("analysis_jobs", sa.column("id", sa.String), sa.column("result_json", sa.Text), sa.column("cache_key", sa.String))
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, result_json FROM analysis_jobs WHERE status = 'done' AND result_json IS NOT NULL")
    ).all()
    for job_id, result_json in rows:
        try:
            key = json.loads(result_json).get("metadata", {}).get("cache_key")
        except (ValueError, AttributeError):
            continue
        if isinstance(key, str) and len(key) == 64:
            connection.execute(sa.update(jobs).where(jobs.c.id == job_id).values(cache_key=key))


def downgrade() -> None:
    with op.batch_alter_table("auth_sessions", schema=None) as batch_op:
        batch_op.drop_index("ix_auth_sessions_expires_at")
    op.drop_table("analysis_workers")
    with op.batch_alter_table("analysis_jobs", schema=None) as batch_op:
        batch_op.drop_index("ix_analysis_jobs_status_created")
        batch_op.drop_index("ix_analysis_jobs_cache_key")
        for column in ("started_at", "cancel_requested", "attempts", "lease_expires_at", "worker_id", "audio_key", "options_json", "cache_key"):
            batch_op.drop_column(column)
