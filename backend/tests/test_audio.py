"""Audio upload validation and real baseline inference on synthesized chord audio."""

from __future__ import annotations

import io
import time
import wave

import numpy as np
import pytest

from app.audio.baseline import ChromaTemplateAnalyzer
from app.audio.registry import analyze_audio
from app.audio.types import AudioDecodeError
from app.audio.validation import sniff_format, validate_upload
from tests.conftest import arrangement_payload, register

SR = 22050
NOTE_FREQ = {"C": 261.63, "E": 329.63, "G": 392.00, "A": 220.00, "F": 349.23, "D": 293.66, "B": 246.94}
PROGRESSION = [("C", ["C", "E", "G"]), ("Am", ["A", "C", "E"]), ("F", ["F", "A", "C"]), ("G", ["G", "B", "D"])]


def synth_progression(seconds_per_chord: float = 2.5) -> bytes:
    """Additive-synthesis chords with harmonics and a decay envelope, as 16-bit WAV bytes."""
    t = np.arange(int(SR * seconds_per_chord)) / SR
    envelope = np.exp(-1.2 * t) * 0.9 + 0.1
    chunks = []
    for _, notes in PROGRESSION:
        signal = np.zeros_like(t)
        for note in notes:
            f = NOTE_FREQ[note]
            for harmonic, amp in ((1, 1.0), (2, 0.4), (3, 0.2)):
                signal += amp * np.sin(2 * np.pi * f * harmonic * t)
        chunks.append(signal * envelope)
    audio = np.concatenate(chunks)
    audio = (audio / np.max(np.abs(audio)) * 0.8 * 32767).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.writeframes(audio.tobytes())
    return buffer.getvalue()


class TestValidation:
    def test_sniffing(self) -> None:
        assert sniff_format(synth_progression(0.5)[:64]) == "wav"
        assert sniff_format(b"fLaC" + b"\0" * 10) == "flac"
        assert sniff_format(b"ID3\x04" + b"\0" * 10) == "mp3"
        assert sniff_format(b"<html>") is None

    def test_extension_and_content_must_match(self) -> None:
        head = synth_progression(0.5)[:64]
        assert validate_upload("song.wav", head) == "wav"
        with pytest.raises(ValueError):
            validate_upload("song.mp3", head)
        with pytest.raises(ValueError):
            validate_upload("song.exe", head)
        with pytest.raises(ValueError):
            validate_upload("song.wav", b"MZ\x90\x00 not audio")


class TestBaselineInference:
    def test_detects_synthetic_progression(self, tmp_path) -> None:  # type: ignore[no-untyped-def]
        path = tmp_path / "prog.wav"
        path.write_bytes(synth_progression())
        result = analyze_audio(str(path), method="chroma_template_hmm")
        assert result.method.kind == "baseline"
        labels = [e.chord for e in result.events if e.chord != "N"]
        collapsed = [c for i, c in enumerate(labels) if i == 0 or labels[i - 1] != c]
        assert collapsed == ["C", "Am", "F", "G"], [(e.chord, e.start, e.end) for e in result.events]
        starts = [e.start for e in result.events if e.chord in ("Am", "F", "G")]
        for detected, expected in zip(starts, [2.5, 5.0, 7.5]):
            assert abs(detected - expected) < 0.6
        assert all(e.confidence is None or 0 <= e.confidence <= 1 for e in result.events)
        assert result.key in ("C", "Am")
        assert result.warnings  # limitations are always reported

    def test_corrupt_audio_fails_cleanly(self, tmp_path) -> None:  # type: ignore[no-untyped-def]
        path = tmp_path / "bad.wav"
        path.write_bytes(b"RIFF\x00\x00\x00\x00WAVEgarbage" * 10)
        with pytest.raises(AudioDecodeError):
            ChromaTemplateAnalyzer().analyze(str(path))


class TestAudioApi:
    def _wait(self, client, job_id: str) -> dict:  # type: ignore[no-untyped-def]
        for _ in range(300):
            job = client.get(f"/api/audio/jobs/{job_id}").json()
            if job["status"] in ("done", "failed"):
                return job
            time.sleep(0.1)
        raise AssertionError("job did not finish")

    def test_upload_requires_rights_and_valid_file(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        files = {"file": ("x.wav", synth_progression(0.5), "audio/wav")}
        assert client.post("/api/audio/analyze", files=files, data={"rights_confirmed": "false"}).status_code == 400
        bad = client.post("/api/audio/analyze", files={"file": ("x.wav", b"not audio at all", "audio/wav")}, data={"rights_confirmed": "true", "method": "chroma_template_hmm"})
        assert bad.status_code == 415
        traversal = client.post("/api/audio/analyze", files={"file": ("../../evil.exe", b"MZ", "audio/wav")}, data={"rights_confirmed": "true", "method": "chroma_template_hmm"})
        assert traversal.status_code == 415

    def test_full_analysis_job_and_save_as_draft(self, make_client) -> None:  # type: ignore[no-untyped-def]
        from app.core.config import get_settings

        client, other = make_client(), make_client()
        register(client, "ana")
        register(other, "ion")
        response = client.post("/api/audio/analyze", files={"file": ("melodie.wav", synth_progression(), "audio/wav")}, data={"rights_confirmed": "true", "method": "chroma_template_hmm"})
        assert response.status_code == 202, response.text
        job = self._wait(client, response.json()["id"])
        assert job["status"] == "done", job
        assert other.get(f"/api/audio/jobs/{job['id']}").status_code == 404  # private
        assert list(get_settings().tmp_dir.glob("*")) == []  # temp audio deleted
        events = [e for e in job["result"]["events"] if e["chord"] != "N"]
        payload_events = [{"chord_name": e["chord"], "start_time_seconds": e["start"], "duration_seconds": round(e["end"] - e["start"], 3)} for e in events]
        payload_events[0]["chord_name"] = "Cmaj7"  # user correction
        publish = client.post("/api/arrangements", json=arrangement_payload(analysis_job_id=job["id"], chord_events=payload_events, tablature_content=""))
        assert publish.status_code == 400 and publish.json()["error"]["code"] == "analysis_requires_review"
        saved = client.post("/api/arrangements", json=arrangement_payload(analysis_job_id=job["id"], chord_events=payload_events, tablature_content="", status="draft"))
        assert saved.status_code == 201, saved.text
        body = saved.json()
        assert body["source_type"] == "analysis_baseline" and body["analysis_method"] == "chroma_template_hmm"
        sources = [e["source_type"] for e in body["chord_events"]]
        assert sources[0] == "corrected" and set(sources[1:]) == {"analysis_baseline"}
        assert body["chord_events"][1]["confidence_score"] is not None

    def test_cannot_fake_analysis_provenance(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        response = client.post("/api/arrangements", json=arrangement_payload(analysis_job_id="00000000-0000-0000-0000-000000000000"))
        assert response.status_code == 404
