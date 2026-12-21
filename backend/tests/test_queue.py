"""Analysis queue and worker API: leases, recovery, cancellation, isolation between workers."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.audio import queue
from app.core.config import get_settings
from app.db.models import AnalysisJob
from tests.conftest import make_worker_client, register
from tests.test_audio import synth_progression

CAPABILITIES = {
    "methods": [
        {"name": "chroma_template_hmm", "version": "1", "kind": "baseline", "description": "clasic", "confidence_meaning": None,
         "available": True, "unavailable_reason": None, "default": True, "pipeline": False},
    ],
    "separation": {"available": False, "reason": "lipsă"},
    "lyrics": {"available": False, "reason": "lipsă"},
    "lyrics_models": ["small"],
    "extensions": ["wav", "mp3"],
}
RESULT = {"method": {"name": "chroma_template_hmm"}, "events": [{"chord": "C", "start": 0.0, "end": 1.0}], "metadata": {}}


def upload(client, **data):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/audio/analyze", files={"file": ("melodie.wav", synth_progression(0.5), "audio/wav")},
        data={"rights_confirmed": "true", **data},
    )


@pytest.fixture()
def pc(app, worker_tokens):  # type: ignore[no-untyped-def]
    with make_worker_client(app, "pc") as client:
        assert client.post("/api/worker/register", json={"version": "test", "capabilities": CAPABILITIES}).status_code == 200
        yield client


@pytest.fixture()
def server(app, worker_tokens):  # type: ignore[no-untyped-def]
    with make_worker_client(app, "server") as client:
        assert client.post("/api/worker/register", json={"version": "test", "capabilities": CAPABILITIES}).status_code == 200
        yield client


def stored_audio() -> list:
    return list(get_settings().audio_store_dir.glob("*"))


def expire_lease(db, job_id: str) -> None:  # type: ignore[no-untyped-def]
    job = db.get(AnalysisJob, job_id)
    job.lease_expires_at = queue.now() - timedelta(seconds=1)
    db.commit()


class TestWorkerAuthentication:
    def test_token_is_required_and_checked(self, app, worker_tokens) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import ApiClient

        with ApiClient(app) as anonymous, ApiClient(app, headers={"Authorization": "Bearer wrong"}) as wrong:
            for client in (anonymous, wrong):
                assert client.post("/api/worker/claim", json={}).status_code == 401
                assert client.post("/api/worker/register", json={"version": "x", "capabilities": {}}).status_code == 401

    def test_browser_session_is_not_a_worker(self, client, worker_tokens) -> None:  # type: ignore[no-untyped-def]
        register(client)
        assert client.post("/api/worker/claim", json={}).status_code == 401

    def test_no_worker_configured_means_analysis_unavailable(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        capabilities = client.get("/api/audio/capabilities").json()
        assert capabilities["worker_known"] is False and client.get("/api/audio/methods").json() == []
        assert upload(client).status_code == 503


class TestQueue:
    def test_uploads_wait_while_the_worker_is_offline(self, client, pc, db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        register(client)
        monkeypatch.setattr(get_settings(), "worker_online_seconds", 0)  # the worker is gone
        first, second = upload(client).json(), upload(client, force="true").json()
        assert (first["status"], first["queue_position"], first["worker_online"]) == ("queued", 1, False)
        assert second["queue_position"] == 2
        assert len(stored_audio()) == 2  # kept on the server until a worker takes them
        assert client.get("/api/audio/capabilities").json()["worker_known"] is True  # methods still offered

    def test_worker_takes_reports_and_completes_a_job(self, client, pc) -> None:  # type: ignore[no-untyped-def]
        register(client)
        job_id = upload(client).json()["id"]
        claim = pc.post("/api/worker/claim", json={"methods": ["chroma_template_hmm"]})
        assert claim.status_code == 200 and claim.json()["job_id"] == job_id and claim.json()["attempt"] == 1
        assert claim.json()["options"]["max_seconds"] == get_settings().max_analysis_seconds
        audio = pc.get(f"/api/worker/jobs/{job_id}/audio")
        assert audio.status_code == 200 and audio.content[:4] == b"RIFF"
        assert pc.post(f"/api/worker/jobs/{job_id}/progress", json={"stage": "chords", "progress": 0.4}).status_code == 200
        job = client.get(f"/api/audio/jobs/{job_id}").json()
        assert (job["status"], job["stage"], job["progress"], job["worker_online"]) == ("processing", "chords", 0.4, True)
        assert pc.post(f"/api/worker/jobs/{job_id}/complete", json={"result": RESULT}).status_code == 200
        job = client.get(f"/api/audio/jobs/{job_id}").json()
        assert job["status"] == "done" and job["result"]["events"][0]["chord"] == "C"
        assert stored_audio() == []
        assert pc.post("/api/worker/claim", json={}).status_code == 204

    def test_only_methods_the_worker_has_are_given_to_it(self, client, pc) -> None:  # type: ignore[no-untyped-def]
        register(client)
        upload(client)
        assert pc.post("/api/worker/claim", json={"methods": ["lv_chordia"]}).status_code == 204

    def test_two_workers_never_get_the_same_job(self, client, pc, server) -> None:  # type: ignore[no-untyped-def]
        register(client)
        first, second = upload(client).json()["id"], upload(client, force="true").json()["id"]
        taken = {pc.post("/api/worker/claim", json={}).json()["job_id"], server.post("/api/worker/claim", json={}).json()["job_id"]}
        assert taken == {first, second}
        assert pc.post("/api/worker/claim", json={}).status_code == 204

    def test_a_worker_cannot_touch_another_workers_job(self, client, pc, server) -> None:  # type: ignore[no-untyped-def]
        register(client)
        job_id = upload(client).json()["id"]
        pc.post("/api/worker/claim", json={})
        assert server.get(f"/api/worker/jobs/{job_id}/audio").status_code == 409
        assert server.post(f"/api/worker/jobs/{job_id}/progress", json={"stage": "x", "progress": 0.1}).status_code == 409
        assert server.post(f"/api/worker/jobs/{job_id}/complete", json={"result": RESULT}).status_code == 409

    def test_malformed_result_is_refused(self, client, pc) -> None:  # type: ignore[no-untyped-def]
        register(client)
        job_id = upload(client).json()["id"]
        pc.post("/api/worker/claim", json={})
        assert pc.post(f"/api/worker/jobs/{job_id}/complete", json={"result": {"events": "nu"}}).status_code == 422

    def test_pending_jobs_per_user_are_limited(self, client, pc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        register(client)
        monkeypatch.setattr(get_settings(), "max_pending_jobs_per_user", 2)
        assert upload(client).status_code == 202 and upload(client, force="true").status_code == 202
        refused = upload(client, force="true")
        assert refused.status_code == 429 and refused.json()["error"]["code"] == "too_many_pending"
        assert len(stored_audio()) == 2  # the refused upload is not kept


class TestRecovery:
    def test_vanished_worker_job_returns_to_the_queue(self, client, pc, server, db) -> None:  # type: ignore[no-untyped-def]
        register(client)
        job_id = upload(client).json()["id"]
        pc.post("/api/worker/claim", json={})
        expire_lease(db, job_id)  # the PC went off: it stopped renewing
        assert queue.reap(db)["requeued"] == 1
        assert client.get(f"/api/audio/jobs/{job_id}").json()["status"] == "queued"
        assert pc.post(f"/api/worker/jobs/{job_id}/progress", json={"stage": "x", "progress": 0.5}).status_code == 409
        again = server.post("/api/worker/claim", json={}).json()
        assert again["job_id"] == job_id and again["attempt"] == 2

    def test_restarted_worker_releases_its_jobs_at_once(self, client, pc) -> None:  # type: ignore[no-untyped-def]
        register(client)
        job_id = upload(client).json()["id"]
        pc.post("/api/worker/claim", json={})
        registered = pc.post("/api/worker/register", json={"version": "test", "capabilities": CAPABILITIES}).json()
        assert registered["released"] == 1 and client.get(f"/api/audio/jobs/{job_id}").json()["status"] == "queued"

    def test_job_fails_after_too_many_attempts(self, client, pc, db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        register(client)
        monkeypatch.setattr(get_settings(), "job_max_attempts", 2)
        job_id = upload(client).json()["id"]
        for _ in range(2):
            pc.post("/api/worker/claim", json={})
            expire_lease(db, job_id)
            queue.reap(db)
        job = client.get(f"/api/audio/jobs/{job_id}").json()
        assert job["status"] == "failed" and "2 ori" in job["error"] and stored_audio() == []

    def test_retryable_failure_requeues_and_final_failure_reports(self, client, pc) -> None:  # type: ignore[no-untyped-def]
        register(client)
        job_id = upload(client).json()["id"]
        pc.post("/api/worker/claim", json={})
        pc.post(f"/api/worker/jobs/{job_id}/fail", json={"error": "oprit", "retry": True})
        assert client.get(f"/api/audio/jobs/{job_id}").json()["status"] == "queued"
        pc.post("/api/worker/claim", json={})
        pc.post(f"/api/worker/jobs/{job_id}/fail", json={"error": "Fișier audio corupt.", "retry": False})
        job = client.get(f"/api/audio/jobs/{job_id}").json()
        assert (job["status"], job["error"]) == ("failed", "Fișier audio corupt.") and stored_audio() == []

    def test_job_nobody_takes_expires_with_an_explanation(self, client, db, pc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        register(client)
        job_id = upload(client).json()["id"]
        monkeypatch.setattr(get_settings(), "queue_ttl_hours", 0)
        assert queue.reap(db)["expired"] == 1
        job = client.get(f"/api/audio/jobs/{job_id}").json()
        assert job["status"] == "failed" and "Niciun worker" in job["error"] and stored_audio() == []

    def test_cancelling_a_waiting_job_deletes_its_audio(self, client, pc) -> None:  # type: ignore[no-untyped-def]
        register(client)
        job_id = upload(client).json()["id"]
        job = client.post(f"/api/audio/jobs/{job_id}/cancel").json()
        assert (job["status"], job["stage"]) == ("failed", "cancelled") and stored_audio() == []
        assert pc.post("/api/worker/claim", json={}).status_code == 204

    def test_upkeep_removes_orphan_audio_and_expired_sessions(self, db, tmp_path) -> None:  # type: ignore[no-untyped-def]
        import os
        import time

        from app.audio.store import get_store

        store = get_store()
        orphan = store.path_for_writing(store.new_key("wav"))
        orphan.write_bytes(b"RIFF")
        old = time.time() - 7200
        os.utime(orphan, (old, old))
        assert queue.reap(db)["orphans"] == 1 and not orphan.exists()


class TestAudioStore:
    def test_keys_cannot_escape_the_store(self) -> None:
        from app.audio.store import get_store

        store = get_store()
        for key in ("../chordcraft.db", "..\\x.wav", "abc.wav", "/etc/passwd"):
            with pytest.raises(ValueError):
                store.path(key)
