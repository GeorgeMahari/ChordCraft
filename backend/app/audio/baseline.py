"""Classical signal-processing chord estimator (baseline, not a trained model).

Pipeline:
  1. decode + resample to 22.05 kHz mono (librosa / libsndfile)
  2. harmonic-percussive separation, keep the harmonic part
  3. constant-Q chromagram (hop 2048 samples, ~93 ms)
  4. cosine similarity against 24 major/minor triad templates + a "no chord" state
  5. temporal smoothing with an HMM (Viterbi decoding, sticky self-transitions)
  6. segment merging, snapping boundaries to detected beats
  7. key estimate from Krumhansl–Schmuckler profiles; tempo from the beat tracker

Limits: only major/minor triads (no 7ths, sus, slash chords), sensitive to mixes with
heavy bass/drums, and no instrument separation. Results must be reviewed by a person.
"""

from __future__ import annotations

from typing import Any

from app.audio.types import AnalysisMethod, AnalysisResult, AudioDecodeError, AnalyzerUnavailable, EstimatedChord, ProgressCallback
from app.music.theory import Key, Spelling, _names_for, key_label

SAMPLE_RATE = 22050
HOP_LENGTH = 2048
SELF_TRANSITION = 0.95
SOFTMAX_BETA = 14.0
MIN_SEGMENT_SECONDS = 0.45
BEAT_SNAP_SECONDS = 0.25

# Krumhansl–Kessler key profiles (C major / C minor).
_MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
_MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


class ChromaTemplateAnalyzer:
    method = AnalysisMethod(
        name="chroma_template_hmm",
        version="1.0.0",
        kind="baseline",
        description=(
            "Estimator clasic (fără învățare automată): cromagramă CQT, potrivire cu șabloane de acorduri "
            "majore/minore și netezire HMM. Rezultat aproximativ — necesită verificare."
        ),
        confidence_meaning=(
            "Similaritatea cosinus medie dintre cromagrama segmentului și șablonul acordului (0–1). "
            "Nu este o probabilitate."
        ),
    )

    def available(self) -> tuple[bool, str | None]:
        try:
            import librosa  # noqa: F401
            import numpy  # noqa: F401
        except ImportError:
            return False, "librosa nu este instalat. Rulează: pip install -r backend/requirements-audio.txt"
        return True, None

    def analyze(self, audio_path: str, progress: ProgressCallback | None = None, max_seconds: float | None = None) -> AnalysisResult:
        ok, reason = self.available()
        if not ok:
            raise AnalyzerUnavailable(reason)
        import librosa
        import numpy as np

        def report(stage: str, value: float) -> None:
            if progress:
                progress(stage, value)

        warnings: list[str] = [
            "Estimare aproximativă: sunt detectate doar acorduri majore și minore (fără septime, sus, acorduri cu bas)."
        ]

        report("decoding", 0.1)
        try:
            total_duration = float(librosa.get_duration(path=audio_path))
            y, sr = librosa.load(audio_path, sr=SAMPLE_RATE, mono=True, duration=max_seconds)
        except Exception as exc:  # decoder errors come in many types
            raise AudioDecodeError("Fișierul audio nu a putut fi decodat (corupt sau format nesuportat).") from exc
        duration = float(len(y) / sr)
        if duration < 2.0:
            raise AudioDecodeError("Înregistrarea este prea scurtă pentru analiză (minimum 2 secunde).")
        if max_seconds and total_duration > max_seconds + 0.5:
            warnings.append(f"Au fost analizate doar primele {int(max_seconds)} secunde din {int(total_duration)}.")
        if float(np.max(np.abs(y))) < 1e-4:
            raise AudioDecodeError("Înregistrarea pare să fie liniște.")

        report("features", 0.25)
        harmonic = librosa.effects.harmonic(y, margin=2.0)
        chroma = librosa.feature.chroma_cqt(y=harmonic, sr=sr, hop_length=HOP_LENGTH, bins_per_octave=36)
        rms = librosa.feature.rms(y=y, hop_length=HOP_LENGTH)[0]
        frames = min(chroma.shape[1], rms.shape[0])
        chroma, rms = chroma[:, :frames], rms[:frames]

        report("tempo", 0.5)
        tempo_raw, beat_frames = librosa.beat.beat_track(y=y, sr=sr, hop_length=HOP_LENGTH)
        tempo = float(np.atleast_1d(tempo_raw)[0]) if np.size(tempo_raw) else 0.0
        beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP_LENGTH)

        report("chords", 0.65)
        templates, labels_pc = _templates(np)
        norms = np.linalg.norm(chroma, axis=0, keepdims=True)
        chroma_unit = chroma / np.maximum(norms, 1e-9)
        similarity = templates @ chroma_unit  # (24, frames)

        silent = rms < max(1e-4, 0.08 * float(np.median(rms[rms > 0])) if np.any(rms > 0) else 1e-4)
        no_chord_score = np.where(silent, 1.0, 0.35)
        scores = np.vstack([similarity, no_chord_score[None, :]])  # 25 states
        probs = np.exp(SOFTMAX_BETA * (scores - scores.max(axis=0, keepdims=True)))
        probs /= probs.sum(axis=0, keepdims=True)
        transition = librosa.sequence.transition_loop(scores.shape[0], SELF_TRANSITION)
        states = librosa.sequence.viterbi_discriminative(probs, transition)

        report("segmenting", 0.85)
        key, key_corr = _estimate_key(np, chroma)
        names = _names_for(Spelling.AUTO, key, None)
        frame_times = librosa.frames_to_time(np.arange(frames + 1), sr=sr, hop_length=HOP_LENGTH)
        segments = _segments(states, frame_times, similarity)
        segments = _merge_short(segments)
        events = []
        for state, start, end, conf in segments:
            label = "N" if state == 24 else names[labels_pc[state][0]] + ("m" if labels_pc[state][1] else "")
            events.append(EstimatedChord(label, round(_snap(start, beat_times), 3), round(_snap(end, beat_times), 3), None if state == 24 else round(conf, 3)))
        events = [e for e in events if e.end - e.start > 0.05]
        if events:
            events[-1].end = round(duration, 3)

        report("done", 1.0)
        metadata: dict[str, Any] = {
            "sample_rate": sr,
            "hop_length": HOP_LENGTH,
            "frames": int(frames),
            "librosa_version": librosa.__version__,
            "beats_detected": int(len(beat_times)),
        }
        return AnalysisResult(
            method=self.method,
            duration_seconds=round(duration, 3),
            events=events,
            key=key_label(key) if key else None,
            key_confidence=round(key_corr, 3) if key else None,
            tempo_bpm=round(tempo, 1) if tempo > 0 else None,
            warnings=warnings,
            metadata=metadata,
        )


