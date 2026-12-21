# Audio analysis engine

Turns an audio file the user has the right to process into timed chords, lyrics, beats, tempo and key, then into an editable ChordCraft sheet that follows playback.

## Flow

```
upload ─► ingest ─► separation ─► rhythm ─► chords ─► (comparison) ─► lyrics ─► result ─► editor ─► private draft
          FFmpeg     Demucs       beat_this  lv-chordia / BTC          Whisper    JSON      sync.build_sheet
```

| Module (`backend/app/audio/`) | Responsibility |
|---|---|
| `validation.py`, `ingest.py` | Extension and content checks; FFmpeg conversion to 44.1 kHz stereo PCM WAV. Protocols and demuxers are allow-listed, so a disguised playlist cannot read other files or the network |
| `separation.py` | `Separator` interface; Demucs `htdemucs`, processed in 60 s blocks to limit memory |
| `rhythm.py`, `keys.py` | Beats, downbeats, metre, tempo changes, chord-to-beat alignment; key from the recognized chords; note spelling that fits the key |
| `chords_lv.py`, `chords_btc.py`, `baseline.py` | `ChordRecognizer` implementations |
| `lyrics.py` | `Transcriber` interface; faster-whisper with word timestamps, line splitting, removal of repetition loops |
| `sync.py` | Places each chord above the word being sung and writes the sheet text |
| `pipeline.py` | Runs the stages. A failed optional stage becomes a warning; the rest of the result is kept |
| `worker.py`, `runner.py` | One separate, low-priority process per analysis: real progress, cancel, time limit, cleanup |
| `queue.py`, `store.py`, `../worker_agent.py` | Queue in the database with leases, private audio store, and the worker that claims jobs over HTTPS (see [DEPLOYMENT.md](DEPLOYMENT.md)) |
| `registry.py` | Methods offered by the API. Register new recognizers here |

To use a GPU or a remote service, implement the same interface (`ChordRecognizer`, `Separator`, `Transcriber`) and register it or pass it to `pipeline.run`.

**Reuse.** The same file, options and pipeline version analysed again by the same user returns the stored result. Other users never see it.

**Cancel.** The worker process is killed, its folder is deleted, and the job is stored as `failed` with stage `cancelled` (the database has no separate status for it).

## Privacy and rights

- Uploads live under a random name in `data/tmp` and are deleted when the analysis ends, fails or is cancelled. No endpoint serves them.
- The browser keeps its own copy in IndexedDB so the recording can be played along with the sheet. It holds the 15 most recent files and can be emptied from the player.
- **YouTube is used only for playback**, through the official IFrame player, and for title/channel/thumbnail through oEmbed. Its API does not provide audio, so ChordCraft neither downloads nor analyses it. Upload the recording and use *Decalaj videoclip* if the video starts later or earlier than the file.
- Lyrics come only from transcribing the user's recording. Nothing is fetched from lyric sites. Publishing lyrics still requires confirming the right to do so.

## Timed sheets

A line of `tablature_content` may start with `[mm:ss.xx] `, as in LRC files. The tag is ignored by chord detection, transposition and rendering, and is returned as `SheetLine.time`. No database change was needed. The player links each chord in the sheet to the timeline only while both hold the same number of chords; otherwise only the line is followed. Correcting a chord on the timeline also updates the sheet.

## Why these models

Evaluated on Windows 11, Python 3.11, Ryzen 5 5500U, CPU only.

| Candidate | Outcome |
|---|---|
| lv-chordia 1.1.0 | **Default.** Best root and major/minor accuracy, recognizes inversions |
| BTC (large vocabulary) | **Available.** Faster; better sevenths on the held-out set |
| Classical estimator | Fallback that needs no models; major and minor only |
| Essentia | Rejected: AGPL-3.0, no Windows wheel |
| Chordino (Vamp), madmom | Rejected: no Windows wheel for Python 3.11; madmom's models are CC BY-NC-SA |

### Chord accuracy

