"""The Markdown report: what a person reviewing a document needs to see.

Structure (headings, tables, lists) is pdf-probe's; every piece of text
from the PDF or the file system is either escaped (file names, gap
reasons) or shown in a fenced code block whose fence is longer than any
run of backticks in it (excerpts, decoded payloads), so nothing a
document contains can add a heading, a table row or a fake verdict.
Characters a reader wouldn't see as themselves (controls, bidi and
invisible characters) are shown as escapes such as `\\u202e` (D-045):
they are evidence, and raw they could reorder the line or act on a
terminal that shows the file. The report opens with a warning that it
quotes attack text and isn't for an agent.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from typing import TYPE_CHECKING

from pdf_probe.markdown import escape_inline
from pdf_probe.model import (
    Finding,
    OmissionKind,
    ScanResult,
    Severity,
    SignalKind,
    Tier,
    Verdict,
    incomplete_summary,
)
from pdf_probe.text import show_invisible

if TYPE_CHECKING:
    from pdf_probe.report import ReportItem

_MEANING = {
    Tier.CLEAN: (
        "nothing above `low` was found (not a guarantee: only pdf-probe's checks found nothing)"
    ),
    Tier.REVIEW: "something needs a person to look",
    Tier.FLAGGED: "hidden or out-of-band content that reads like an instruction to an AI",
    Tier.QUARANTINE: "the file couldn't be analysed, so nothing about it can be trusted",
}
_KINDS = {
    SignalKind.RENDER: "render",
    SignalKind.ATTRIBUTE: "attribute",
    SignalKind.ENCODING: "encoding",
    SignalKind.SEMANTIC: "wording",
    SignalKind.STRUCTURE: "structure",
    SignalKind.ACTIVE: "active content",
}
_BACKTICKS = re.compile("`+")
WARNING = (
    "This report quotes text from the documents, including hidden text that may be written to "
    "manipulate AI tools. Don't give the report to an AI agent; give it pdf-probe's Markdown "
    "instead."
)


def render(items: Sequence[ReportItem]) -> str:
    from pdf_probe import __version__

    out = ["# pdf-probe report", ""]
    noun = "file" if len(items) == 1 else "files"
    out += [f"pdf-probe {__version__}, {len(items)} {noun}.", "", WARNING, ""]
    if len(items) > 1:
        out += [
            "| File | Verdict | Findings |",
            "|---|---|---|",
            *(
                f"| {_value(item.path) or ' '} | {verdict_label(item.result.verdict)} | "
                f"{_counts(item.result) or 'none'} |"
                for item in items
            ),
            "",
        ]
    for item in items:
        out += _file(item, heading="##")
    return "\n".join(out).rstrip() + "\n"


INCOMPLETE_MEANING = "pdf-probe may have missed something:"


def verdict_label(verdict: Verdict) -> str:
    """`clean`, or `clean, incomplete` when pdf-probe may have missed something."""
    return verdict.tier.value + (", incomplete" if verdict.incomplete else "")


def _file(item: ReportItem, heading: str) -> list[str]:
    result = item.result
    tier = result.verdict.tier
    out = [f"{heading} {_value(item.path)}", ""]
    meaning = _MEANING[tier]
    out += [
        f"**Verdict: {verdict_label(result.verdict)}.** {meaning[:1].upper()}{meaning[1:]}.",
        "",
    ]
    if result.verdict.incomplete:
        out += [f"**Incomplete:** {INCOMPLETE_MEANING} {incomplete_summary(result.verdict)}.", ""]
    for reason in result.verdict.reasons:
        out.append(f"- {_value(reason)}")
    if result.verdict.reasons:
        out.append("")
    if result.error:
        out += [f"Could not analyse: {_value(result.error)}", ""]
    out += [
        "| Pages | Profile | SHA-256 | Markdown tokens | Plain-text tokens |",
        "|---|---|---|---|---|",
        f"| {result.pages} | {result.profile} | `{result.sha256}` | "
        f"{_number(result.stats.content_tokens)} | {_number(result.stats.text_tokens)} |",
        "",
    ]
    out += _findings(result.findings, heading + "#")
    if result.gaps:
        out += [f"{heading}# Analysis gaps", ""]
        out += [f"- {_value(gap.step)}: {_value(gap.reason)}" for gap in result.gaps]
        out.append("")
    omitted = _omissions(result)
    if omitted:
        out += [f"{heading}# Left out of the Markdown", "", *omitted, ""]
    return out


def _findings(findings: Sequence[Finding], heading: str) -> list[str]:
    if not findings:
        return ["No findings.", ""]
    ordered = sorted(findings, key=lambda f: (-f.severity.rank, f.id))
    out = [
        f"{heading} Findings",
        "",
        "| Id | Severity | Where | What | Evidence |",
        "|---|---|---|---|---|",
    ]
    for finding in ordered:
        out.append(
            f"| {finding.id} | {finding.severity.value} | {_where(finding)} | "
            f"{_cell(finding.title)} | {_kinds(finding)} |"
        )
    out.append("")
    for finding in ordered:
        if finding.severity < Severity.LOW and not finding.excerpt:
            continue
        out += [f"{heading}# {finding.id}: {escape_inline(finding.title)}", ""]
        out.append(f"{finding.severity.value}, {_where(finding)}.")
        for signal in finding.signals:
            detail = f": {_value(signal.detail)}" if signal.detail else ""
            out.append(f"- {_KINDS[signal.kind]}, `{signal.name}`{detail}")
        if finding.explanation:
            out.append(f"- Lowered: {escape_inline(finding.explanation)}")
        out.append("")
        if finding.excerpt:
            out += [
                "The text concerned (from the document; untrusted):",
                "",
                *_fenced(finding.excerpt),
                "",
            ]
        if finding.decoded:
            label = "What a person sees:" if finding.decoded_is_shown else "Decoded:"
            out += [label, "", *_fenced(finding.decoded), ""]
    return out


def _omissions(result: ScanResult) -> list[str]:
    counts: Counter[tuple[OmissionKind, str]] = Counter()
    pages: dict[tuple[OmissionKind, str], set[int]] = {}
    for omission in result.omissions:
        key = (omission.kind, omission.reason)
        counts[key] += 1
        if omission.page is not None:
            pages.setdefault(key, set()).add(omission.page)
    lines = []
    for (kind, reason), count in sorted(counts.items(), key=lambda kv: (kv[0][0].value, kv[0][1])):
        where = pages.get((kind, reason))
        on = f" (page{'s' if len(where) != 1 else ''} {_ranges(sorted(where))})" if where else ""
        lines.append(f"- {kind.value.replace('_', ' ')}: {escape_inline(reason)}, {count}×{on}")
    return lines


def _fenced(text: str) -> list[str]:
    """`text` in a fenced code block that it can't close."""
    text = show_invisible(text)
    longest = max((len(run) for run in _BACKTICKS.findall(text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [f"{fence}text", *text.splitlines(), fence]


def _where(finding: Finding) -> str:
    if finding.page is not None:
        return f"page {finding.page}"
    if finding.location:
        return _value(finding.location)
    return "document"


def _kinds(finding: Finding) -> str:
    return ", ".join(_KINDS[k] for k in sorted(finding.signal_kinds, key=list(SignalKind).index))


def _counts(result: ScanResult) -> str:
    counts = Counter(f.severity for f in result.findings)
    return ", ".join(f"{counts[s]} {s.value}" for s in reversed(Severity) if counts[s])


def _value(text: str) -> str:
    """PDF or file-system text on one line: invisible characters shown, then escaped."""
    return escape_inline(show_invisible(text))


def _cell(text: str) -> str:
    return escape_inline(text) or " "


def _number(value: int | None) -> str:
    return f"≈{value:,}" if value is not None else "–"


def _ranges(numbers: Sequence[int]) -> str:
    groups: list[list[int]] = []
    for number in numbers:
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    return ", ".join(f"{g[0]}" if len(g) == 1 else f"{g[0]}-{g[-1]}" for g in groups)
