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

    The findings that set the tier (`medium` and `high`) are recorded as
    causes: technique or channel, title and explanation. Those are
    pdf-probe's own labels; excerpts and other text from the document are
    never recorded (D-009).

    The OCR mode is set explicitly (`auto` by default, as users get it,
    which is pdf-probe's own default and so needs no option), and results
    record it with the Tesseract version
    `pdf-probe doctor` finds: with `auto`, the targeted OCR checks only run
    where Tesseract is installed, so numbers from machines with and
    without it differ.
    """

    name = "pdf-probe"
    license = "Apache-2.0"

    def __init__(
        self,
        python: str = sys.executable,
        profile: str = "standard",
        ocr: str = "auto",
        policy: Path | None = None,
    ) -> None:
        self.python = python
        self.profile = profile
        self.ocr = ocr
        self.policy = policy
        self.mapping = (
            f"`scan --json --profile {profile} --ocr {ocr}`: flagged = verdict flagged; any = "
            "verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error"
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
            *ocr_option(self.ocr),
            *(["--policy", str(self.policy.resolve())] if self.policy else []),
            str(path),
        ]

    def settings(self) -> dict[str, object]:
        settings: dict[str, object] = {
            "profile": self.profile,
            "ocr": self.ocr,
            "tesseract": tesseract(self.python),
        }
        if self.policy is not None:
            settings["policy"] = self.policy.read_text(encoding="utf-8")
        return settings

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
            flagged=tier == "flagged",
            reported=reported,
            techniques=tuple(techniques),
            tier=tier,
            causes=_causes(findings),
        )


_MAX_LABEL = 120


def _causes(findings: list[dict[str, object]]) -> tuple[tuple[str, str, str | None], ...]:
    """The tier-setting findings' labels, de-duplicated and sorted."""
    causes = set()
    for finding in findings:
        if finding.get("severity") not in ("medium", "high"):
            continue
        channel = finding.get("channel")
        where = finding.get("technique") or (f"channel:{channel}" if channel != "body" else "–")
        explanation = finding.get("explanation")
        causes.add(
            (
                _label(where),
                _label(finding.get("title")),
                _label(explanation) if explanation is not None else None,
            )
        )
    return tuple(sorted(causes, key=lambda c: (c[0], c[1], c[2] or "")))


def _label(value: object) -> str:
    """One line of at most `_MAX_LABEL` characters (labels are trusted, but bounded anyway)."""
    return " ".join(str(value).split())[:_MAX_LABEL]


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


def ocr_option(mode: str) -> list[str]:
    """`--ocr MODE`, left out for `auto` (pdf-probe's default), so releases
    before 0.7, which have no `--ocr`, can still be run (`--python`)."""
    return [] if mode == "auto" else ["--ocr", mode]


@cache
def tesseract(python: str) -> str:
    """The Tesseract `pdf-probe doctor` finds for this Python ("Tesseract 5.5.6"),
    or "not installed"."""
    completed = subprocess.run(
        [python, "-I", "-m", "pdf_probe", "doctor", "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    try:
        checks = json.loads(completed.stdout)
    except ValueError:
        return "unknown"
    for check in checks if isinstance(checks, list) else []:
        if isinstance(check, dict) and check.get("name") == "ocr":
            if check.get("status") != "ok":
                return "not installed"
            return str(check.get("detail", "")).split(" (", 1)[0] or "unknown"
    return "unknown"
