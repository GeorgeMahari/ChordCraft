"""trigram indexes for search (PostgreSQL only)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-21

Song search filters with LIKE '%text%' on the normalized title and artist, and chord search
with LIKE '% Am %' on arrangements.chord_index. A B-tree index cannot serve a pattern that
starts with a wildcard, so every search read the whole table. pg_trgm GIN indexes serve
those patterns. SQLite has no equivalent; there this migration does nothing.

On Supabase extensions live in the `extensions` schema.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_songs_normalized_title_trgm", "songs", "normalized_title"),
    ("ix_songs_normalized_artist_trgm", "songs", "normalized_artist"),
    ("ix_arrangements_chord_index_trgm", "arrangements", "chord_index"),
)


def _trgm_schema() -> str:
    if op.get_context().as_sql:
        return "extensions"
    found = op.get_bind().execute(
        sa.text("SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname = 'pg_trgm'")
    ).scalar()
    return found or "extensions"


def upgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("CREATE SCHEMA IF NOT EXISTS extensions")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions")
    schema = _trgm_schema()
    for name, table, column in INDEXES:
        op.execute(f'CREATE INDEX IF NOT EXISTS {name} ON {table} USING gin ({column} "{schema}".gin_trgm_ops)')


def downgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    for name, _table, _column in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
