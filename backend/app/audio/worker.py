"""Analysis worker process: `python -m app.audio.worker <job.json>`.

Each analysis runs in its own process so that it can be cancelled at any moment, returns all
model memory to the system when it ends, and cannot take the API down with it.

Protocol: one JSON object per line on stdout, {"stage", "progress"} while working, then
{"result": <file>} or {"error": <message for the user>}. Logs go to stderr. The process
also exits when the server does, so it never outlives it.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path


def _exit_with_server(pid: int) -> None:
    """Wait for the server process to end, then stop this one."""
    # Not done by reading stdin: on Windows a pending read on that pipe blocks native
    # libraries that query the standard handles while they load.
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if handle:
            kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
    else:
        while os.getppid() == pid:
            time.sleep(1)
    os._exit(3)


def main() -> int:
    channel = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    workdir = Path(sys.argv[1]).parent
    threading.Thread(target=_exit_with_server, args=(job["server_pid"],), daemon=True).start()
    sys.stdout = sys.stderr  # libraries that print must not corrupt the protocol
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    def send(**message: object) -> None:
        channel.write(json.dumps(message, ensure_ascii=False) + "\n")
        channel.flush()

    from app.audio.pipeline import PipelineOptions
    from app.audio.registry import analyze_audio
    from app.audio.types import AnalyzerUnavailable, AudioDecodeError

    try:
        result = analyze_audio(
            job["audio"],
            method=job["method"],
            progress=lambda stage, value: send(stage=stage, progress=round(value, 3)),
            max_seconds=job["max_seconds"],
            options=PipelineOptions(**job["options"]),
            workdir=workdir,
        )
    except (AudioDecodeError, AnalyzerUnavailable) as exc:
        send(error=str(exc))
        return 1
    except MemoryError:
        send(error="Memorie insuficientă pentru analiză. Închide alte programe sau dezactivează separarea vocii.")
        return 1
    except Exception as exc:
        logging.getLogger("chordcraft.audio").exception("Analysis failed")
        # PyTorch and CTranslate2 report exhausted memory as RuntimeError.
        if "alloc" in str(exc).lower() and "memory" in str(exc).lower():
            send(error="Memorie insuficientă pentru analiză. Închide alte programe sau dezactivează separarea vocii.")
        else:
            send(error="Eroare internă în timpul analizei.")
        return 1
    output = workdir / "result.json"
    output.write_text(json.dumps(result.to_dict(), ensure_ascii=False), encoding="utf-8")
    send(result=output.name)
    return 0


if __name__ == "__main__":
    code = main()
    sys.stderr.flush()
    os._exit(code)  # skip slow interpreter teardown of the ML runtimes
