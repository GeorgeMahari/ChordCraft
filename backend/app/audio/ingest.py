"""Turn any accepted upload into one standard internal format: 44.1 kHz stereo 16-bit WAV.

FFmpeg runs with a protocol and demuxer allow-list: container formats such as playlists can
otherwise make it open other local files or URLs.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.audio.types import AudioDecodeError

SAMPLE_RATE = 44100
MIN_SECONDS = 2.0
_DEMUXERS = "wav,flac,ogg,mp3,mov,aac,matroska,asf,aiff"
_SAFE_INPUT = ["-protocol_whitelist", "file", "-format_whitelist", _DEMUXERS]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class IngestedAudio:
    path: Path
    duration_seconds: float
    source_duration_seconds: float

    @property
    def truncated(self) -> bool:
        return self.source_duration_seconds > self.duration_seconds + 0.5


def ffmpeg_available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _run(command: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
            stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioDecodeError("Decodarea fișierului a durat prea mult.") from exc


def probe_duration(path: Path) -> float:
    """Duration of the first audio stream; raises AudioDecodeError if there is none."""
    result = _run(
        ["ffprobe", "-v", "error", *_SAFE_INPUT, "-select_streams", "a:0", "-show_entries", "stream=codec_name,duration:format=duration", "-of", "json", str(path)],
        timeout=30,
    )
    if result.returncode != 0:
        raise AudioDecodeError("Fișierul audio nu a putut fi citit (corupt sau format nesuportat).")
    info = json.loads(result.stdout or "{}")
    streams = info.get("streams") or []
    if not streams:
        raise AudioDecodeError("Fișierul nu conține sunet.")
    for value in (info.get("format", {}).get("duration"), streams[0].get("duration")):
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0  # some streams do not declare a duration; it is measured after decoding


def ingest(source: Path, target: Path, max_seconds: float | None = None) -> IngestedAudio:
    import numpy as np
    import soundfile as sf

    declared = probe_duration(source)
    limit = ["-t", str(max_seconds)] if max_seconds else []
    result = _run(
        ["ffmpeg", "-v", "error", "-nostdin", "-y", *_SAFE_INPUT, "-i", str(source), *limit, "-map", "0:a:0", "-map_metadata", "-1", "-vn",
         "-ac", "2", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", "-f", "wav", str(target)],
        timeout=300,
    )
    if result.returncode != 0 or not target.is_file():
        raise AudioDecodeError("Fișierul audio nu a putut fi decodat (corupt sau format nesuportat).")
    duration = sf.info(str(target)).duration
    if duration < MIN_SECONDS:
        raise AudioDecodeError("Înregistrarea este prea scurtă pentru analiză (minimum 2 secunde).")
    peak = max((float(np.abs(block).max()) for block in sf.blocks(str(target), blocksize=SAMPLE_RATE * 10) if len(block)), default=0.0)
    if peak < 1e-4:
        raise AudioDecodeError("Înregistrarea pare să fie liniște.")
    return IngestedAudio(target, float(duration), max(declared, float(duration)))
