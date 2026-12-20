"""Upload validation: extension whitelist plus content sniffing (magic bytes).

The client-provided filename is used only to read the extension and a sanitized display
name; files are stored under random internal names outside any public directory.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.audio.ingest import ffmpeg_available

# Formats libsndfile reads by itself, and those that need FFmpeg.
_NATIVE = {".wav": "wav", ".flac": "flac", ".ogg": "ogg", ".oga": "ogg", ".mp3": "mp3"}
_FFMPEG = {
    ".opus": "ogg", ".m4a": "mp4", ".mp4": "mp4", ".aac": "aac", ".webm": "matroska", ".mka": "matroska",
    ".wma": "asf", ".aif": "aiff", ".aiff": "aiff",
}
_EXTENSION_FORMAT = {**_NATIVE, **_FFMPEG}


def accepted_extensions() -> list[str]:
    return list(_EXTENSION_FORMAT if ffmpeg_available() else _NATIVE)


def sniff_format(head: bytes) -> str | None:
    """Detect the audio container from the first bytes of the file."""
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if len(head) >= 12 and head[:4] == b"FORM" and head[8:12] in (b"AIFF", b"AIFC"):
        return "aiff"
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "matroska"
    if head[:4] == b"0&\xb2u":
        return "asf"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:3] == b"ID3":
        return "mp3"
    if len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        # Same sync pattern: the two "layer" bits are zero only in AAC (ADTS) streams.
        return "mp3" if head[1] & 0x06 else "aac"
    return None


def validate_upload(filename: str, head: bytes) -> str:
    """Return the detected format or raise ValueError with a user-facing message."""
    extension = Path(filename or "").suffix.lower()
    accepted = accepted_extensions()
    if extension not in accepted:
        raise ValueError(f"Format nesuportat. Formate acceptate: {', '.join(sorted(accepted))}.")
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
