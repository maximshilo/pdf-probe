"""Running the analysis of an untrusted PDF in a separate, limited process.

pdfium is C++, and a hostile file can crash it, hang it, or make it
allocate without bound. So the parse runs in a fresh Python process
(`python -P -m pdf_probe.sandbox`) under a wall-clock timeout and, where
the operating system supports it, a memory limit (`RLIMIT_AS` on Linux;
macOS and Windows don't enforce one). Whatever goes wrong in the child (a
crash, a hang, an exception, running out of memory) comes back as one line
explaining why the file couldn't be analysed, never as a result that looks
clean.

The request (including any password) goes to the child on stdin, not on
the command line, where other users could see it. `-P` keeps the current
directory off the child's import path, so a file such as `json.py` sitting
next to untrusted downloads is never imported. The answer comes back as
JSON on stdout, which the parent parses strictly; nothing from the child is
ever unpickled, so even a child taken over by a hostile file couldn't run
code in the parent. The parent reads that answer as it arrives and kills
the child the moment it exceeds `MAX_RESULT_BYTES`, so such a child can't
make the parent buffer more than that either.
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import IO, Any

MAX_RESULT_BYTES = 256 * 1024 * 1024
# The child stops itself this long after the parent's timeout, in case the
# parent was killed before it could kill the child.
DEADLINE_GRACE = 5.0
_WATCHDOG_EXIT = 70


@dataclass(frozen=True)
class Outcome:
    """The child's JSON answer, or the reason there is none."""

    value: Any = None
    error: str | None = None


class AnalysisFailed(Exception):
    """A failure with a message meant for the user."""


def run_isolated(
    task: str,
    request: dict[str, Any],
    *,
    timeout: float,
    memory: int | None,
    max_bytes: int | None = None,
) -> Outcome:
    """Run `task` (`scan`, `inspect`, `crops` or `flatten`) on `request` in a fresh process.

    At most `max_bytes` (default `MAX_RESULT_BYTES`) of the answer are ever
    held in memory: a child that sends more is killed as soon as it does."""
    limit = MAX_RESULT_BYTES if max_bytes is None else max_bytes
    message = json.dumps(
        {"task": task, "request": request, "memory": memory, "deadline": timeout + DEADLINE_GRACE}
    ).encode("utf-8")
    try:
        process = subprocess.Popen(
            _command(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        return Outcome(error=f"couldn't start the analysis process ({exc.strerror or exc})")
    assert process.stdin is not None and process.stdout is not None
    reader = BoundedReader(process.stdout, limit, on_overflow=process.kill)
    writer = threading.Thread(target=send, args=(process.stdin, message), daemon=True)
    reader.start()
    writer.start()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        reader.join()
        return Outcome(error=f"the analysis timed out after {timeout:g} s")
    reader.join()
    if reader.overflowed:
        return Outcome(error="the analysis sent back more data than allowed")
    stdout = reader.data
    if process.returncode != 0 or not stdout:
        return Outcome(error=_died(process.returncode))
    try:
        answer = json.loads(stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return Outcome(error="the analysis sent back a malformed answer")
    if not isinstance(answer, dict) or set(answer) not in ({"ok"}, {"error"}):
        return Outcome(error="the analysis sent back a malformed answer")
    if "error" in answer:
        return Outcome(error=" ".join(str(answer["error"]).split()))
    return Outcome(value=answer["ok"])


class BoundedReader(threading.Thread):
    """Reads a pipe to its end in the background, keeping at most `limit`
    bytes. Past that it stops keeping data, calls `on_overflow` (which kills
    the writer) and drains the rest, so the writer never blocks on a full
    pipe while it is being killed."""

    CHUNK = 1 << 16

    def __init__(
        self, pipe: IO[bytes], limit: int, on_overflow: Callable[[], None] = lambda: None
    ) -> None:
        super().__init__(daemon=True)
        self._pipe = pipe
        self._limit = limit
        self._on_overflow = on_overflow
        self._chunks: list[bytes] = []
        self.kept = 0
        self.overflowed = False

    @property
    def data(self) -> bytes:
        return b"".join(self._chunks)

    def run(self) -> None:
        try:
            while chunk := self._pipe.read1(self.CHUNK):  # type: ignore[attr-defined]
                if self.overflowed:
                    continue
                if self.kept + len(chunk) > self._limit:
                    self.overflowed = True
                    self._chunks.clear()
                    self.kept = 0
                    self._on_overflow()
                    continue
                self._chunks.append(chunk)
                self.kept += len(chunk)
        except (OSError, ValueError):
            pass
        finally:
            self._pipe.close()


def send(pipe: IO[bytes], message: bytes) -> None:
    """Write `message` to a child's stdin and close it. A child that dies (or never reads)
    breaks the pipe; its exit status says why, so that isn't an error here."""
    try:
        pipe.write(message)
        pipe.close()
    except (OSError, ValueError):
        pass


def _command() -> list[str]:
    return [sys.executable, "-P", "-m", "pdf_probe.sandbox"]


def _died(returncode: int) -> str:
    if returncode < 0:
        try:
            name = signal.Signals(-returncode).name
        except ValueError:
            name = f"signal {-returncode}"
        return f"the analyser crashed ({name})"
    return f"the analyser stopped unexpectedly (exit code {returncode})"


def describe(exc: BaseException) -> str:
    """`exc` as one line: pdf-probe's own messages as they are, others with their type."""
    from pdf_probe.errors import PdfProbeError
    from pdf_probe.text import exception_reason, one_line

    if isinstance(exc, PdfProbeError | AnalysisFailed):
        return one_line(str(exc)) or type(exc).__name__
    return exception_reason(exc)


def _limit_memory(memory: int | None) -> None:
    if memory is None or not sys.platform.startswith("linux"):
        return
    import resource

    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = memory if hard == resource.RLIM_INFINITY else min(memory, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))


def _watchdog(deadline: float | None) -> None:
    """Exit after `deadline` seconds, whatever the analysis is doing."""
    if deadline is None:
        return
    import os
    import threading

    timer = threading.Timer(float(deadline), os._exit, args=(_WATCHDOG_EXIT,))
    timer.daemon = True
    timer.start()


def main() -> None:
    """The child: read the request, run it, write one JSON answer."""
    message = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    _limit_memory(message.get("memory"))
    _watchdog(message.get("deadline"))
    answer: dict[str, Any]
    try:
        from pdf_probe import api

        handler = {
            "scan": api.analyse_request,
            "inspect": api.model_request,
            "crops": api.crops_request,
            "flatten": api.flatten_request,
        }[message["task"]]
        answer = {"ok": handler(message["request"])}
    except MemoryError:
        answer = {"error": "the analysis ran out of memory"}
    except Exception as exc:
        answer = {"error": describe(exc)}
    try:
        # The parent parses this strictly and never shows it: not an output (D-045).
        data = json.dumps(answer, ensure_ascii=False).encode("utf-8")
    except (UnicodeEncodeError, ValueError, TypeError) as exc:
        error = f"the analysis couldn't write its answer ({describe(exc)})"
        data = json.dumps({"error": error}).encode("utf-8")
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
