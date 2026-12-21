"""Run one analysis in a child process (see worker.py) and supervise it.

Used by the analysis worker agent. Each analysis gets its own private folder under the
temporary directory, deleted when it ends, whatever the outcome.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT, get_settings

logger = logging.getLogger("chordcraft.audio")

TIMEOUT_SECONDS = 3600
OUT_OF_MEMORY = "Analiza s-a oprit neașteptat (posibil memorie insuficientă pe workerul de analiză)."


class JobFailed(Exception):
    """The analysis reported an error that can be shown to the user."""


class JobCancelled(Exception):
    pass


class Analysis:
    """A running analysis process that can be stopped from another thread."""

    def __init__(self) -> None:
        self.cancelled = threading.Event()
        self.process: subprocess.Popen[str] | None = None

    def cancel(self) -> None:
        self.cancelled.set()
        if self.process is not None and self.process.poll() is None:
            self.process.kill()

    def run(self, description: dict[str, Any], folder: Path, on_progress: Callable[[str, float], None]) -> dict[str, Any]:
        """Analyse `description["audio"]`; returns the result dictionary.

        Raises JobCancelled if cancel() was called, JobFailed for errors to show the user.
        """
        spec = folder / "job.json"
        spec.write_text(json.dumps({**description, "server_pid": os.getpid()}, ensure_ascii=False), encoding="utf-8")
        flags = 0
        if os.name == "nt":  # stay out of the way of the user's other programs
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        with (folder / "worker.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "app.audio.worker", str(spec)],
                cwd=PROJECT_ROOT / "backend", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log,
                text=True, encoding="utf-8", creationflags=flags, env={**os.environ, "PYTHONUTF8": "1"},
            )
            self.process = process
            if self.cancelled.is_set():  # cancelled while the process was being created
                process.kill()
            timer = threading.Timer(TIMEOUT_SECONDS, process.kill)
            timer.daemon = True
            timer.start()
            outcome: dict[str, Any] = {}
            try:
                assert process.stdout is not None
                for line in process.stdout:
                    message = json.loads(line)
                    if "stage" in message:
                        on_progress(message["stage"], message["progress"])
                    else:
                        outcome = message
                process.wait()
            finally:
                timer.cancel()
                if process.poll() is None:
                    process.kill()
                    process.wait()
                if process.stdout is not None:
                    process.stdout.close()
        if self.cancelled.is_set():
            raise JobCancelled
        if "error" in outcome:
            raise JobFailed(outcome["error"])
        if "result" not in outcome:
            tail = (folder / "worker.log").read_text(encoding="utf-8", errors="replace")[-2000:]
            logger.error("Analysis process ended with code %s:\n%s", process.returncode, tail)
            raise JobFailed(OUT_OF_MEMORY)
        return json.loads((folder / outcome["result"]).read_text(encoding="utf-8"))


def new_folder() -> Path:
    folder = get_settings().tmp_dir / uuid.uuid4().hex
    folder.mkdir(parents=True)
    return folder


def remove_folder(folder: Path) -> None:
    """Delete a job folder. Only direct children of the temporary directory are ever removed."""
    if folder.resolve().parent != get_settings().tmp_dir.resolve():
        logger.error("Refusing to delete %s: not a job folder", folder)
        return
    for _ in range(10):  # Windows may keep a killed process's files locked for a moment
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.3)
    logger.warning("Could not delete temporary folder %s", folder)


def clean_tmp(tmp_dir: Path) -> int:
    """Remove leftover temporary audio, e.g. after a crash. Called when a worker starts."""
    removed = 0
    for path in tmp_dir.glob("*"):
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
            removed += 1
        except OSError:
            pass
    return removed
