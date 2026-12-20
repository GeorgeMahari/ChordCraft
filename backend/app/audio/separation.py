"""Source separation: split a mix into a vocal track and an instrumental track."""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.audio.types import AnalyzerUnavailable

# A vocal stem quieter than this, relative to the mix, is only separation residue.
VOCAL_PRESENCE_RATIO = 0.06


@dataclass
class Stems:
    vocals: Path
    instrumental: Path
    vocal_ratio: float  # RMS of the vocal stem divided by RMS of the mix, over its louder half

    @property
    def has_vocals(self) -> bool:
        return self.vocal_ratio >= VOCAL_PRESENCE_RATIO


class Separator(Protocol):
    name: str

    def available(self) -> tuple[bool, str | None]: ...

    def separate(self, mix: Path, out_dir: Path, progress: Callable[[float], None] | None = None) -> Stems: ...


class DemucsSeparator:
    """Hybrid Transformer Demucs v4 (`htdemucs`, MIT). Works in ~8 s windows, so memory stays bounded."""

    name = "htdemucs"
    BLOCK_SECONDS = 60
    CONTEXT_SECONDS = 4

    def available(self) -> tuple[bool, str | None]:
        if importlib.util.find_spec("demucs") is None:
            return False, "Demucs nu este instalat. Rulează: pip install -r backend/requirements-ml.txt"
        return True, None

    def separate(self, mix: Path, out_dir: Path, progress: Callable[[float], None] | None = None) -> Stems:
        ok, reason = self.available()
        if not ok:
            raise AnalyzerUnavailable(reason)
        import numpy as np
        import soundfile as sf
        import torch

        from app.audio.models import configure_model_cache

        configure_model_cache()
        from demucs.apply import apply_model
        from demucs.pretrained import get_model

        device = "cuda" if torch.cuda.is_available() else "cpu"
        model = get_model(self.name)
        vocal_index = model.sources.index("vocals")
        paths = out_dir / "vocals.wav", out_dir / "instrumental.wav"
        loudness: list[tuple[float, float]] = []
        with sf.SoundFile(str(mix)) as source:
            rate, total = source.samplerate, len(source)
            block, context = self.BLOCK_SECONDS * rate, self.CONTEXT_SECONDS * rate
            if rate != model.samplerate or source.channels != 2:
                raise ValueError("Separation expects the standard 44.1 kHz stereo file.")
            with sf.SoundFile(str(paths[0]), "w", rate, 2, "PCM_16") as vocals_out, sf.SoundFile(str(paths[1]), "w", rate, 2, "PCM_16") as rest_out:
                for start in range(0, total, block):
                    lead = min(start, context)
                    source.seek(start - lead)
                    audio = source.read(lead + block + context, dtype="float32", always_2d=True)
                    keep = slice(lead, lead + min(block, total - start))
                    reference = audio.mean(axis=1)
                    mean, std = float(reference.mean()), float(reference.std()) + 1e-8
                    tensor = torch.from_numpy((audio.T - mean) / std)[None]
                    with torch.inference_mode():
                        stems = apply_model(model, tensor, device=device, shifts=0, split=True, overlap=0.1)[0]
                    vocals = (stems[vocal_index].cpu().numpy() * std).T[keep]
                    original = audio[keep]
                    # Subtracting keeps the two stems summing exactly to the original recording.
                    rest = original - vocals
                    vocals_out.write(np.clip(vocals, -1, 1))
                    rest_out.write(np.clip(rest, -1, 1))
                    for i in range(0, len(original), rate):
                        loudness.append((float(np.sqrt((vocals[i : i + rate] ** 2).mean())), float(np.sqrt((original[i : i + rate] ** 2).mean()))))
                    if progress:
                        progress(min(1.0, (start + block) / total))
        levels = np.array(loudness)
        louder = levels[levels[:, 0] >= np.median(levels[:, 0])]
        return Stems(*paths, vocal_ratio=float(louder[:, 0].mean() / max(louder[:, 1].mean(), 1e-9)))
