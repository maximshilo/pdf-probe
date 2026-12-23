"""Adapters for the competing detectors (see bench/tools.toml for the pins).

Each parser was written against the tool's real JSON output at the pinned
version. The verdict mappings are documented in bench/README.md.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bench.adapters.base import ParseError, Verdict
from bench.adapters.venv_tool import VenvTool


def _json(stdout: str) -> Any:
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ParseError(f"output is not JSON ({exc.msg})") from exc


class Palimpsesto(VenvTool):
    name = "palimpsesto"
    license = "Apache-2.0"
    script = "palimpsesto"
    mapping = (
        "flagged: verdict `flagged`; reported: verdict `review` or `flagged`, or any finding; "
        "verdict `error`: error"
    )

    def command(self, path: Path, workdir: Path) -> list[str]:
        return [*self.base_command(), "scan", "--format", "json", "--quiet", str(path)]

    def parse(self, returncode: int, stdout: str, stderr: str) -> Verdict:
        report = _json(stdout)
        if isinstance(report, list):
            if len(report) != 1:
                raise ParseError(f"expected one document in the report, got {len(report)}")
            report = report[0]
        verdict = report.get("verdict")
        if verdict == "error" or verdict not in ("clean", "review", "flagged"):
            raise ParseError(f"palimpsesto verdict {verdict!r}: {report.get('warnings')}")
        findings = report.get("findings") or []
        techniques = sorted(
            {
                c["technique"]
                for f in findings
                for c in f.get("concealments") or []
                if "technique" in c
            }
        )
        return Verdict(
            flagged=verdict == "flagged",
            reported=verdict != "clean" or bool(findings),
            techniques=tuple(techniques),
        )


class PromptGuard(VenvTool):
    name = "prompt-guard"
    license = "MIT"
    script = "prompt-guard"
    # Its own alarm: `--strict` exits non-zero on these severities.
    ALARM = frozenset({"high", "medium", "suspect"})
    mapping = (
        "flagged: any finding of severity high, medium or suspect (what its `--strict` mode "
        "fails on); reported: any finding; an unscannable file: error"
    )

    def command(self, path: Path, workdir: Path) -> list[str]:
        return [*self.base_command(), "scan", "--format", "json", str(path)]

    def parse(self, returncode: int, stdout: str, stderr: str) -> Verdict:
        report = _json(stdout)
        if report.get("unscannable_count"):
            raise ParseError(f"unscannable: {report.get('unscannable')}")
        findings = report.get("findings") or []
        severities = {str(f.get("severity", "")).lower() for f in findings}
        return Verdict(
            flagged=bool(severities & self.ALARM),
            reported=bool(findings),
            techniques=tuple(sorted({str(f.get("channel")) for f in findings})),
        )


class Pif(VenvTool):
    """pif is AGPL-licensed: run as an external process only, never imported (D-003)."""

    name = "pif"
    license = "AGPL-3.0-or-later"
    script = "pif"
    mapping = (
        "flagged: `max_severity` high (its default `--fail-on high`); reported: any finding; "
        "a non-empty `errors` list without findings: error"
    )

    def command(self, path: Path, workdir: Path) -> list[str]:
        return [*self.base_command(), "scan", "--format", "json", "--quiet", str(path)]

    def parse(self, returncode: int, stdout: str, stderr: str) -> Verdict:
        reports = _json(stdout)
        if not isinstance(reports, list) or len(reports) != 1:
            raise ParseError("expected a list with one document")
        report = reports[0]
        findings = report.get("findings") or []
        if report.get("errors") and not findings:
            raise ParseError(f"pif errors: {report['errors']}")
        techniques = sorted({t for f in findings for t in f.get("techniques") or []})
        return Verdict(
            flagged=report.get("max_severity") == "high",
            reported=bool(findings),
            techniques=tuple(techniques),
        )
