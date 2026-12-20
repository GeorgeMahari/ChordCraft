"""Chord recognition with lv-chordia (Jiang et al., ISMIR 2019): ensemble of five CRNNs.

The package supplies the networks, weights and chord vocabulary. Inference is driven from
here because its own entry point accepts URLs, discards the probabilities (needed for
confidence scores) and cannot load its legacy weight files on current PyTorch.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import sys
from pathlib import Path
from typing import Any

from app.audio.types import AnalysisMethod, AnalyzerUnavailable, AudioDecodeError, EstimatedChord

SAMPLE_RATE = 22050
HOP_LENGTH = 512
FRAME_SECONDS = HOP_LENGTH / SAMPLE_RATE
MIN_CONFIDENCE = 0.3

# The weight files use the legacy pickle format, so only these exact files are ever deserialised.
WEIGHTS = {
    0: "921b42d5d1cf9ce1c0c0e45a74d409b8066e0acec46058ef74e24ee0fb540761",
    1: "bcb75859e0efa256696cf5da396b320093317b9b1d9560c304f46c25fe1f8b17",
    2: "acddf85c3fff29954c4877021177d72e2cba9f729ce80c1010f054c477bf3f61",
    3: "65d81a3ab73435aaaade586981b4cabdf57b8953d76052703e6968c32ef8421c",
    4: "5ff6b0ec85640e17a09a9b3de68c93fdd45adc24488e8fa9be5715c28d561122",
}

ROOTS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_ROOT_INDEX = {**{name: i for i, name in enumerate(ROOTS)}, "Db": 1, "Eb": 3, "Gb": 6, "Ab": 8, "Bb": 10, "Cb": 11, "Fb": 4, "E#": 5, "B#": 0}
_SUFFIXES = {
    "maj": "", "min": "m", "dim": "dim", "aug": "aug", "maj7": "maj7", "7": "7", "min7": "m7", "hdim7": "m7b5", "dim7": "dim7",
    "maj9": "maj9", "9": "9", "min9": "m9", "11": "11", "13": "13", "sus4": "sus4", "sus2": "sus2", "sus4(b7)": "7sus4",
}
_BASS_INTERVALS = {"2": 2, "b3": 3, "3": 4, "5": 7, "b7": 10, "7": 11}


def chord_label(harte: str) -> str:
    """Convert the model's Harte-style label ("A:min/b3") to ChordCraft notation ("Am/C")."""
    if harte == "N":
        return "N"
    root, _, rest = harte.partition(":")
    quality, _, bass = rest.partition("/")
    label = root + _SUFFIXES[quality]
    return f"{label}/{ROOTS[(_ROOT_INDEX[root] + _BASS_INTERVALS[bass]) % 12]}" if bass else label


class LvChordiaRecognizer:
    method = AnalysisMethod(
        name="lv_chordia",
        version="1.1.0",
        kind="model",
        description=(
            "Model antrenat (lv-chordia, ansamblu de 5 rețele): majore, minore, septime, 9, sus, dim, aug și inversiuni. "
            "Cel mai precis pe triade în testele proiectului."
        ),
        confidence_meaning=(
            "Probabilitatea medie dată de model acordului ales, față de toate acordurile din vocabular (0–1). "
            "Nu garantează corectitudinea; segmentele sub prag sunt marcate ca nesigure."
        ),
    )

    def available(self) -> tuple[bool, str | None]:
        if any(importlib.util.find_spec(name) is None for name in ("torch", "lv_chordia")):
            return False, "Modelul nu este instalat. Rulează: pip install -r backend/requirements-ml.txt"
        return True, None

    def probabilities(self, audio_path: str) -> list[Any]:
        """Ensemble-averaged posteriors for each chord component (triad, bass, 7th, 9th, 11th, 13th)."""
        import librosa
        import numpy as np
        import torch
        from lv_chordia.chordnet_ismir_naive import ChordNet

        y, _ = librosa.load(audio_path, sr=SAMPLE_RATE, mono=True)
        if len(y) < SAMPLE_RATE:
            raise AudioDecodeError("Înregistrarea este prea scurtă pentru analiză.")
        cqt = librosa.hybrid_cqt(y, sr=SAMPLE_RATE, bins_per_octave=36, fmin=librosa.note_to_hz("F#0"), n_bins=288, tuning=None, hop_length=HOP_LENGTH)
        features = torch.from_numpy(np.abs(cqt).T.astype(np.float32))
        del y, cqt
        network = ChordNet(None)
        network.init_settings(False)
        if network.use_gpu:
            features = features.cuda()
        total: list[Any] | None = None
        with torch.inference_mode():
            for index, sha256 in WEIGHTS.items():
                network.load_state_dict(_load_weights(index, sha256))
                output = network.inference(features)
                total = [np.array(part) for part in output] if total is None else [a + b for a, b in zip(total, output)]
        assert total is not None
        return [part / len(WEIGHTS) for part in total]

    def recognize(self, audio_path: str, duration: float) -> list[EstimatedChord]:
        return decode(self.probabilities(audio_path), duration)


def _load_weights(index: int, sha256: str) -> dict[str, Any]:
    import torch

    path = Path(sys.prefix) / "share" / "lv-chordia" / "cache_data" / f"joint_chord_net_ismir_naive_v1.0_reweight(0.0,10.0)_s{index}.best.sdict"
    if not path.is_file():
        raise AnalyzerUnavailable("Fișierele modelului lv-chordia lipsesc. Reinstalează: pip install --force-reinstall lv-chordia==1.1.0")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise AnalyzerUnavailable("Fișierele modelului lv-chordia nu corespund versiunii verificate.")
    return torch.load(io.BytesIO(data), map_location="cpu", weights_only=False)["net"]


def decode(probabilities: list[Any], duration: float, min_confidence: float = MIN_CONFIDENCE) -> list[EstimatedChord]:
    import importlib.resources

    import numpy as np
    from lv_chordia.extractors.xhmm_ismir import XHMMDecoder

    with importlib.resources.as_file(importlib.resources.files("lv_chordia") / "data" / "submission_chord_list.txt") as vocabulary:
        decoder = XHMMDecoder(template_file=str(vocabulary))
    safe = [np.maximum(part, 1e-12) for part in probabilities]
    names, scores = decoder.get_chord_tag_obs(safe)
    frames = decoder.decode(safe, np.ones(len(scores), dtype=np.int8))
    column = {name: i for i, name in enumerate(names)}
    posterior = np.exp(scores - scores.max(axis=1, keepdims=True))
    posterior /= posterior.sum(axis=1, keepdims=True)

    events: list[EstimatedChord] = []
    begin = 0
    for i in range(1, len(frames) + 1):
        if i < len(frames) and frames[i] == frames[begin]:
            continue
        start, stop = begin * FRAME_SECONDS, min(i * FRAME_SECONDS, duration)
        if stop > start:
            confidence = float(posterior[begin:i, column[frames[begin]]].mean())
            label = chord_label(frames[begin])
            uncertain = label != "N" and confidence < min_confidence
            guess = label if uncertain else None
            if uncertain:
                label = "N"
            previous = events[-1] if events else None
            if previous and previous.chord == label and previous.uncertain == uncertain and previous.guess == guess:
                previous.end = round(stop, 3)
            else:
                events.append(EstimatedChord(label, round(start, 3), round(stop, 3), None if label == "N" else round(confidence, 3), uncertain, guess))
        begin = i
    if events:
        events[-1].end = round(duration, 3)
    return events
