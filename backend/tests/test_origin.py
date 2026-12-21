"""Only the proxy that knows the origin secret may reach the API; the secret never leaks."""

from __future__ import annotations

import logging

import pytest
from fastapi import Request

from app.core.config import get_settings
from app.core.ratelimit import client_ip
from tests.conftest import ApiClient

SECRET = "s3cret-origin-value-for-tests-0123456789abcdef"
PROXY = {"X-ChordCraft-Origin": SECRET}


@pytest.fixture()
def guarded_app(db_engine, monkeypatch):  # type: ignore[no-untyped-def]
    from app.core.ratelimit import limiter
    from app.main import create_app

    monkeypatch.setattr(get_settings(), "origin_secret", SECRET)
    limiter.reset()
    app = create_app(run_lifespan=False)

    add_probe(app)
    return app


def probe(request: Request) -> dict:
    """What the application can see of a request."""
    return {"headers": dict(request.headers), "ip": client_ip(request)}


def add_probe(app) -> None:  # type: ignore[no-untyped-def]
    app.add_api_route("/api/_probe", probe)
    app.router.routes.insert(0, app.router.routes.pop())  # before the frontend's catch-all route


@pytest.fixture()
def proxy(guarded_app):  # type: ignore[no-untyped-def]
    with ApiClient(guarded_app, headers=PROXY) as client:
        yield client


class TestGuard:
    @pytest.mark.parametrize("headers", [{}, {"X-ChordCraft-Origin": "wrong"}, {"X-ChordCraft-Origin": SECRET[:-1]}, {"x-chordcraft-origin": ""}])
    def test_requests_without_the_secret_get_a_bare_404(self, guarded_app, headers) -> None:  # type: ignore[no-untyped-def]
        with ApiClient(guarded_app, headers=headers) as client:
            for method, path in (("GET", "/api/health"), ("GET", "/api/songs"), ("POST", "/api/auth/login"), ("POST", "/api/worker/claim"), ("GET", "/")):
                response = client.request(method, path)
                assert response.status_code == 404 and response.text == "Not Found", (method, path)
                assert "cc_csrf" not in response.headers.get("set-cookie", "")  # nothing of the app ran

    def test_the_proxy_gets_through(self, proxy) -> None:  # type: ignore[no-untyped-def]
        assert proxy.get("/api/health").json() == {"status": "ok"}

    def test_the_secret_never_reaches_the_application_or_a_response(self, proxy, caplog) -> None:  # type: ignore[no-untyped-def]
        caplog.set_level(logging.DEBUG)
        seen = proxy.get("/api/_probe").json()
        assert "x-chordcraft-origin" not in seen["headers"]
        responses = [
            proxy.get("/api/_probe"),
            proxy.get("/api/nonexistent"),
            proxy.post("/api/auth/login", json={"bad": "body"}),  # validation error echoes the input
            proxy.post("/api/auth/login", content=b"{not json", headers={"content-type": "application/json"}),
            proxy.get("/api/songs/999999"),
        ]
        for response in responses:
            assert SECRET not in response.text and SECRET not in str(response.headers)
        assert SECRET not in caplog.text

    def test_client_ip_is_trusted_only_with_the_secret(self, guarded_app, db_engine, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        with ApiClient(guarded_app, headers={**PROXY, "X-ChordCraft-Client-IP": "203.0.113.7"}) as client:
            assert client.get("/api/_probe").json()["ip"] == "203.0.113.7"
        with ApiClient(guarded_app, headers={**PROXY, "X-ChordCraft-Client-IP": "not-an-ip; drop table"}) as client:
            assert client.get("/api/_probe").json()["ip"] == "testclient"
        # Without a configured secret (local development) the header is ignored and removed.
        from app.main import create_app

        monkeypatch.setattr(get_settings(), "origin_secret", None)
        open_app = create_app(run_lifespan=False)
        add_probe(open_app)

        with ApiClient(open_app, headers={"X-ChordCraft-Client-IP": "203.0.113.7"}) as client:
            seen = client.get("/api/_probe").json()
            assert seen["ip"] == "testclient" and "x-chordcraft-client-ip" not in seen["headers"]

    def test_rate_limits_count_each_visitor_separately(self, guarded_app) -> None:  # type: ignore[no-untyped-def]
        from app.core.ratelimit import limiter

        limiter.enabled = True
        try:
            def attempts(ip: str) -> list[int]:
                with ApiClient(guarded_app, headers={**PROXY, "X-ChordCraft-Client-IP": ip}) as client:
                    return [client.post("/api/auth/login", json={"login": "x", "password": "nu-e-buna"}).status_code for _ in range(12)]

            assert 429 in attempts("198.51.100.1")  # one visitor hammering is stopped...
            assert attempts("198.51.100.2")[0] != 429  # ...without locking out everybody else
        finally:
            limiter.enabled = False
            limiter.reset()


class TestThroughTheProxy:
    def test_login_session_and_csrf_work(self, proxy) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import arrangement_payload, register

        register(proxy)
        assert proxy.get("/api/auth/me").json()["username"] == "ana"
        created = proxy.post("/api/arrangements", json=arrangement_payload())
        assert created.status_code == 201
        forged = proxy.post("/api/arrangements", json=arrangement_payload(), headers={"X-CSRF-Token": "forged"})
        assert forged.status_code == 403 and forged.json()["error"]["code"] == "csrf_failed"

    def test_api_answers_are_never_cached(self, proxy) -> None:  # type: ignore[no-untyped-def]
        for path in ("/api/health", "/api/songs", "/api/nonexistent"):
            assert proxy.get(path).headers["cache-control"] == "no-store"

    def test_an_80_mb_upload_passes_the_guard(self, proxy, worker_tokens) -> None:  # type: ignore[no-untyped-def]
        """The guard streams bodies; the upload is refused only by the analysis rules after
        it has been read completely (no worker registered here -> 503, not 413 or 404)."""
        from tests.conftest import register

        register(proxy)
        payload = b"RIFF" + b"\0" * (80 * 1024 * 1024 - 1024)
        response = proxy.post("/api/audio/analyze", files={"file": ("mare.wav", payload, "audio/wav")}, data={"rights_confirmed": "true"})
        assert response.status_code == 503 and response.json()["error"]["code"] == "analyzer_unavailable"


class TestProduction:
    def test_production_refuses_to_start_without_a_secret(self, db_engine, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        from app.main import create_app

        monkeypatch.setattr(get_settings(), "env", "production")
        monkeypatch.setattr(get_settings(), "origin_secret", None)
        with pytest.raises(RuntimeError, match="CHORDCRAFT_ORIGIN_SECRET"):
            create_app(run_lifespan=False)

    def test_production_hides_the_api_documentation(self, db_engine, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        from app.main import create_app

        monkeypatch.setattr(get_settings(), "env", "production")
        monkeypatch.setattr(get_settings(), "origin_secret", SECRET)
        with ApiClient(create_app(run_lifespan=False), headers=PROXY) as client:
            assert client.get("/api/docs").status_code == 404 and client.get("/api/openapi.json").status_code == 404

    def test_the_worker_sends_the_secret(self, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        from app.worker_agent import client_headers

        monkeypatch.setattr(get_settings(), "origin_secret", SECRET)
        monkeypatch.setattr(get_settings(), "worker_token", "tok")
        assert client_headers(get_settings())["X-ChordCraft-Origin"] == SECRET
        monkeypatch.setattr(get_settings(), "origin_secret", None)
        assert "X-ChordCraft-Origin" not in client_headers(get_settings())
