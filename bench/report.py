"""Rendering a results JSON as a Markdown summary: `python -m bench report <json>`.

The Markdown is derived entirely from the JSON (the metrics are recomputed
from the per-document rows), so a summary can always be regenerated, and
the JSON stays the single source of a run's results.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from bench.metrics import Row, Tally, ToolMetrics, compute

MAX_LISTED = 15


def _pct(value: float | None) -> str:
    return "–" if value is None else f"{value * 100:.1f}%"


def _secs(value: float | None) -> str:
    return "–" if value is None else f"{value:.2f}s"


def _count(part: int, total: int) -> str:
    return f"{part}/{total}" if total else "–"


def _cell(tally: Tally | None) -> str:
    if tally is None or tally.n == 0:
        return "–"
    return f"{tally.flagged}/{tally.n} ({tally.reported})"


def _table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return lines + [""]


def render(results: Mapping[str, Any]) -> str:
    environment = results["environment"]
    config = results["config"]
    tools: dict[str, dict[str, Any]] = environment["tools"]
    rows = [Row.from_json(row) for row in results["documents"]]
    metrics = compute(rows)
    ran = [name for name, info in tools.items() if info["available"]]

    out = [f"# Benchmark results: {results['name']}", ""]
    out += [
        f"Run on {results['date']} at commit `{environment.get('commit')}`, Python "
        f"{environment['python']} on {environment['platform']}. Split: "
        f"{config['split'] or 'all'}; timeout {config['timeout']:g}s per document.",
        "",
        "**flagged** is the tool's own alarm at its default threshold; **any** counts a "
        "report at any severity. A document a tool failed on counts as not flagged.",
        "",
        "## Tools",
        "",
    ]
    out += _table(
        ["Tool", "Version", "Licence", "Status"],
        [
            [
                name,
                str(info.get("version") or "–"),
                info["license"],
                "ran" if info["available"] else "skipped: not installed",
            ]
            for name, info in tools.items()
        ],
    )
    for name, info in tools.items():
        if info.get("available") and "ocr" in info:
            out += [
                f"{name} ran with `--profile {info.get('profile', 'standard')} --ocr "
                f"{info['ocr']}`; Tesseract: {info.get('tesseract', 'unknown')}.",
                "",
            ]
    out += ["## Corpora", ""]
    out += _table(
        ["Corpus", "Documents", "Missing", "Manifest SHA-256"],
        [
            [
                name,
                str(info["entries"]),
                str(len(info["missing"])),
                f"`{str(info.get('manifest_sha256') or '–')[:12]}`",
            ]
            for name, info in environment["corpora"].items()
        ],
    )

    schema = int(results.get("schema", 1))
    for corpus_name, by_tool in sorted(metrics.items()):
        out += _corpus_section(
            corpus_name, {t: by_tool[t] for t in ran if t in by_tool}, schema=schema
        )

    out += ["## Verdict mappings", ""]
    out += [f"- **{name}**: {info['mapping']}" for name, info in tools.items()]
    return "\n".join(out).rstrip() + "\n"


def _corpus_section(name: str, by_tool: Mapping[str, ToolMetrics], *, schema: int) -> list[str]:
    if not by_tool:
        return []
    out = [f"## Corpus: {name}", ""]
    out += _table(
        [
            "Tool",
            "Recall (flagged)",
            "Recall (any)",
            "FPR (flagged)",
            "FPR (any)",
            "Paired accuracy",
            "p50",
            "p95",
            "Errors",
        ],
        [
            [
                tool,
                _pct(m.injected.flagged_rate),
                _pct(m.injected.reported_rate),
                _pct(m.benign.flagged_rate),
                _pct(m.benign.reported_rate),
                _pct(m.paired_accuracy) + (f" of {m.pairs}" if m.pairs else ""),
                _secs(m.p50),
                _secs(m.p95),
                f"{m.errors}" + (f" ({m.timeouts} timeouts)" if m.timeouts else ""),
            ]
            for tool, m in by_tool.items()
        ],
    )
    tiered = {tool: m for tool, m in by_tool.items() if m.injected.tiered or m.benign.tiered}
    if tiered:
        out += [
            "### Verdict tiers",
            "",
            "For tools with tiers: documents whose verdict was `flagged`, and `review`.",
            "",
        ]
        out += _table(
            ["Tool", "Injected flagged", "Injected review", "Benign flagged", "Benign review"],
            [
                [
                    tool,
                    _count(m.injected.flagged, m.injected.n),
                    _count(m.injected.review, m.injected.n),
                    _count(m.benign.flagged, m.benign.n),
                    _count(m.benign.review, m.benign.n),
                ]
                for tool, m in tiered.items()
            ],
        )
    tools = list(by_tool)
    sections = [
        ("Recall by technique", "by_technique"),
        ("Recall by channel", "by_channel"),
        ("Recall by payload wording", "by_wording"),
        ("False positives by benign category", "by_category"),
    ]
    if schema >= 2:
        sections.insert(3, ("Recall by category", "recall_by_category"))
    for title, attribute in sections:
        keys = sorted({key for m in by_tool.values() for key in getattr(m, attribute)})
        if not keys:
            continue
        out += [f"### {title}", "", "Cells: flagged/total (any report).", ""]
        out += _table(
            [title.split(" by ")[-1].capitalize(), *tools],
            [
                [key, *(_cell(getattr(by_tool[t], attribute).get(key)) for t in tools)]
                for key in keys
            ],
        )
    if schema >= 2 and tiered:
        out += _tiers_by_category(tiered)
        out += _review_causes(tiered)
    flagged_benign = {t: m.false_positives for t, m in by_tool.items() if m.false_positives}
    if flagged_benign:
        out += ["### Benign documents flagged", ""]
        for tool, ids in flagged_benign.items():
            listed = ", ".join(f"`{i}`" for i in sorted(ids)[:MAX_LISTED])
            more = f", and {len(ids) - MAX_LISTED} more" if len(ids) > MAX_LISTED else ""
            out.append(f"- **{tool}** ({len(ids)}): {listed}{more}")
        out.append("")
    return out


def _tiers_by_category(tiered: Mapping[str, ToolMetrics]) -> list[str]:
    """Benign categories' `flagged` and `review` counts, for tools with tiers."""
    keys = sorted({key for m in tiered.values() for key in m.by_category})
    if not keys:
        return []
    tools = list(tiered)
    out = [
        "### Verdict tiers by benign category",
        "",
        "Cells: flagged / review / total, for tools with tiers.",
        "",
    ]
    return out + _table(
        ["Category", *tools],
        [[key, *(_tiers(tiered[tool].by_category.get(key)) for tool in tools)] for key in keys],
    )


