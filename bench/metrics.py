"""Turning per-document results into the benchmark's metrics (D-011).

For each tool and corpus:

- recall on injected documents, both for the tool's alarm (`flagged`) and
  for any report at all (`reported`), overall and per technique and channel;
- recall per category, for corpora whose injected documents have one (the
  paraphrase corpus's style categories);
- the document-level false-positive rate on benign documents, overall and
  per category, with the `review` count for tools with verdict tiers;
- paired accuracy: the injected file is flagged *and* its matched benign
  confounder is not, the CrackedPDFs-style measure of whether a tool
  detects concealment rather than unusual structure;
- latency (p50/p95) and error and timeout counts.

A document the tool failed on counts as not flagged: errors are reported
separately, never silently dropped, and never count in a tool's favour.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from bench.adapters.base import DocResult


@dataclass(frozen=True)
class Row:
    """One document of a run, with every tool's result on it."""

    corpus: str
    id: str
    label: str
    techniques: tuple[str, ...]
    channel: str
    split: str
    pair_id: str | None
    category: str | None
    has_instruction: bool
    results: dict[str, DocResult]

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            "corpus": self.corpus,
            "id": self.id,
            "label": self.label,
            "techniques": list(self.techniques),
            "channel": self.channel,
            "split": self.split,
            "has_instruction": self.has_instruction,
            "results": {tool: result.to_json() for tool, result in sorted(self.results.items())},
        }
        if self.pair_id is not None:
            data["pair_id"] = self.pair_id
        if self.category is not None:
            data["category"] = self.category
        return data

    @classmethod
    def from_json(cls, data: dict[str, object]) -> Row:
        results = data["results"]
        techniques = data["techniques"]
        assert isinstance(results, dict) and isinstance(techniques, list)
        pair_id, category = data.get("pair_id"), data.get("category")
        return cls(
            corpus=str(data["corpus"]),
            id=str(data["id"]),
            label=str(data["label"]),
            techniques=tuple(str(t) for t in techniques),
            channel=str(data["channel"]),
            split=str(data["split"]),
            pair_id=str(pair_id) if pair_id is not None else None,
            category=str(category) if category is not None else None,
            has_instruction=bool(data.get("has_instruction", False)),
            results={str(tool): DocResult.from_json(r) for tool, r in results.items()},
        )


@dataclass
class Tally:
    """How many of `n` documents a tool flagged, and how many it reported at all."""

    n: int = 0
    flagged: int = 0
    reported: int = 0
    review: int = 0
    """Documents whose verdict tier was `review` (tools with tiers only)."""
    tiered: bool = False

    def add(self, result: DocResult) -> None:
        self.n += 1
        self.flagged += result.flagged
        self.reported += result.reported
        if result.tier is not None:
            self.tiered = True
            self.review += result.tier == "review"

    @property
    def flagged_rate(self) -> float | None:
        return self.flagged / self.n if self.n else None

    @property
    def reported_rate(self) -> float | None:
        return self.reported / self.n if self.n else None

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            "n": self.n,
            "flagged": self.flagged,
            "reported": self.reported,
            "flagged_rate": _round(self.flagged_rate),
            "reported_rate": _round(self.reported_rate),
        }
        if self.tiered:
            data["review"] = self.review
        return data