[GuitarSet](https://zenodo.org/records/3371780) (real acoustic guitar, accompaniment takes, labelled chords), scored with `mir_eval`, before any chord is withheld. Parameters were chosen only on players 00–02.

| Held-out players 03–05, 30 takes | Root | Major/minor | Sevenths |
|---|---|---|---|
| lv-chordia | **0.767** | **0.747** | 0.447 |
| BTC | 0.716 | 0.701 | **0.567** |
| Classical estimator | 0.552 | 0.535 | 0.474 |

**Speed of chord changes** (complete pipeline, same takes; withheld time counts as wrong):

| | Seconds per chord | Root | Major/minor |
|---|---|---|---|
| All | 1.5–4.8 | 0.721 | 0.690 |
| Fastest third | 1.5–3.1 | **0.576** | **0.533** |
| Slowest third | 3.7–4.8 | 0.834 | 0.834 |

**Uncertain segments.** Below a confidence of 0.3 no chord is shown; the model's guess is only offered for review. On the development set such guesses had the right root 53% of the time, and 42% on the held-out set. Withholding them raises the share of correct roots among displayed chords from 0.79 to 0.85 on the held-out set and hides 13% of the labelled time there (3% on the development set). BTC's threshold (0.35) has not been calibrated this way.

**Full songs** by Josh Woodward. California Lullabye is aligned with the author's chart. For the other three, the figure is only the share of time spent on chords that appear in the author's chart, a weaker check.

| Song | Type | lv, full mix | lv, instrumental | BTC, full mix |
|---|---|---|---|---|
| California Lullabye | pop rock | 0.900 | 0.898 | 0.917 |
| Let It In | piano and voice | 0.925 | 0.918 | 0.962 |
| Cherubs | pop | 0.974 | 0.971 | 0.985 |
| I Want to Destroy Something Beautiful | distorted rock | 0.880 | 0.892 | 0.925 |

Removing the voice did not improve chords consistently, so chords are estimated from the full mix by default. The instrumental can be selected or compared. On these four songs BTC scored slightly higher than the default, so it is worth trying on studio recordings.

### Rhythm and key (GuitarSet)

| | beat_this | librosa |
|---|---|---|
| Beat F-measure | **0.879** | 0.48 |
| Tempo within 4% | **0.722** | 0.50 |

Downbeat F-measure is 0.843. Key derived from the chords was right on 18 of 18 development takes, against 10 of 18 for the chromagram method.

### Lyrics

Share of the author's words found in the right order, English only:

| Song | Whisper small, separated voice | small, full mix | large-v3-turbo, separated voice |
|---|---|---|---|
| Let It In | 0.93 | 0.45 | 0.95 |
| Cherubs | 0.89 | 0.09 | 0.96 |
| I Want to Destroy… | 0.65 | 0.06 | 0.63 |
| California Lullabye | 0.91 | 0.20 | 0.94 |

This is why the voice is separated first. `large-v3-turbo` takes about 3–4 times longer to transcribe.

### Time and memory

Default options through the API, measured in the worker process:

| Song length | Total | Of which separation | Peak memory |
|---|---|---|---|
| 228 s | 266 s | 205 s | 1.27 GB |
| 242 s | 280 s | 210 s | 1.33 GB |
| 256 s | 289 s | 210 s | 1.24 GB |

Chords without lyrics take about 0.2 × the song length. All memory returns when the process ends.

## Known limitations

- Results are estimates. Fast chord changes are the weakest case; check the result before relying on it.
- Tempo can be reported at half or double the felt speed. The editor has a button for each. 6/8 and 3/4 may be confused.
- Extensions (9, 11, 13), altered chords and the exact seventh are less reliable than root and major/minor.
- Sung word times can be off by a few tenths of a second, more on long held notes. Shouted or heavily distorted vocals are transcribed poorly.
- Transcription was not measured on Romanian songs.
- The tests cover solo guitar takes and four songs by one artist. They do not predict accuracy for every genre.
- The video offset and the stored recording belong to one browser and are not synced between devices.
- Analyses run one at a time by default (`CHORDCRAFT_ANALYSIS_WORKERS`). Allow about 1.5 GB of free RAM for each.

## Installation

`scripts/setup.ps1` installs everything; `-SkipModels` keeps only the classical estimator. FFmpeg must be on `PATH` (`winget install Gyan.FFmpeg`). Manually:

```powershell
cd backend
.\.venv\Scripts\python -m pip install -r requirements-ml.txt
.\.venv\Scripts\python -m app.cli download-models                  # add --high-accuracy for large-v3-turbo
.\.venv\Scripts\python -m pytest -m models                          # real inference
```

Models are stored in `data/models` (`CHORDCRAFT_MODELS_DIR` to change it).

## Licences

| Component | Licence |
|---|---|
| lv-chordia, BTC, Demucs, beat_this, faster-whisper, Whisper weights | MIT |
| PyTorch, torchaudio | BSD-3-Clause |
| soxr, lameenc | LGPL |
| PyAV | BSD; its wheel bundles FFmpeg with x264 and x265, which are GPL |
| FFmpeg | LGPL or GPL, depending on the build. ChordCraft runs the installed program and does not include it |

Nothing here restricts running ChordCraft yourself. Before distributing a packaged application that includes these files, review the GPL and LGPL obligations. The BTC network code in `audio/vendor/btc.py` keeps its original notice. The older weight files use Python's pickle format, so they are loaded only if their SHA-256 matches the version that was inspected.

Test recordings are not part of the repository: GuitarSet (Xi et al., CC BY 4.0) and songs by [Josh Woodward](https://www.joshwoodward.com) (CC BY 4.0).
