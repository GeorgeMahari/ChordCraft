"""Test fixtures: every test gets a fresh empty database and a temporary data directory.

Tests never touch the real database in data/. By default each test gets its own SQLite file;
with CHORDCRAFT_TEST_DATABASE_URL set to a disposable PostgreSQL database, the same tests run
on PostgreSQL (all its tables are dropped and recreated for every test).
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

_TMP_ROOT = Path(tempfile.mkdtemp(prefix="chordcraft-tests-"))
os.environ["CHORDCRAFT_DATA_DIR"] = str(_TMP_ROOT / "data")
os.environ["CHORDCRAFT_DATABASE_URL"] = f"sqlite:///{(_TMP_ROOT / 'unused.db').as_posix()}"
os.environ["YOUTUBE_API_KEY"] = ""
os.environ["CHORDCRAFT_ENV"] = "test"
TEST_DATABASE_URL = os.environ.get("CHORDCRAFT_TEST_DATABASE_URL")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings, normalize_database_url  # noqa: E402
from app.core.ratelimit import limiter  # noqa: E402
from app.core.security import CSRF_COOKIE  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.db.session import build_engine, configure_engine, session_factory  # noqa: E402

get_settings.cache_clear()


class ApiClient(TestClient):
    """TestClient that echoes the CSRF cookie in the header, like the frontend does."""

    def request(self, method, url, **kwargs):  # type: ignore[no-untyped-def, override]
        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            if CSRF_COOKIE not in self.cookies:
                super().request("GET", "/api/health")
            headers = dict(kwargs.pop("headers", None) or {})
            headers.setdefault("X-CSRF-Token", self.cookies.get(CSRF_COOKIE, ""))
            kwargs["headers"] = headers
        return super().request(method, url, **kwargs)


@pytest.fixture(autouse=True)
def no_youtube_network(monkeypatch):  # type: ignore[no-untyped-def]
    """Tests never contact YouTube."""
    from app.api.routes import songs, system
    from app.services.youtube import YouTubeApiError

    def offline(_video_id: str) -> None:
        raise YouTubeApiError("offline")

    monkeypatch.setattr(songs, "fetch_oembed", offline)
    monkeypatch.setattr(system, "fetch_oembed", offline)


@pytest.fixture(autouse=True)
def empty_audio_store():  # type: ignore[no-untyped-def]
    """Uploaded audio left by one test must not be seen by the next."""
    import shutil

    shutil.rmtree(get_settings().audio_store_dir, ignore_errors=True)
    yield


@pytest.fixture()
def db_engine(tmp_path: Path):  # type: ignore[no-untyped-def]
    if TEST_DATABASE_URL:
        engine = build_engine(normalize_database_url(TEST_DATABASE_URL))
        Base.metadata.drop_all(engine)
    else:
        engine = build_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(engine)
    configure_engine(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db(db_engine):  # type: ignore[no-untyped-def]
    with session_factory()() as session:
        yield session


@pytest.fixture()
def app(db_engine):  # type: ignore[no-untyped-def]
    from app.main import create_app

    limiter.reset()
    limiter.enabled = False
    yield create_app(run_lifespan=False)
    limiter.enabled = True


def _client(app) -> ApiClient:  # type: ignore[no-untyped-def]
    return ApiClient(app)


@pytest.fixture()
def client(app) -> Iterator[ApiClient]:  # type: ignore[no-untyped-def]
    with _client(app) as c:
        yield c


@pytest.fixture()
def make_client(app):  # type: ignore[no-untyped-def]
    clients: list[ApiClient] = []

    def factory() -> ApiClient:
        c = _client(app)
        clients.append(c)
        return c

    yield factory
    for c in clients:
        c.close()


WORKER_TOKEN = "test-worker-token"


@pytest.fixture()
def worker_tokens(monkeypatch):  # type: ignore[no-untyped-def]
    """Two configured analysis workers, "pc" and "server"."""
    import hashlib

    hashes = ",".join(f"{name}:{hashlib.sha256(f'{WORKER_TOKEN}-{name}'.encode()).hexdigest()}" for name in ("pc", "server"))
    monkeypatch.setattr(get_settings(), "worker_token_hashes", hashes)


def make_worker_client(app, name: str = "pc") -> ApiClient:  # type: ignore[no-untyped-def]
    return ApiClient(app, headers={"Authorization": f"Bearer {WORKER_TOKEN}-{name}"})


@pytest.fixture()
def agent(app, worker_tokens):  # type: ignore[no-untyped-def]
    """A registered analysis worker that processes jobs when told to (agent.process_one())."""
    from app.worker_agent import Agent

    with make_worker_client(app) as worker_client:
        worker = Agent(worker_client, poll_seconds=0.05)
        worker.register()
        yield worker
        worker.stop()


def register(client: ApiClient, username: str = "ana", password: str = "parola123") -> dict:
    response = client.post("/api/auth/register", json={"username": username, "email": f"{username}@example.com", "password": password})
    assert response.status_code == 201, response.text
    return response.json()


SHEET = "[Strofa]\nAm   F   C   G\nCe frumos e\n[Refren]\nC  G  Am  F\n"


def arrangement_payload(**overrides) -> dict:  # type: ignore[no-untyped-def]
    payload = {
        "new_song": {"title": "Cântec de test", "artist": "Artist Test"},
        "title": "Acorduri de bază",
        "arrangement_type": "chords",
        "original_key": "Am",
        "difficulty": "beginner",
        "tablature_content": SHEET,
        "chord_events": [{"chord_name": "Am"}, {"chord_name": "F"}, {"chord_name": "C"}, {"chord_name": "G"}],
        "status": "published",
        "lyrics_rights_confirmed": True,
    }
    payload.update(overrides)
    return payload
