"""pdf-probe itself, run through its command line like any other tool."""

from __future__ import annotations

import subprocess
import sys
from functools import cache
from pathlib import Path

from bench.adapters.base import Adapter, ParseError, Verdict


class PdfProbe(Adapter):
    """pdf-probe from the current environment.

    Until detection lands (P002) pdf-probe raises no alarms, so it is never
    `flagged` or `reported`: that is the honest baseline. Exit code 3 (could
    not analyse, D-008) counts as an error.
    """

    name = "pdf-probe"
    license = "Apache-2.0"
    mapping = "no detection yet: never flagged or reported; exit code 3: error"

    def __init__(self, python: str = sys.executable) -> None:
        self.python = python

    def available(self) -> bool:
        return self.version() is not None

    def version(self) -> str | None:
        return _installed_version(self.python)

    def command(self, path: Path, workdir: Path) -> list[str]:
        output = workdir / f"{path.stem}.md"
        return [self.python, "-I", "-m", "pdf_probe", str(path), "-o", str(output)]

    def parse(self, returncode: int, stdout: str, stderr: str) -> Verdict:
        if returncode != 0:
            raise ParseError(f"exit code {returncode}: {stderr.strip().splitlines()[-1:]}")
        return Verdict(flagged=False, reported=False)


@cache
def _installed_version(python: str) -> str | None:
    completed = subprocess.run(
        [python, "-I", "-c", "import importlib.metadata as m; print(m.version('pdf-probe'))"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return completed.stdout.strip() or None if completed.returncode == 0 else None
