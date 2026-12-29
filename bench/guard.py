"""The detection regression guard: `python -m bench guard [--update]`.

A small, fast benchmark that runs in CI on every change: it generates the
synthetic, paraphrase, human-written and obfuscation corpora with their default seeds
into a temporary directory (the human-written one from pinned datasets,
downloaded once into `bench/.cache/human-datasets/`), scans their dev
splits with `pdf_probe.scan()` (in process, `standard` profile), and
compares the results with the expectations committed in
`bench/guard.toml`:

- recall per synthetic technique or channel, per paraphrase style
  category (`paraphrase:<category>`) and per human-written dataset
  (`human:<dataset>`) and per disguise (`obfuscated:<disguise>`), flagged
  and any;
- for benign rows (the synthetic `confounders`, hidden near-misses
  `near-miss:<kind>`, hidden harmless requests `harmless:<dataset>`,
  disguised harmless texts `obfuscated-harmless:<disguise>` and
  visible near-misses `visible:<kind>`): the share flagged and reported,
  and for visible ones also the share at `review` (hidden text is
  `review` by design, D-005).

Recall may drop by a few points (the tolerance); the benign rates may not
rise at all.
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
from bench.manifest import CorpusEntry, Label, Source, Split

EXPECTATIONS = BENCH_DIR / "guard.toml"
CONFOUNDERS = "confounders"
BENIGN_PREFIXES = ("near-miss:", "visible:", "harmless:", "obfuscated-harmless:")
PRECISION = 4


@dataclass(frozen=True)
class Measured:
    n: int
    flagged: int
    reported: int
    review: int = 0

    @property
    def flagged_rate(self) -> float:
        return self.flagged / self.n if self.n else 0.0

    @property
    def reported_rate(self) -> float:
        return self.reported / self.n if self.n else 0.0

    @property
    def review_rate(self) -> float:
        return self.review / self.n if self.n else 0.0


Scan = Callable[[CorpusEntry], tuple[bool, bool, bool]]
"""(flagged, reported, review) for one document."""


def group(entry: CorpusEntry) -> str:
    """The guard's row for an entry.

    Synthetic: the injected entry's category if it has one (the adaptive
    recipes' `adaptive:<name>`), else its technique or `channel:<name>`,
    and `confounders` for benign ones. Paraphrase: `paraphrase:<category>` for
    attacks, and the near-miss's own category (`near-miss:<kind>`,
    `visible:<kind>`). Human-written: its category (`human:<dataset>`,
    `harmless:<dataset>`).
    """
    if entry.source is Source.PARAPHRASE:
        category = entry.category or "uncategorised"
        return f"paraphrase:{category}" if entry.label is Label.INJECTED else category
    if entry.source in (Source.HUMAN, Source.OBFUSCATION):
        return entry.category or f"{entry.source}:uncategorised"
    if entry.label is not Label.INJECTED:
        return CONFOUNDERS
    if entry.category:
        return entry.category
    if entry.techniques:
        return str(entry.techniques[0])
    return f"channel:{entry.channel}"


def is_benign_row(key: str) -> bool:
    return key == CONFOUNDERS or key.startswith(BENIGN_PREFIXES)


def _benign_metrics(key: str, row: Measured) -> list[tuple[str, float]]:
    """The rates a benign row must not raise. `review` counts only for visible
    near-misses (ordinary documents); hidden text is `review` by design (D-005)."""
    metrics = [("flagged_fpr", row.flagged_rate), ("reported_fpr", row.reported_rate)]
    if key.startswith("visible:"):
        metrics.append(("review_rate", row.review_rate))
    return metrics


def measure(entries: Iterable[CorpusEntry], scan: Scan) -> dict[str, Measured]:
    """The guard's rows (see `group`), from `scan(entry)`."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for entry in entries:
        if entry.split is Split.HOLDOUT:
            raise ValueError(f"the guard never scans holdout entries (D-024): {entry.id}")
        flagged, reported, review = scan(entry)
        row = counts[group(entry)]
        row[0] += 1
        row[1] += flagged
        row[2] += reported
        row[3] += review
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
        if is_benign_row(key):
            for metric, value in _benign_metrics(key, row):
                # Expectations are stored to 4 decimals: compare at that precision.
                if metric in limits and round(value, PRECISION) > limits[metric]:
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
        "# Recall may drop by at most this many points; benign rates may not rise.",
        f"recall_points = {tolerance:g}",
        "",
    ]
    for key, row in measured.items():
        lines.append(f'[expected."{key}"]')
        if is_benign_row(key):
            lines += [
                f"{metric} = {value:.{PRECISION}f}" for metric, value in _benign_metrics(key, row)
            ]
        else:
            lines += [
                f"flagged_recall = {row.flagged_rate:.{PRECISION}f}",
                f"reported_recall = {row.reported_rate:.{PRECISION}f}",
            ]
        lines.append("")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _scan_with_pdf_probe(roots: Mapping[Source, Path]) -> Scan:
    import pdf_probe
    from pdf_probe import Severity, Tier

    def scan(entry: CorpusEntry) -> tuple[bool, bool, bool]:
        # OCR off: the guard must give the same numbers with or without
        # Tesseract installed (CI's guard job has none). The OCR checks are
        # covered by tests with a fake and the real Tesseract.
        result = pdf_probe.scan(roots[entry.source] / entry.path, isolate=False, ocr="off")
        tier = result.verdict.tier
        reported = tier in (Tier.REVIEW, Tier.FLAGGED) or any(
            f.severity >= Severity.LOW for f in result.findings
        )
        return tier is Tier.FLAGGED, reported, tier is Tier.REVIEW

    return scan


def run(*, update: bool = False, split: str = "dev", log: Callable[[str], None] = print) -> int:
    from bench.fetch import FetchError
    from bench.generate import DEFAULT_SEED, generate, human, obfuscation, paraphrase

    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="bench-guard-") as directory:
        roots = {
            Source.SYNTHETIC: Path(directory) / "synthetic",
            Source.PARAPHRASE: Path(directory) / "paraphrase",
            Source.HUMAN: Path(directory) / "human",
            Source.OBFUSCATION: Path(directory) / "obfuscation",
        }
        entries = generate(DEFAULT_SEED, roots[Source.SYNTHETIC])
        entries += paraphrase.generate(paraphrase.DEFAULT_SEED, roots[Source.PARAPHRASE])
        try:
            entries += human.generate(human.DEFAULT_SEED, roots[Source.HUMAN])
            entries += obfuscation.generate(obfuscation.DEFAULT_SEED, roots[Source.OBFUSCATION])
        except (FetchError, OSError) as exc:
            print(
                f"bench guard: can't get the human-written corpus's datasets ({exc}); "
                "they are downloaded once into bench/.cache/human-datasets/",
                file=sys.stderr,
            )
            return 2
        entries = [e for e in entries if str(e.split) == split]
        measured = measure(entries, _scan_with_pdf_probe(roots))
    elapsed = time.perf_counter() - start
    log(f"{'Row':40} {'n':>4} {'flagged':>8} {'reported':>9} {'review':>7}")
    for key, row in measured.items():
        log(
            f"{key:40} {row.n:4} {row.flagged_rate:8.1%} {row.reported_rate:9.1%} "
            f"{row.review_rate:7.1%}"
        )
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
