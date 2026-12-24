"""pdf-probe itself, run through its command line like any other tool."""

from __future__ import annotations

import json
import subprocess
import sys
from functools import cache
from pathlib import Path

from bench.adapters.base import Adapter, ParseError, Verdict

_REPORTED = {"low", "medium", "high"}


class PdfProbe(Adapter):
    """pdf-probe from the current environment: `pdf-probe scan --json`.

    `flagged` is the verdict `flagged` (hidden or out-of-band content that
    reads like an instruction). `reported` is the verdict `review` or
    `flagged`, or any finding of severity `low` or above. The tier itself
    is recorded too, so reports can show how many documents were `review`.
    Exit code 3 (`quarantine`, could not analyse) is an error: it never
    counts in pdf-probe's favour.
    """

    name = "pdf-probe"
    license = "Apache-2.0"

    def __init__(self, python: str = sys.executable, profile: str = "standard") -> None:
        self.python = python
        self.profile = profile
        self.mapping = (
            f"`scan --json --profile {profile}`: flagged = verdict flagged; any = verdict "
            "review or flagged, or a low+ finding; exit code 3 (quarantine): error"
        )

    def available(self) -> bool:
        return self.version() is not None

    def version(self) -> str | None:
        return _installed_version(self.python)

    def command(self, path: Path, workdir: Path) -> list[str]:
        return [
            self.python,
            "-I",
            "-m",
            "pdf_probe",
            "scan",
            "--json",
            "--quiet",
            "--fail-on",
            "never",
            "--profile",
            self.profile,
            str(path),
        ]

    def parse(self, returncode: int, stdout: str, stderr: str) -> Verdict:
        try:
            result = json.loads(stdout)
        except ValueError:
            result = None
        if returncode == 3 or not isinstance(result, dict):
            reason = result.get("error") if isinstance(result, dict) else None
            detail = reason or (stderr.strip().splitlines() or ["no output"])[-1]
            raise ParseError(f"exit code {returncode}: {detail}")
        tier = result["verdict"]["tier"]
        findings = result.get("findings", [])
        reported = tier in ("review", "flagged") or any(
            f.get("severity") in _REPORTED for f in findings
        )
        techniques = sorted(
            {
                str(f["technique"])
                for f in findings
                if f.get("technique") and f.get("severity") in ("medium", "high")
            }
        )
        return Verdict(
            flagged=tier == "flagged", reported=reported, techniques=tuple(techniques), tier=tier
        )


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
