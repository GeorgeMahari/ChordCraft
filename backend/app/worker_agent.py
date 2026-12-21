"""Analysis worker: `python -m app.worker_agent`.

Runs on any machine with the models installed (for now the owner's Windows PC; later a
dedicated or cloud server, unchanged). It only makes outgoing HTTPS requests to the API, so it
works behind a home router, and it never sees database credentials.

    CHORDCRAFT_API_URL        the API, e.g. https://chordcraft.example.com
    CHORDCRAFT_WORKER_TOKEN   this worker's secret token (the API knows only its hash)
    CHORDCRAFT_ANALYSIS_WORKERS  analyses run at the same time on this machine (default 1)

Loop: register (report what this machine can run) -> claim the next job -> download its
audio -> analyse it in a child process while reporting progress, which also renews the job's
lease -> send the result. If the API says the job is no longer ours (cancelled by its owner,
or given to another worker after our lease expired), the analysis is stopped at once.

If the machine goes off or loses the network, the API notices when the lease expires and
puts the job back in the queue. When the API is unreachable this worker keeps retrying, with
growing pauses, until it is back.
"""

from __future__ import annotations

import logging
import signal
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import httpx

from app import __version__
from app.audio.runner import OUT_OF_MEMORY, Analysis, JobCancelled, JobFailed, clean_tmp, new_folder, remove_folder
from app.core.config import get_settings

logger = logging.getLogger("chordcraft.worker")

POLL_SECONDS = 5.0  # pause between claims while the queue is empty
MAX_BACKOFF = 60.0  # longest pause while the API is unreachable
PROGRESS_SECONDS = 2.0  # progress is sent at most this often...
CHECK_SECONDS = 5.0  # ...and at least this often, so a cancellation stops the analysis quickly
RESULT_RETRY_SECONDS = 900  # a finished result is re-sent for this long if the API is unreachable


class Stop(Exception):
    pass


class LeaseLost(Exception):
    pass


class Agent:
    def __init__(self, client: httpx.Client, *, poll_seconds: float = POLL_SECONDS) -> None:
        self.client = client
        self.poll_seconds = poll_seconds
        self.stopping = threading.Event()
        self.name = "?"
        self.lease_seconds = 90
        self.methods: list[str] = []
        self._running: set[Analysis] = set()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ connection

    def _call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        response = self.client.request(method, path, **kwargs)
        if response.status_code == 401:
            raise SystemExit("Tokenul workerului este respins de API (CHORDCRAFT_WORKER_TOKEN).")
        return response

    def _retrying(self, method: str, path: str, *, give_up_after: float | None = None, **kwargs: Any) -> httpx.Response:
        """Repeat a request until the API answers (or `give_up_after` seconds pass)."""
        started, pause, warned = time.monotonic(), 2.0, False
        while True:
            if self.stopping.is_set():
                raise Stop
            try:
                response = self._call(method, path, **kwargs)
                if response.status_code < 500:
                    if warned:
                        logger.info("API reachable again")
                    return response
                problem = f"HTTP {response.status_code}"
            except httpx.HTTPError as exc:
                problem = type(exc).__name__
            if give_up_after is not None and time.monotonic() - started > give_up_after:
                raise ConnectionError(problem)
            if not warned:
                logger.warning("API unreachable (%s); retrying", problem)
                warned = True
            self.stopping.wait(pause)
            pause = min(pause * 2, MAX_BACKOFF)

    def register(self) -> None:
        from app.audio.capabilities import local_capabilities

        capabilities = local_capabilities()
        self.methods = [m["name"] for m in capabilities["methods"] if m["available"]]
        response = self._retrying("POST", "/api/worker/register", json={"version": __version__, "capabilities": capabilities})
        response.raise_for_status()
        body = response.json()
        self.name, self.lease_seconds = body["worker"], body["lease_seconds"]
        logger.info("Registered as %r; methods: %s; %s unfinished job(s) returned to the queue", self.name, ", ".join(self.methods) or "none", body["released"])

    # ------------------------------------------------------------------ work

    def claim(self) -> dict[str, Any] | None:
        response = self._retrying("POST", "/api/worker/claim", json={"methods": self.methods})
        if response.status_code == 204:
            return None
        response.raise_for_status()
        return response.json()

    def process_one(self) -> bool:
        """Claim and process one job. False if the queue was empty."""
        job = self.claim()
        if job is None:
            return False
        self.process(job)
        return True

    def process(self, job: dict[str, Any]) -> None:
        job_id = job["job_id"]
        logger.info("Job %s: %s, attempt %s", job_id, job["method"], job["attempt"])
        folder = new_folder()
        analysis = Analysis()
        state = {"stage": "downloading", "progress": 0.0, "dirty": True}
        lost = threading.Event()
        done = threading.Event()

        def on_progress(stage: str, value: float) -> None:
            state.update(stage=stage, progress=value, dirty=True)

        def keep_lease() -> None:
            """Send progress every few seconds; it also renews the lease."""
            last = 0.0
            while not done.wait(0.2):
                elapsed = time.monotonic() - last
                if not (state["dirty"] and elapsed >= PROGRESS_SECONDS) and elapsed < min(CHECK_SECONDS, self.lease_seconds / 4):
                    continue
                state["dirty"], last = False, time.monotonic()
                try:
                    response = self._call("POST", f"/api/worker/jobs/{job_id}/progress",
                                          json={"stage": state["stage"], "progress": round(float(state["progress"]), 3)})
                except httpx.HTTPError as exc:
                    logger.warning("Job %s: progress not sent (%s)", job_id, type(exc).__name__)
                    continue
                if response.status_code == 409:
                    logger.info("Job %s: no longer ours (cancelled or reassigned); stopping", job_id)
                    lost.set()
                    analysis.cancel()
                    return

        heartbeat = threading.Thread(target=keep_lease, name=f"lease-{job_id[:8]}", daemon=True)
        heartbeat.start()
        with self._lock:
            self._running.add(analysis)
        try:
            audio = self._download(job_id, folder / f"source.{job['audio_extension']}")
            options = job["options"]
            description = {"audio": str(audio), "method": job["method"], "max_seconds": options["max_seconds"], "options": options["options"]}
            started = time.perf_counter()
            result = analysis.run(description, folder, on_progress)
            result.setdefault("metadata", {})["total_seconds"] = round(time.perf_counter() - started, 1)
            done.set()
            self._send_result(job_id, result)
        except LeaseLost:
            pass
        except JobCancelled:
            if not lost.is_set():  # stopped by us (worker shutting down): let another try
                self._report_failure(job_id, "Workerul de analiză s-a oprit.", retry=True)
        except JobFailed as exc:
            self._report_failure(job_id, str(exc), retry=str(exc) == OUT_OF_MEMORY)
        except Stop:
            self._report_failure(job_id, "Workerul de analiză s-a oprit.", retry=True)
        except Exception:
            logger.exception("Job %s failed", job_id)
            self._report_failure(job_id, "Eroare internă în timpul analizei.", retry=True)
        finally:
            done.set()
            with self._lock:
                self._running.discard(analysis)
            remove_folder(folder)

    def _download(self, job_id: str, target: Path) -> Path:
        with self.client.stream("GET", f"/api/worker/jobs/{job_id}/audio") as response:
            if response.status_code in (409, 410):
                raise LeaseLost
            response.raise_for_status()
            with target.open("wb") as out:
                for chunk in response.iter_bytes(1024 * 1024):
                    out.write(chunk)
        return target

    def _send_result(self, job_id: str, result: dict[str, Any]) -> None:
        try:
            response = self._retrying("POST", f"/api/worker/jobs/{job_id}/complete", json={"result": result}, give_up_after=RESULT_RETRY_SECONDS)
        except (ConnectionError, Stop):
            logger.error("Job %s: result could not be delivered; the job will be analysed again", job_id)
            return
        if response.status_code == 409:
            logger.info("Job %s finished, but it is no longer ours; result discarded", job_id)
            return
        response.raise_for_status()
        logger.info("Job %s done in %s s", job_id, result["metadata"]["total_seconds"])

    def _report_failure(self, job_id: str, message: str, retry: bool) -> None:
        try:
            response = self._call("POST", f"/api/worker/jobs/{job_id}/fail", json={"error": message, "retry": retry})
            if response.status_code not in (200, 409):
                logger.warning("Job %s: failure report refused (HTTP %s)", job_id, response.status_code)
        except httpx.HTTPError:
            logger.warning("Job %s: failure not reported; its lease will expire and it will be retried", job_id)

    # ------------------------------------------------------------------ lifecycle

    def stop(self) -> None:
        self.stopping.set()
        with self._lock:
            for analysis in list(self._running):
                analysis.cancel()

    def loop(self) -> None:
        while not self.stopping.is_set():
            try:
                if not self.process_one():
                    self.stopping.wait(self.poll_seconds)
            except Stop:
                return
            except Exception:
                logger.exception("Unexpected error; continuing")
                self.stopping.wait(self.poll_seconds)