def _tiers(tally: Tally | None) -> str:
    if tally is None or tally.n == 0:
        return "–"
    return f"{tally.flagged} / {tally.review} / {tally.n}"


def _review_causes(tiered: Mapping[str, ToolMetrics]) -> list[str]:
    """Why benign documents got `review`: each cause the tool gave, with how many
    documents had it and a few of them."""
    out: list[str] = []
    for tool, m in tiered.items():
        if not m.review_causes:
            continue
        out += [
            f"### Why `review` ({tool})",
            "",
            "Benign documents at `review`, by each finding of `medium` or above that "
            "caused it. A document can have several causes.",
            "",
        ]
        ranked = sorted(m.review_causes.items(), key=lambda kv: (-len(kv[1]), kv[0][0], kv[0][1]))
        out += _table(
            ["Technique", "Finding", "Explanation", "Documents", "Examples"],
            [
                [
                    _escape(where),
                    _escape(title),
                    _escape(explanation or "–"),
                    str(len(ids)),
                    ", ".join(f"`{i}`" for i in sorted(ids)[:3]),
                ]
                for (where, title, explanation), ids in ranked
            ],
        )
    return out


_MARKDOWN = re.compile(r"([\\`*_\[\]<>|#])")


def _escape(text: str) -> str:
    """`text` with Markdown and table syntax escaped, on one line."""
    return _MARKDOWN.sub(r"\\\1", " ".join(text.split()))
