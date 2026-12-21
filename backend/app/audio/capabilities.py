"""What this machine can analyse. A worker reports it to the API when it starts.

The API server itself does not need the audio libraries or the models: it learns what is
available from the workers' reports.
"""

from __future__ import annotations

from typing import Any

from app.audio.lyrics import WhisperTranscriber
from app.audio.registry import ANALYZERS, RECOGNIZERS, default_method
from app.audio.separation import DemucsSeparator
from app.audio.validation import accepted_extensions


def local_capabilities() -> dict[str, Any]:
    default = default_method()
    methods = []
    for name, analyzer in ANALYZERS.items():
        ok, reason = analyzer.available()
        m = analyzer.method
        methods.append(
            {
                "name": name, "version": m.version, "kind": m.kind, "description": m.description,
                "confidence_meaning": m.confidence_meaning, "available": ok, "unavailable_reason": reason,
                "default": name == default, "pipeline": name in RECOGNIZERS,
            }
        )
    separation, lyrics = DemucsSeparator().available(), WhisperTranscriber().available()
    return {
        "methods": methods,
        "separation": {"available": separation[0], "reason": separation[1]},
        "lyrics": {"available": lyrics[0], "reason": lyrics[1]},
        "lyrics_models": list(WhisperTranscriber.MODELS),
        "extensions": accepted_extensions(),
    }
