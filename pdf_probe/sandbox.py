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
code in the parent.
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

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
    task: str, request: dict[str, Any], *, timeout: float, memory: int | None
) -> Outcome:
    """Run `task` (`scan` or `inspect`) on `request` in a fresh process."""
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
    try:
        stdout, _ = process.communicate(message, timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        return Outcome(error=f"the analysis timed out after {timeout:g} s")
    if len(stdout) > MAX_RESULT_BYTES:
        return Outcome(error="the analysis sent back more data than allowed")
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

    message = " ".join(str(exc).split())
    if isinstance(exc, PdfProbeError | AnalysisFailed):
        return message or type(exc).__name__
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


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
        }[message["task"]]
        answer = {"ok": handler(message["request"])}
    except MemoryError:
        answer = {"error": "the analysis ran out of memory"}
    except Exception as exc:
        answer = {"error": describe(exc)}
    sys.stdout.buffer.write(json.dumps(answer, ensure_ascii=False).encode("utf-8"))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
