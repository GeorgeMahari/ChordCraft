"""Upload validation: extension whitelist plus content sniffing (magic bytes).

The client-provided filename is used only to read the extension and a sanitized display
name; files are stored under random internal names outside any public directory.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

ALLOWED_EXTENSIONS = {".wav", ".flac", ".ogg", ".oga", ".mp3"}


def sniff_format(head: bytes) -> str | None:
    """Detect the audio container from the first bytes of the file."""
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:3] == b"ID3":
        return "mp3"
    if len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        return "mp3"  # MPEG audio frame sync
    return None


_EXTENSION_FORMAT = {".wav": "wav", ".flac": "flac", ".ogg": "ogg", ".oga": "ogg", ".mp3": "mp3"}


def validate_upload(filename: str, head: bytes) -> str:
    """Return the detected format or raise ValueError with a user-facing message."""
    extension = Path(filename or "").suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Format nesuportat. Formate acceptate: {', '.join(sorted(ALLOWED_EXTENSIONS))}.")
    detected = sniff_format(head)
    if detected is None:
        raise ValueError("Conținutul fișierului nu pare a fi audio valid.")
    if detected != _EXTENSION_FORMAT[extension]:
        raise ValueError("Extensia fișierului nu corespunde conținutului.")
    return detected


def safe_display_name(filename: str) -> str:
    name = Path(filename or "audio").name
    name = re.sub(r"[^\w.\- ]", "_", name)[:100]
    return name or "audio"


def internal_path(tmp_dir: Path, detected_format: str) -> Path:
    """Random filename inside the temporary directory (no client input in the path)."""
    path = (tmp_dir / f"{uuid.uuid4().hex}.{detected_format}").resolve()
    if tmp_dir.resolve() not in path.parents:
        raise ValueError("Cale invalidă.")
    return path
