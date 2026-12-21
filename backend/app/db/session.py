"""Database engine and session management.

All database access goes through SQLAlchemy sessions created here, which keeps the
storage backend swappable: SQLite locally, PostgreSQL (Supabase) in production via
CHORDCRAFT_DATABASE_URL.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from sqlalchemy import Engine, create_engine, event, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def build_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False}, future=True)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        return engine
    return create_engine(url, future=True, **postgres_engine_options(url))


def postgres_engine_options(url: str) -> dict[str, Any]:
    """Pool settings for a remote PostgreSQL server such as Supabase.

    - pool_pre_ping: a pooled connection the network or the pooler dropped is replaced
      before use instead of failing the request.
    - pool_recycle: connections are renewed before poolers close idle ones.
    - A transaction pooler (Supabase port 6543) cannot keep prepared statements between
      transactions, so psycopg must not prepare them there.
    """
    parsed = make_url(url)
    connect_args: dict[str, Any] = {"connect_timeout": 10, "application_name": "chordcraft"}
    if parsed.port == 6543:
        connect_args["prepare_threshold"] = None
    return {"pool_pre_ping": True, "pool_recycle": 1800, "pool_size": 5, "max_overflow": 5, "pool_timeout": 15, "connect_args": connect_args}


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine, _session_factory
    if _engine is None:
        settings = get_settings()
        settings.ensure_dirs()
        _engine = build_engine(settings.sqlalchemy_url)
        _session_factory = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def configure_engine(engine: Engine) -> None:
    """Override the engine (used by tests and tooling)."""
    global _engine, _session_factory
    _engine = engine
    _session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _session_factory is not None
    return _session_factory


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session per request."""
    db = session_factory()()
    try:
        yield db
    finally:
        db.close()
