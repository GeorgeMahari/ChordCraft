"""Location, download and integrity of pretrained model files.

Everything lives under `<data dir>/models`, so it is ignored by Git and can be deleted to
free space. Files are only downloaded by `python -m app.cli download-models` or the first
time a stage needs them; audio never leaves the machine.
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

import httpx

from app.core.config import get_settings

logger = logging.getLogger("chordcraft.audio")


def configure_model_cache() -> Path:
    """Point Hugging Face and torch.hub caches at the app's model folder. Call before importing them."""
    root = get_settings().models_dir
    root.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(root / "huggingface")
    os.environ["TORCH_HOME"] = str(root / "torch")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    return root


def fetch_pinned(url: str, sha256: str, filename: str) -> Path:
    """Return a local copy of `url`, downloading it once and refusing any content but the pinned one."""
    target = configure_model_cache() / filename
    if target.is_file():
        return target
    logger.info("Downloading model file %s", filename)
    partial = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=60.0) as response:
        response.raise_for_status()
        with partial.open("wb") as out:
            for chunk in response.iter_bytes():
                digest.update(chunk)
                out.write(chunk)
    if digest.hexdigest() != sha256:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"Downloaded file {filename} does not match its pinned hash.")
    partial.replace(target)
    return target