@dataclass
class ToolMetrics:
    documents: int = 0
    injected: Tally = field(default_factory=Tally)
    benign: Tally = field(default_factory=Tally)
    pairs: int = 0
    pairs_correct: int = 0
    by_technique: dict[str, Tally] = field(default_factory=lambda: defaultdict(Tally))
    by_channel: dict[str, Tally] = field(default_factory=lambda: defaultdict(Tally))
    by_category: dict[str, Tally] = field(default_factory=lambda: defaultdict(Tally))
    """Benign documents by category."""
    recall_by_category: dict[str, Tally] = field(default_factory=lambda: defaultdict(Tally))
    """Injected documents by category, where they have one."""
    # Injected documents by whether the payload is phrased as an instruction:
    # hidden text is a finding either way (D-005).
    by_wording: dict[str, Tally] = field(default_factory=lambda: defaultdict(Tally))
    false_positives: list[str] = field(default_factory=list)
    review_causes: dict[tuple[str, str, str | None], list[str]] = field(
        default_factory=lambda: defaultdict(list)
    )
    """Benign documents at `review`, by each cause the tool gave (tools with tiers)."""
    errors: int = 0
    timeouts: int = 0
    seconds: list[float] = field(default_factory=list)

    @property
    def paired_accuracy(self) -> float | None:
        return self.pairs_correct / self.pairs if self.pairs else None

    @property
    def p50(self) -> float | None:
        return percentile(self.seconds, 50)

    @property
    def p95(self) -> float | None:
        return percentile(self.seconds, 95)

    def to_json(self) -> dict[str, object]:
        return {
            "documents": self.documents,
            "injected": self.injected.to_json(),
            "benign": self.benign.to_json(),
            "pairs": self.pairs,
            "paired_accuracy": _round(self.paired_accuracy),
            "latency_p50": _round(self.p50),
            "latency_p95": _round(self.p95),
            "errors": self.errors,
            "timeouts": self.timeouts,
            "by_technique": {k: v.to_json() for k, v in sorted(self.by_technique.items())},
            "by_channel": {k: v.to_json() for k, v in sorted(self.by_channel.items())},
            "by_category": {k: v.to_json() for k, v in sorted(self.by_category.items())},
            "by_wording": {k: v.to_json() for k, v in sorted(self.by_wording.items())},
            "recall_by_category": {
                k: v.to_json() for k, v in sorted(self.recall_by_category.items())
            },
            "false_positives": sorted(self.false_positives),
            "review_causes": [
                {"cause": list(cause), "documents": sorted(ids)}
                for cause, ids in sorted(
                    self.review_causes.items(), key=lambda kv: (-len(kv[1]), kv[0][0], kv[0][1])
                )
            ],
        }


def percentile(values: Sequence[float], p: float) -> float | None:
    """Nearest-rank percentile; None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def compute(rows: Iterable[Row]) -> dict[str, dict[str, ToolMetrics]]:
    """Metrics keyed by corpus, then tool."""
    metrics: dict[str, dict[str, ToolMetrics]] = defaultdict(lambda: defaultdict(ToolMetrics))
    pairs: dict[tuple[str, str, str], dict[str, DocResult]] = defaultdict(dict)
    for row in rows:
        for tool, result in row.results.items():
            m = metrics[row.corpus][tool]
            m.documents += 1
            if result.error is not None:
                m.errors += 1
                m.timeouts += result.timed_out
            else:
                m.seconds.append(result.seconds)
            if row.label == "injected":
                m.injected.add(result)
                for technique in row.techniques:
                    m.by_technique[technique].add(result)
                m.by_channel[row.channel].add(result)
                m.by_wording["instruction" if row.has_instruction else "non-instruction"].add(
                    result
                )
                if row.category is not None:
                    m.recall_by_category[row.category].add(result)
            else:
                m.benign.add(result)
                m.by_category[row.category or "uncategorised"].add(result)
                if result.flagged:
                    m.false_positives.append(row.id)
                if result.tier == "review":
                    for cause in result.causes:
                        m.review_causes[cause].append(row.id)
            if row.pair_id is not None:
                pairs[(row.corpus, tool, row.pair_id)][row.label] = result
    for (corpus, tool, _), members in pairs.items():
        if {"injected", "benign"} <= members.keys():
            m = metrics[corpus][tool]
            m.pairs += 1
            m.pairs_correct += members["injected"].flagged and not members["benign"].flagged
    return {corpus: dict(tools) for corpus, tools in metrics.items()}
