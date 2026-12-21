"""Private storage for uploaded audio while its analysis waits in the queue or runs.

The API server keeps the file until a worker has finished with it (the worker may be offline
for hours), then deletes it. Files are never served publicly: only the worker that holds a
job's lease can download that job's audio (see api/routes/worker.py).

`LocalAudioStore` keeps files on the API server's disk, which must therefore be persistent
(a mounted volume on hosts with ephemeral disks). Another backend, such as S3-compatible
object storage, only has to implement the same four methods.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Protocol

_KEY = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{1,5}$")


class AudioStore(Protocol):
    def new_key(self, extension: str) -> str: ...
    def path_for_writing(self, key: str) -> Path: ...
    def path(self, key: str) -> Path | None: ...
    def delete(self, key: str | None) -> None: ...


class LocalAudioStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    @staticmethod
    def _check(key: str) -> str:
        if not _KEY.match(key):  # keys are generated here; anything else is refused
            raise ValueError("invalid audio key")
        return key

    def new_key(self, extension: str) -> str:
        return self._check(f"{uuid.uuid4().hex}.{extension.lower()}")

    def path_for_writing(self, key: str) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        return self.directory / self._check(key)

    def path(self, key: str) -> Path | None:
        candidate = self.directory / self._check(key)
        return candidate if candidate.is_file() else None

    def delete(self, key: str | None) -> None:
        if not key:
            return
        try:
            (self.directory / self._check(key)).unlink(missing_ok=True)
        except (OSError, ValueError):
            pass

    def keys(self) -> list[str]:
        if not self.directory.is_dir():
            return []
        return [p.name for p in self.directory.iterdir() if p.is_file() and _KEY.match(p.name)]


def get_store() -> LocalAudioStore:
    from app.core.config import get_settings

    return LocalAudioStore(get_settings().audio_store_dir)
