"""Pipeline stages, synchronization and job handling. Models are replaced by fakes, so these are fast."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from app.audio import ingest, keys, pipeline, rhythm, runner, sync
from app.audio.chords_lv import chord_label
from app.audio.lyrics import drop_loops, split_lines
from app.audio.pipeline import PipelineOptions
from app.audio.separation import Stems
from app.audio.types import AnalysisMethod, AnalyzerUnavailable, AudioDecodeError, EstimatedChord, LyricLine, Lyrics, LyricWord
from app.audio.validation import sniff_format, validate_upload
from app.music import sheet
from app.music.theory import is_chord
from tests.conftest import arrangement_payload, register
from tests.test_audio import synth_progression

needs_ffmpeg = pytest.mark.skipif(not ingest.ffmpeg_available(), reason="ffmpeg is not installed")


def chord(label: str, start: float, end: float, **extra) -> EstimatedChord:  # type: ignore[no-untyped-def]
    return EstimatedChord(label, start, end, 0.9, **extra)


def line(text: str, start: float, step: float = 0.5) -> LyricLine:
    words = [LyricWord(w, start + i * step, start + (i + 1) * step) for i, w in enumerate(text.split())]
    return LyricLine(text, start, words[-1].end, words)


# ----------------------------------------------------------------------------- ingestion


@needs_ffmpeg
class TestIngest:
    def convert(self, tmp_path: Path, extension: str) -> Path:
        source = tmp_path / "in.wav"
        source.write_bytes(synth_progression(1.0))
        target = tmp_path / f"song.{extension}"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), str(target)], check=True)
        return target

    @pytest.mark.parametrize("extension", ["mp3", "m4a", "ogg", "flac", "aac", "opus", "webm", "aiff", "wma"])
    def test_every_format_becomes_standard_wav(self, tmp_path: Path, extension: str) -> None:
        import soundfile as sf

        source = self.convert(tmp_path, extension)
        validate_upload(source.name, source.read_bytes()[:64])
        audio = ingest.ingest(source, tmp_path / "mix.wav")
        info = sf.info(str(audio.path))
        assert (info.samplerate, info.channels, info.subtype) == (44100, 2, "PCM_16")
        assert abs(audio.duration_seconds - 4.0) < 0.2

    def test_truncation_is_reported(self, tmp_path: Path) -> None:
        source = tmp_path / "in.wav"
        source.write_bytes(synth_progression(1.5))
        audio = ingest.ingest(source, tmp_path / "mix.wav", max_seconds=3)
        assert audio.truncated and abs(audio.duration_seconds - 3) < 0.1

    def test_playlist_cannot_read_other_files(self, tmp_path: Path) -> None:
        secret = tmp_path / "secret.wav"
        secret.write_bytes(synth_progression(1.0))
        playlist = tmp_path / "song.mp3"
        playlist.write_text(f"#EXTM3U\n#EXTINF:4,\n{secret.as_posix()}\n#EXT-X-ENDLIST\n", encoding="utf-8")
        with pytest.raises(AudioDecodeError):
            ingest.ingest(playlist, tmp_path / "mix.wav")

    def test_silence_and_short_files_are_refused(self, tmp_path: Path) -> None:
        import soundfile as sf

        sf.write(tmp_path / "silence.wav", np.zeros(44100 * 3), 44100)
        sf.write(tmp_path / "short.wav", np.random.default_rng(0).normal(0, 0.1, 44100), 44100)
        for name in ("silence.wav", "short.wav"):
            with pytest.raises(AudioDecodeError):
                ingest.ingest(tmp_path / name, tmp_path / "mix.wav")


def test_container_sniffing() -> None:
    assert sniff_format(b"\x00\x00\x00\x20ftypM4A ") == "mp4"
    assert sniff_format(b"\xff\xf1\x50\x80") == "aac"
    assert sniff_format(b"\xff\xfb\x90\x00") == "mp3"


# ----------------------------------------------------------------------------- analysis helpers


class TestRhythm:
    def test_metre_tempo_and_positions(self) -> None:
        times = [i * 0.5 for i in range(32)]
        result = rhythm.build(times, times[::4], "test")
        assert (result.tempo_bpm, result.beats_per_bar) == (120.0, 4)
        assert [(b.bar, b.position) for b in result.beats[3:6]] == [(1, 4), (2, 1), (2, 2)]
        assert len(result.tempo_changes) == 1

    def test_irregular_downbeats_give_no_metre(self) -> None:
        times = [i * 0.5 for i in range(30)]
        assert rhythm.build(times, [times[i] for i in (0, 3, 7, 12, 14, 20, 23)], "test").beats_per_bar is None
        assert rhythm.build([], [], "test").tempo_bpm is None

    def test_tempo_changes_ignore_half_time(self) -> None:
        def pulse(bpm: float, count: int, start: float) -> list[float]:
            return [start + i * 60 / bpm for i in range(count)]

        slow = pulse(90, 24, 0)
        assert [c.bpm for c in rhythm.build(slow + pulse(120, 24, slow[-1] + 0.5), [], "test").tempo_changes] == [90.0, 120.0]
        assert len(rhythm.build(slow + pulse(180, 48, slow[-1] + 1 / 3), [], "test").tempo_changes) == 1

    def test_chords_snap_only_to_close_beats(self) -> None:
        beats = rhythm.build([i * 0.5 for i in range(12)], [0.0, 2.0, 4.0], "test")
        aligned = rhythm.align_chords([chord("C", 0, 2.07), chord("F", 2.07, 3.25), chord("G", 3.25, 5)], beats)
        assert [(e.start, e.end) for e in aligned] == [(0, 2.0), (2.0, 3.25), (3.25, 5)]
        assert (aligned[1].bar, aligned[1].beat) == (2, 1)
        far = rhythm.align_chords([chord("C", 0, 5), chord("F", 8, 9)], beats)
        assert (far[1].bar, far[1].beat) == (None, None)


class TestKeys:
    def test_key_and_spelling(self) -> None:
        key, confidence = keys.estimate_key([chord("D#", 0, 4), chord("G#", 4, 6), chord("A#", 6, 8), chord("D#", 8, 12)])
        assert keys.label(key) == "Eb" and confidence and confidence > 0.7
        assert keys.spell("G#maj7/D#", key) == "Abmaj7/Eb" and keys.spell("N", key) == "N"

    def test_no_chords_means_no_key(self) -> None:
        assert keys.estimate_key([chord("N", 0, 10)]) == (None, None)


def test_model_labels_are_valid_chordcraft_chords() -> None:
    assert [chord_label(x) for x in ("A:min/b3", "C:maj/3", "F#:hdim7", "D:sus4(b7)", "N")] == ["Am/C", "C/E", "F#m7b5", "D7sus4", "N"]
    from app.audio.chords_btc import class_label

    assert all(is_chord(class_label(i)) for i in range(168)) and class_label(168) == class_label(169) == "N"


def test_uncertain_chords_are_withheld_but_offered_as_a_guess() -> None:
    from app.audio.chords_btc import decode

    probabilities = np.full((60, 170), 0.6 / 169)
    probabilities[:, 1] = 0.4  # C is the likeliest, far from sure
    sure, unsure = decode(probabilities, 5.0, min_confidence=0.3), decode(probabilities, 5.0, min_confidence=0.5)
    assert [(e.chord, e.uncertain, e.guess) for e in sure] == [("C", False, None)]
    assert [(e.chord, e.uncertain, e.guess, e.confidence) for e in unsure] == [("N", True, "C", None)]


class TestLyricLines:
    def test_split_on_pause_and_sentence(self) -> None:
        words = [LyricWord("Hello", 0, 0.5), LyricWord("there.", 0.5, 1), LyricWord("Next", 1.1, 1.5), LyricWord("one", 1.5, 2), LyricWord("Later", 5, 5.5)]
        assert [item.text for item in split_lines(words)] == ["Hello there.", "Next one", "Later"]

    def test_stray_first_word_joins_its_phrase(self) -> None:
        lines = split_lines([LyricWord("It", 10, 12), LyricWord("starts", 40, 40.5), LyricWord("here", 40.5, 41)])
        assert [item.text for item in lines] == ["It starts here"] and lines[0].start > 39

    def test_repetition_loops_are_cut(self) -> None:
        assert len(drop_loops([line("la la", i) for i in range(20)])) == 4


# ----------------------------------------------------------------------------- synchronization


class TestSheet:
    def test_chords_sit_above_the_word_being_sung(self) -> None:
        text = sync.build_sheet([chord("Am", 10, 11), chord("F", 11.0, 13)], [line("unu doi trei patru", 10)])
        assert text == "[00:10.00] Am      F\n[00:10.00] unu doi trei patru\n"

    def test_every_chord_once_in_order_and_gaps_left_out(self) -> None:
        events = [chord("C", 0, 4), chord("N", 4, 6), chord("G/B", 6, 10), chord("Am", 10, 10.2), chord("F", 10.2, 10.4), chord("C", 30, 40), chord("G", 60, 70)]
        text = sync.build_sheet(events, [line("primul vers", 10), line("al doilea", 31)])
        assert sheet.extract_chords(text) == ["C", "G/B", "Am", "F", "C", "G"]

    def test_edited_text_keeps_timing(self) -> None:
        edited = line("unu doi trei", 10)
        edited.text = "unu doi trei patru cinci"
        words = sync.words_for(edited)
        assert len(words) == 5 and words[0].start == 10 and abs(words[-1].end - edited.end) < 0.01

    def test_time_tags_do_not_change_classification(self) -> None:
        text = "[00:10.00] Am      F\n[00:10.00] unu doi trei\n[01:02.50] [Refren]\n"
        lines, _ = sheet.render_sheet(text, semitones=2)
        assert [(item.kind, item.time, item.text) for item in lines[:3]] == [
            ("chord", 10.0, "Bm      G"), ("text", 10.0, "unu doi trei"), ("section", 62.5, "[Refren]"),
        ]
        assert sheet.find_sections(text)[0].title == "Refren"
        assert sheet.format_time_tag(59.999) == "[01:00.00] "

    def test_replace_chords_keeps_columns_and_text(self) -> None:
        text = "[00:10.00] Am      F | (C)\n[00:10.00] unu doi\ncu [G]inline"
        assert sheet.replace_chords(text, ["Abm7", "F", "D", "E"]) == "[00:10.00] Abm7    F | (D)\n[00:10.00] unu doi\ncu [E]inline"


# ----------------------------------------------------------------------------- pipeline


class FakeRecognizer:
    method = AnalysisMethod("fake", "1", "model", "", None)

    def __init__(self) -> None:
        self.sources: list[str] = []

    def available(self) -> tuple[bool, str | None]:
        return True, None

    def recognize(self, audio_path: str, duration: float) -> list[EstimatedChord]:
        self.sources.append(Path(audio_path).stem)
        second = "F" if "mix" in audio_path else "Dm"
        return [chord("C", 0, duration / 2), chord(second, duration / 2, duration)]


class FakeSeparator:
    name = "fake"

    def __init__(self, ratio: float = 0.5, error: Exception | None = None) -> None:
        self.ratio, self.error = ratio, error

    def available(self) -> tuple[bool, str | None]:
        return True, None

    def separate(self, mix: Path, out_dir: Path, progress=None) -> Stems:  # type: ignore[no-untyped-def]
        if self.error:
            raise self.error
        progress(1.0)
        return Stems(out_dir / "vocals.wav", out_dir / "instrumental.wav", self.ratio)


class FakeTranscriber:
    name = "fake"
    heard: str | None = None

    def available(self) -> tuple[bool, str | None]:
        return True, None

    def transcribe(self, audio_path: str, duration: float, language=None, progress=None) -> Lyrics:  # type: ignore[no-untyped-def]
        self.heard = Path(audio_path).stem
        return Lyrics(language or "ro", 0.9, [line("salut lume", 1)], self.name)


@needs_ffmpeg
class TestPipeline:
    def run(self, tmp_path: Path, options: PipelineOptions, separator: FakeSeparator | None = None):  # type: ignore[no-untyped-def]
        source = tmp_path / "source.wav"
        source.write_bytes(synth_progression(1.0))
        self.recognizer, self.transcriber, self.progress = FakeRecognizer(), FakeTranscriber(), []
        return pipeline.run(
            self.recognizer, source, tmp_path, options, lambda s, p: self.progress.append((s, p)), None, separator or FakeSeparator(), self.transcriber,
            lambda _: rhythm.build([i * 0.5 for i in range(8)], [0, 2], "fake"),
        )

    def test_lyrics_come_from_the_voice_and_chords_from_the_mix(self, tmp_path: Path) -> None:
        result = self.run(tmp_path, PipelineOptions())
        assert self.recognizer.sources == ["mix"] and self.transcriber.heard == "vocals"
        assert result.lyrics and result.lyrics.lines[0].text == "salut lume"
        values = [p for _, p in self.progress]
        assert values == sorted(values) and values[-1] < 1

    def test_comparison_reports_agreement(self, tmp_path: Path) -> None:
        result = self.run(tmp_path, PipelineOptions(lyrics=False, compare=True, chord_source="instrumental"))
        assert self.recognizer.sources == ["instrumental", "mix"]
        assert result.comparison and result.comparison.source == "mix" and result.comparison.agreement == 0.5

    def test_chords_only_skips_separation(self, tmp_path: Path) -> None:
        result = self.run(tmp_path, PipelineOptions(lyrics=False), FakeSeparator(error=RuntimeError("must not run")))
        assert result.warnings == [] and "separating" not in {s for s, _ in self.progress}

    def test_failed_separation_falls_back_to_the_mix(self, tmp_path: Path) -> None:
        result = self.run(tmp_path, PipelineOptions(chord_source="instrumental"), FakeSeparator(error=AnalyzerUnavailable("lipsă")))
        assert result.chord_source == "mix" and self.transcriber.heard == "mix" and any("lipsă" in w for w in result.warnings)

    def test_instrumental_music_gets_no_invented_lyrics(self, tmp_path: Path) -> None:
        result = self.run(tmp_path, PipelineOptions(), FakeSeparator(ratio=0.01))
        assert result.lyrics is None and self.transcriber.heard is None and any("voce" in w for w in result.warnings)


# ----------------------------------------------------------------------------- jobs and API


def upload(client, **data):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/audio/analyze", files={"file": ("melodie.wav", synth_progression(1.0), "audio/wav")},
        data={"rights_confirmed": "true", "method": "chroma_template_hmm", **data},
    )


class TestJobs:
    @pytest.fixture()
    def slow_worker(self, monkeypatch):  # type: ignore[no-untyped-def]
        """A real child process that reports progress and then hangs."""
        script = "import json,time; print(json.dumps({'stage':'chords','progress':0.5}), flush=True); time.sleep(120)"
        original = subprocess.Popen

        def popen(command, **kwargs):  # type: ignore[no-untyped-def]
            return original([sys.executable, "-c", script] if "app.audio.worker" in command else command, **kwargs)

        monkeypatch.setattr(runner.subprocess, "Popen", popen)

    def test_cancel_stops_the_process_and_deletes_the_audio(self, make_client, agent, slow_worker, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        import threading

        from app import worker_agent
        from app.core.config import get_settings

        monkeypatch.setattr(worker_agent, "CHECK_SECONDS", 0.3)
        client, other = make_client(), make_client()
        register(client, "ana")
        register(other, "ion")
        job_id = upload(client).json()["id"]
        thread = threading.Thread(target=agent.process_one)
        thread.start()
        for _ in range(200):
            if client.get(f"/api/audio/jobs/{job_id}").json()["stage"] == "chords":
                break
            time.sleep(0.05)
        process = next(iter(agent._running)).process
        assert other.post(f"/api/audio/jobs/{job_id}/cancel").status_code == 404
        assert upload(client).json()["id"] == job_id  # the same analysis is not started twice
        job = client.post(f"/api/audio/jobs/{job_id}/cancel").json()
        assert (job["status"], job["stage"]) == ("failed", "cancelled")  # at once, for the user
        thread.join(20)  # the worker learns it at its next progress report and stops
        assert not thread.is_alive() and process.poll() is not None
        assert list(get_settings().tmp_dir.glob("*")) == [] and list(get_settings().audio_store_dir.glob("*")) == []

    def test_finished_analysis_is_reused_by_its_owner_only(self, make_client, agent) -> None:  # type: ignore[no-untyped-def]
        client, other = make_client(), make_client()
        register(client, "ana")
        register(other, "ion")
        first = upload(client).json()
        assert agent.process_one()
        assert client.get(f"/api/audio/jobs/{first['id']}").json()["status"] == "done"
        again = upload(client)
        assert again.status_code == 200 and again.json()["id"] == first["id"] and again.json()["reused"]
        for response in (upload(client, force="true"), upload(other), upload(client, lyrics="false")):
            assert response.status_code == 202 and response.json()["id"] != first["id"]
            assert agent.process_one()

    def test_options_are_validated(self, client, agent) -> None:  # type: ignore[no-untyped-def]
        register(client)
        assert upload(client, language="xx").status_code == 400
        assert upload(client, lyrics_model="../../evil").status_code == 422
        assert upload(client, chord_source="other").status_code == 422

    def test_folder_outside_tmp_is_never_removed(self, tmp_path: Path) -> None:
        runner.remove_folder(tmp_path)
        assert tmp_path.exists()


class TestSheetApi:
    def test_build_and_transpose(self, client) -> None:  # type: ignore[no-untyped-def]
        body = {"events": [{"chord": "Am", "start": 10, "end": 12}], "lines": [{"text": "salut lume", "start": 10, "end": 12}], "semitones": 2}
        assert client.post("/api/audio/sheet", json=body).status_code == 401
        register(client)
        result = client.post("/api/audio/sheet", json=body).json()
        assert result["text"].startswith("[00:10.00] Am\n") and result["view"]["lines"][0]["text"] == "Bm" and result["view"]["lines"][1]["time"] == 10
        assert client.post("/api/audio/sheet", json={"events": [{"chord": "Hzz", "start": 0, "end": 1}]}).status_code == 422

    def test_timeline_correction_updates_the_sheet(self, client) -> None:  # type: ignore[no-untyped-def]
        register(client)
        payload = arrangement_payload(
            tablature_content="[00:10.00] Am  F\n[00:10.00] salut lume\n",
            chord_events=[{"chord_name": "Am", "start_time_seconds": 10}, {"chord_name": "N", "start_time_seconds": 11}, {"chord_name": "F", "start_time_seconds": 12}],
        )
        saved = client.post("/api/arrangements", json=payload).json()
        events = [{"chord_name": c, "start_time_seconds": t} for c, t in (("A7", 10), ("N", 11), ("F", 12))]
        url = f"/api/arrangements/{saved['id']}/chord-events"
        updated = client.put(url, json={"expected_version": 1, "chord_events": events, "change_summary": "corecție"}).json()
        assert updated["tablature_content"] == "[00:10.00] A7  F\n[00:10.00] salut lume\n"
        # With a different number of chords the author's text is left alone.
        fewer = client.put(url, json={"expected_version": 2, "chord_events": events[:1], "change_summary": "mai puține"}).json()
        assert fewer["tablature_content"] == updated["tablature_content"]


def test_oembed_metadata() -> None:
    import httpx

    from app.services.youtube import fetch_oembed

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "www.youtube.com"
        if "missing" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, content=json.dumps({"title": "Artist - Piesa", "author_name": "Canal", "thumbnail_url": "https://i.ytimg.com/x.jpg"}))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        found = fetch_oembed("dQw4w9WgXcQ", client)
        assert found and (found.title, found.channel) == ("Artist - Piesa", "Canal")
        assert fetch_oembed("missing0000", client) is None


@pytest.mark.models
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
# The lowest note of the synthetic F chord is A, so a model that knows inversions must say F/A.
@pytest.mark.parametrize(("method", "expected"), [("lv_chordia", ["C", "Am", "F/A", "G"]), ("btc", ["C", "Am", "F", "G"])])
def test_real_models_on_known_chords(tmp_path: Path, method: str, expected: list[str], monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Real inference. Run with: pytest -m models (needs requirements-ml.txt and downloaded models)."""
    from app.audio.registry import analyze_audio
    from app.core.config import PROJECT_ROOT, get_settings

    monkeypatch.setattr(get_settings(), "models_dir_override", PROJECT_ROOT / "data" / "models")
    path = tmp_path / "song.wav"
    path.write_bytes(synth_progression())
    result = analyze_audio(str(path), method=method, options=PipelineOptions(lyrics=False))
    assert [e.chord for e in result.events if e.chord != "N"] == expected
    assert result.key in ("C", "Am")
