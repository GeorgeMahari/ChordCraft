"""Chord recognition with the pretrained BTC transformer (170 classes: 12 roots x 14 qualities + N, X)."""

from __future__ import annotations

import importlib.util
from typing import Any

from app.audio.types import AnalysisMethod, AudioDecodeError, EstimatedChord

SAMPLE_RATE = 22050
CHUNK_SECONDS = 10.0  # the model was trained on 10 s windows of 108 frames
FRAME_SECONDS = CHUNK_SECONDS / 108
HOP_LENGTH = 2048

ROOTS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
# Order of the qualities in the checkpoint, written as ChordCraft suffixes.
QUALITIES = ("m", "", "dim", "aug", "m6", "6", "m7", "mmaj7", "maj7", "7", "dim7", "m7b5", "sus2", "sus4")
UNKNOWN, NO_CHORD = 168, 169

# Probability of staying on the same chord between two ~93 ms frames.
SELF_TRANSITION = 0.9
# Below this mean posterior the segment is reported as uncertain instead of naming a chord.
MIN_CONFIDENCE = 0.35


def class_label(index: int) -> str:
    return "N" if index >= UNKNOWN else ROOTS[index // 14] + QUALITIES[index % 14]


class BtcChordRecognizer:
    method = AnalysisMethod(
        name="btc",
        version="ismir19-large-voca",
        kind="model",
        description=(
            "Model antrenat (BTC, transformer bidirecțional): majore, minore, 6, 7, maj7, m7, dim, aug, sus2, sus4. "
            "Nu recunoaște inversiunile (acorduri cu bas)."
        ),
        confidence_meaning=(
            "Probabilitatea medie dată de model acordului ales pe durata segmentului (0–1). "
            "Nu garantează corectitudinea; segmentele sub prag sunt marcate ca nesigure."
        ),
    )

    def available(self) -> tuple[bool, str | None]:
        if any(importlib.util.find_spec(name) is None for name in ("torch", "librosa")):
            return False, "PyTorch nu este instalat. Rulează: pip install -r backend/requirements-ml.txt"
        return True, None

    def probabilities(self, audio_path: str) -> Any:
        """Per-frame class posteriors, shape (frames, 170)."""
        import librosa
        import numpy as np
        import torch

        from app.audio.models import fetch_pinned
        from app.audio.vendor.btc import CHECKPOINT_SHA256, CHECKPOINT_URL, TIMESTEPS, load_btc

        y, _ = librosa.load(audio_path, sr=SAMPLE_RATE, mono=True)
        if len(y) < SAMPLE_RATE:
            raise AudioDecodeError("Înregistrarea este prea scurtă pentru analiză.")
        size = int(SAMPLE_RATE * CHUNK_SECONDS)
        if 0 < len(y) % size < HOP_LENGTH * 4:  # a tiny tail would be too short for the CQT
            y = np.pad(y, (0, HOP_LENGTH * 4 - len(y) % size))
        features = [
            np.abs(librosa.cqt(y[i : i + size], sr=SAMPLE_RATE, n_bins=144, bins_per_octave=24, hop_length=HOP_LENGTH))
            for i in range(0, len(y), size)
        ]
        feature = np.log(np.concatenate(features, axis=1) + 1e-6).T
        model, mean, std = load_btc(str(fetch_pinned(CHECKPOINT_URL, CHECKPOINT_SHA256, "btc_large_voca.pt")))
        feature = (feature - mean) / std
        frames = len(feature)
        feature = np.pad(feature, ((0, -frames % TIMESTEPS), (0, 0)))
        with torch.inference_mode():
            batch = torch.from_numpy(feature.astype(np.float32)).view(-1, TIMESTEPS, feature.shape[1])
            posterior = torch.cat([model(part).softmax(-1) for part in batch.split(8)])
        return posterior.reshape(-1, posterior.shape[-1])[:frames].numpy()

    def recognize(self, audio_path: str, duration: float) -> list[EstimatedChord]:
        return decode(self.probabilities(audio_path), duration)


def decode(probabilities: Any, duration: float, self_transition: float = SELF_TRANSITION, min_confidence: float = MIN_CONFIDENCE) -> list[EstimatedChord]:
    """Smooth the posteriors with Viterbi and join equal frames into chord segments."""
    import librosa
    import numpy as np

    transition = librosa.sequence.transition_loop(probabilities.shape[1], self_transition)
    states = librosa.sequence.viterbi_discriminative(probabilities.T / probabilities.sum(axis=1), transition)
    events: list[EstimatedChord] = []
    bounds = [0, *(np.flatnonzero(np.diff(states)) + 1).tolist(), len(states)]
    for begin, end in zip(bounds, bounds[1:]):
        state = int(states[begin])
        start, stop = begin * FRAME_SECONDS, min(end * FRAME_SECONDS, duration)
        if stop <= start:
            continue
        confidence = float(probabilities[begin:end, state].mean())
        uncertain = state == UNKNOWN or (state < UNKNOWN and confidence < min_confidence)
        label = "N" if uncertain else class_label(state)
        guess = class_label(state) if uncertain and state < UNKNOWN else None
        previous = events[-1] if events else None
        if previous and previous.chord == label and previous.uncertain == uncertain and previous.guess == guess:
            previous.end = round(stop, 3)
            continue
        events.append(EstimatedChord(label, round(start, 3), round(stop, 3), None if label == "N" else round(confidence, 3), uncertain, guess))
    if events:
        events[-1].end = round(duration, 3)
    return events