def _templates(np: Any) -> tuple[Any, list[tuple[int, bool]]]:
    rows, labels = [], []
    for minor in (False, True):
        third = 3 if minor else 4
        for root in range(12):
            vector = np.zeros(12)
            vector[[root, (root + third) % 12, (root + 7) % 12]] = 1.0
            rows.append(vector / np.linalg.norm(vector))
            labels.append((root, minor))
    return np.array(rows), labels


def _estimate_key(np: Any, chroma: Any) -> tuple[Key | None, float]:
    profile = chroma.mean(axis=1)
    if not np.any(profile > 0):
        return None, 0.0
    best: tuple[float, Key | None] = (-2.0, None)
    for minor, base in ((False, _MAJOR_PROFILE), (True, _MINOR_PROFILE)):
        for tonic in range(12):
            corr = float(np.corrcoef(profile, np.roll(base, tonic))[0, 1])
            if corr > best[0]:
                best = (corr, Key(tonic, minor))
    return best[1], best[0]


def _segments(states: Any, frame_times: Any, similarity: Any) -> list[tuple[int, float, float, float]]:
    segments: list[tuple[int, float, float, float]] = []
    start = 0
    for index in range(1, len(states) + 1):
        if index == len(states) or states[index] != states[start]:
            state = int(states[start])
            conf = float(similarity[state, start:index].mean()) if state < 24 else 0.0
            segments.append((state, float(frame_times[start]), float(frame_times[index]), max(0.0, min(1.0, conf))))
            start = index
    return segments


def _merge_short(segments: list[tuple[int, float, float, float]]) -> list[tuple[int, float, float, float]]:
    """Absorb segments shorter than MIN_SEGMENT_SECONDS into the previous one, then join repeats."""
    merged: list[tuple[int, float, float, float]] = []
    for segment in segments:
        state, start, end, conf = segment
        if merged and (end - start < MIN_SEGMENT_SECONDS or merged[-1][0] == state):
            prev = merged[-1]
            prev_len, cur_len = prev[2] - prev[1], end - start
            weighted = (prev[3] * prev_len + (conf * cur_len if state == prev[0] else 0.0)) / max(prev_len + cur_len, 1e-9)
            merged[-1] = (prev[0], prev[1], end, weighted if state == prev[0] else prev[3])
        else:
            merged.append(segment)
    return merged


def _snap(time: float, beats: Any) -> float:
    if len(beats) == 0:
        return time
    nearest = float(beats[abs(beats - time).argmin()])
    return nearest if abs(nearest - time) <= BEAT_SNAP_SECONDS else time
