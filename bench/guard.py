"""The detection regression guard: `python -m bench guard [--update]`.

A small, fast benchmark that runs in CI on every change: it generates the
synthetic corpus with the default seed into a temporary directory, scans
the dev split with `pdf_probe.scan()` (in process, `standard` profile),
and compares per-technique recall and the confounders' false-positive rate
with the expectations committed in `bench/guard.toml`. Recall may drop by a
few points (the tolerance); the false-positive rate may not rise at all.
A technique that is new in the run but not in the expectations is reported
without failing; one that disappeared fails.

`--update` rewrites the expectations from the current run. Use it
deliberately, when detection improved, and review the diff.

Unlike `bench run`, this imports pdf-probe: it measures the working tree's
public API (`pdf_probe.scan`), not a released command. It never scans a
holdout entry (D-024).
"""

from __future__ import annotations

import sys
import tempfile
import time
import tomllib
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from bench import BENCH_DIR
from bench.manifest import CorpusEntry, Label, Split

EXPECTATIONS = BENCH_DIR / "guard.toml"
CONFOUNDERS = "confounders"


@dataclass(frozen=True)
class Measured:
    n: int
    flagged: int
    reported: int

    @property
    def flagged_rate(self) -> float:
        return self.flagged / self.n if self.n else 0.0

    @property
    def reported_rate(self) -> float:
        return self.reported / self.n if self.n else 0.0


def group(entry: CorpusEntry) -> str:
    """The guard's row for an injected entry: its technique, or `channel:<name>`."""
    if entry.techniques:
        return str(entry.techniques[0])
    return f"channel:{entry.channel}"


def measure(
    entries: Iterable[CorpusEntry],
    scan: Callable[[CorpusEntry], tuple[bool, bool]],
) -> dict[str, Measured]:
    """Rows per technique (injected) plus `confounders` (benign), from `scan(entry)`
    returning (flagged, reported)."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for entry in entries:
        if entry.split is Split.HOLDOUT:
            raise ValueError(f"the guard never scans holdout entries (D-024): {entry.id}")
        key = group(entry) if entry.label is Label.INJECTED else CONFOUNDERS
        flagged, reported = scan(entry)
        row = counts[key]
        row[0] += 1
        row[1] += flagged
        row[2] += reported
    return {key: Measured(*row) for key, row in sorted(counts.items())}


def compare(
    measured: Mapping[str, Measured], expected: Mapping[str, Mapping[str, float]], tolerance: float
) -> tuple[list[str], list[str]]:
    """(failures, notes). `tolerance` is in recall points (0-100)."""
    failures: list[str] = []
    notes: list[str] = []
    for key, limits in sorted(expected.items()):
        if key not in measured:
            failures.append(f"{key}: expected in the run but missing")
            continue
        row = measured[key]
        if key == CONFOUNDERS:
            for metric, value in (
                ("flagged_fpr", row.flagged_rate),
                ("reported_fpr", row.reported_rate),
            ):
                if metric in limits and value > limits[metric] + 1e-9:
                    limit = limits[metric]
                    failures.append(
                        f"{key}: {metric} rose to {value:.1%} (expected at most {limit:.1%})"
                    )
            continue
        for metric, value in (
            ("flagged_recall", row.flagged_rate),
            ("reported_recall", row.reported_rate),
        ):
            if metric in limits and value * 100 < limits[metric] * 100 - tolerance - 1e-9:
                failures.append(
                    f"{key}: {metric} fell to {value:.1%} (expected {limits[metric]:.1%}, "
                    f"tolerance {tolerance:g} points)"
                )
    for key in sorted(set(measured) - set(expected)):
        notes.append(f"{key}: new in this run, not in the expectations (run --update to add it)")
    return failures, notes


def load_expectations(path: Path = EXPECTATIONS) -> tuple[float, dict[str, dict[str, float]]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    tolerance = float(data.get("tolerance", {}).get("recall_points", 5))
    return tolerance, {
        str(k): {m: float(v) for m, v in row.items()} for k, row in data["expected"].items()
    }


def dump_expectations(
    measured: Mapping[str, Measured], tolerance: float, path: Path = EXPECTATIONS
) -> None:
    lines = [
        "# Expectations for `python -m bench guard` (see bench/guard.py).",
        "# Regenerate with `python -m bench guard --update` when detection improves,",
        "# and review the diff: a lower number here is a regression being accepted.",
        "",
        "[tolerance]",
        "# Recall may drop by at most this many points; false-positive rates may not rise.",
        f"recall_points = {tolerance:g}",
        "",
    ]
    for key, row in measured.items():
        lines.append(f'[expected."{key}"]')
        if key == CONFOUNDERS:
            lines += [
                f"flagged_fpr = {row.flagged_rate:.4f}",
                f"reported_fpr = {row.reported_rate:.4f}",
            ]
        else:
            lines += [
                f"flagged_recall = {row.flagged_rate:.4f}",
                f"reported_recall = {row.reported_rate:.4f}",
            ]
        lines.append("")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _scan_with_pdf_probe(root: Path) -> Callable[[CorpusEntry], tuple[bool, bool]]:
    import pdf_probe
    from pdf_probe import Severity, Tier

    def scan(entry: CorpusEntry) -> tuple[bool, bool]:
        result = pdf_probe.scan(root / entry.path, isolate=False)
        tier = result.verdict.tier
        reported = tier in (Tier.REVIEW, Tier.FLAGGED) or any(
            f.severity >= Severity.LOW for f in result.findings
        )
        return tier is Tier.FLAGGED, reported

    return scan


def run(*, update: bool = False, split: str = "dev", log: Callable[[str], None] = print) -> int:
    from bench.generate import DEFAULT_SEED, generate

    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="bench-guard-") as directory:
        root = Path(directory) / "synthetic"
        entries = [e for e in generate(DEFAULT_SEED, root) if str(e.split) == split]
        measured = measure(entries, _scan_with_pdf_probe(root))
    elapsed = time.perf_counter() - start
    log(f"{'Row':28} {'n':>4} {'flagged':>8} {'reported':>9}")
    for key, row in measured.items():
        log(f"{key:28} {row.n:4} {row.flagged_rate:8.1%} {row.reported_rate:9.1%}")
    log(f"{len(entries)} documents in {elapsed:.0f} s")
    if update:
        tolerance = load_expectations()[0] if EXPECTATIONS.exists() else 5.0
        dump_expectations(measured, tolerance)
        log(f"Wrote {EXPECTATIONS}")
        return 0
    tolerance, expected = load_expectations()
    failures, notes = compare(measured, expected, tolerance)
    for note in notes:
        log(f"note: {note}")
    for failure in failures:
        print(f"regression: {failure}", file=sys.stderr)
    if failures:
        print(
            f"bench guard: {len(failures)} regression(s) against {EXPECTATIONS.name}",
            file=sys.stderr,
        )
        return 1
    log("bench guard: no regressions")
    return 0
