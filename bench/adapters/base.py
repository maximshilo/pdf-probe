"""The common interface for every detector under benchmark.

An adapter turns one tool into the same yes/no answers about one document,
so tools can be compared on equal terms:

- `flagged`: the tool's own alarm at its default threshold, the answer a
  user who just runs it would act on;
- `reported`: the tool reported anything at all, at any severity.

Every tool runs as a separate process, with the document's path as an
argument. Tools are never imported: some are AGPL (D-003), and a crash or
hang in one mustn't take the harness down.
"""

from __future__ import annotations

import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

RAW_LIMIT = 500


Cause = tuple[str, str, str | None]
"""(technique or channel, finding title, explanation) of a finding that set the tier."""


@dataclass(frozen=True)
class Verdict:
    """What an adapter parsed from one run of its tool."""

    flagged: bool
    reported: bool
    techniques: tuple[str, ...] = ()
    tier: str | None = None
    """The tool's own verdict tier, for tools that have tiers (pdf-probe)."""
    causes: tuple[Cause, ...] = ()
    """What set the tier: the tool's own trusted labels, never document text."""


@dataclass(frozen=True)
class DocResult:
    flagged: bool
    reported: bool
    seconds: float
    techniques: tuple[str, ...] = ()
    error: str | None = None
    timed_out: bool = False
    raw: str = field(default="", compare=False)
    tier: str | None = None
    causes: tuple[Cause, ...] = ()

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            "flagged": self.flagged,
            "reported": self.reported,
            "seconds": round(self.seconds, 3),
        }
        if self.techniques:
            data["techniques"] = list(self.techniques)
        if self.tier is not None:
            data["tier"] = self.tier
        if self.causes:
            data["causes"] = [list(cause) for cause in self.causes]
        if self.error is not None:
            data["error"] = self.error
            data["raw"] = self.raw
        if self.timed_out:
            data["timed_out"] = True
        return data

    @classmethod
    def from_json(cls, data: dict[str, object]) -> DocResult:
        techniques = data.get("techniques", [])
        error = data.get("error")
        tier = data.get("tier")
        causes = data.get("causes", [])
        return cls(
            flagged=bool(data["flagged"]),
            reported=bool(data["reported"]),
            seconds=float(str(data["seconds"])),
            techniques=tuple(str(t) for t in techniques) if isinstance(techniques, list) else (),
            error=str(error) if error is not None else None,
            timed_out=bool(data.get("timed_out", False)),
            raw=str(data.get("raw", "")),
            tier=str(tier) if tier is not None else None,
            causes=(
                tuple(
                    (str(c[0]), str(c[1]), str(c[2]) if c[2] is not None else None)
                    for c in causes
                    if isinstance(c, list) and len(c) == 3
                )
                if isinstance(causes, list)
                else ()
            ),
        )


class ParseError(Exception):
    """The tool's output wasn't what the adapter expects."""


class Adapter(ABC):
    """One detector. Subclasses build its command line and parse its output."""

    name: str
    license: str
    # How the adapter turns the tool's output into flagged/reported; shown in reports.
    mapping: str

    @abstractmethod
    def available(self) -> bool:
        """Whether the tool is installed and can be run."""

    @abstractmethod
    def version(self) -> str | None: ...

    @abstractmethod
    def command(self, path: Path, workdir: Path) -> list[str]:
        """The argv that scans `path`. `workdir` is a private scratch directory."""

    @abstractmethod
    def parse(self, returncode: int, stdout: str, stderr: str) -> Verdict:
        """Interpret one run. Raise `ParseError` if the tool failed."""

    def environment(self) -> dict[str, str] | None:
        """Environment for the tool's process; None inherits the harness's."""
        return None

    def settings(self) -> dict[str, object]:
        """Facts about how the tool ran that results should record (beyond its version)."""
        return {}

    def scan(self, path: Path, workdir: Path, *, timeout: float) -> DocResult:
        command = self.command(path.resolve(), workdir)
        start = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                cwd=workdir,
                env=self.environment(),
            )
        except subprocess.TimeoutExpired:
            elapsed = time.perf_counter() - start
            return DocResult(
                False, False, elapsed, error=f"timed out after {timeout:g}s", timed_out=True
            )
        except OSError as exc:
            return DocResult(
                False, False, time.perf_counter() - start, error=f"could not run: {exc}"
            )
        elapsed = time.perf_counter() - start
        try:
            verdict = self.parse(completed.returncode, completed.stdout, completed.stderr)
        except Exception as exc:
            # Any parser failure, expected (ParseError) or not (a tool printing an
            # unexpected JSON shape), costs this document only, never the run.
            reason = str(exc) if isinstance(exc, ParseError) else f"{type(exc).__name__}: {exc}"
            raw = (completed.stderr or completed.stdout)[-RAW_LIMIT:]
            return DocResult(False, False, elapsed, error=reason, raw=raw)
        return DocResult(
            verdict.flagged,
            verdict.reported,
            elapsed,
            verdict.techniques,
            tier=verdict.tier,
            causes=verdict.causes,
        )