def client_headers(settings: Any) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {settings.worker_token}", "User-Agent": f"chordcraft-worker/{__version__}"}
    if settings.origin_secret:  # the API admits only callers that know it (core/origin.py)
        headers["X-ChordCraft-Origin"] = settings.origin_secret
    return headers


def _setup_logging() -> None:
    settings = get_settings()
    logs = settings.resolved_data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.StreamHandler(), RotatingFileHandler(logs / "worker.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)


def main() -> int:
    _setup_logging()
    settings = get_settings()
    if not settings.worker_token:
        logger.error("CHORDCRAFT_WORKER_TOKEN lipsește. Creează un token cu: python -m app.cli worker-token NUME")
        return 2
    url = settings.worker_api_url.rstrip("/")
    if url.startswith("http://") and not any(host in url for host in ("://127.0.0.1", "://localhost")):
        logger.error("CHORDCRAFT_API_URL trebuie să folosească https:// (tokenul ar circula necriptat).")
        return 2
    settings.ensure_dirs()
    clean_tmp(settings.tmp_dir)
    client = httpx.Client(
        base_url=url, headers=client_headers(settings),
        timeout=httpx.Timeout(30.0, read=300.0),
    )
    agent = Agent(client)

    def on_signal(*_: object) -> None:
        logger.info("Stopping")
        agent.stop()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    try:
        agent.register()
    except Stop:
        return 0
    except httpx.HTTPStatusError as exc:
        hints = {
            401: "tokenul workerului nu este acceptat (verifică CHORDCRAFT_WORKER_TOKEN și CHORDCRAFT_WORKER_TOKEN_HASHES).",
            404: "API-ul nu recunoaște cererea: secretul de origine lipsește sau diferă (CHORDCRAFT_ORIGIN_SECRET), ori adresa nu este a ChordCraft.",
        }
        logger.error("Înregistrarea a eșuat (HTTP %s): %s", exc.response.status_code, hints.get(exc.response.status_code, "răspuns neașteptat de la API."))
        client.close()
        return 2
    slots = max(1, settings.analysis_workers)
    threads = [threading.Thread(target=agent.loop, name=f"slot-{i}", daemon=True) for i in range(slots)]
    for thread in threads:
        thread.start()
    while any(t.is_alive() for t in threads):
        for thread in threads:
            thread.join(0.5)
    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
