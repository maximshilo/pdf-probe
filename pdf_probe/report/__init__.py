"""Reports about a scan, for people and machines (D-009, D-031).

The content Markdown is what an agent reads; a report is about the
document: its verdict, what was found and where, and what the Markdown
leaves out. Formats come from the output file's suffix:

| Suffix | Format |
|--------|--------|
| `.json` | the scan result(s), indented |
| `.md` | a report for a person to read |
| `.html` | a self-contained report with page crops, for a person |
| `.sarif` | SARIF 2.1.0, for code scanning (GitHub's Security tab) |

Every renderer is pure: it formats `ScanResult`s and never opens a PDF.
Text from the PDF (excerpts, decoded payloads, file names) is untrusted
and is escaped or fenced for the format, so it can't add structure to
the report or forge a verdict.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePath

from pdf_probe.model import ScanResult


@dataclass(frozen=True)
class ReportItem:
    """One scanned file: the path to show, and its result."""

    path: str
    result: ScanResult


Renderer = Callable[[Sequence[ReportItem]], str]


def _renderers() -> dict[str, tuple[str, Renderer]]:
    from pdf_probe.report import html_report, json_report, markdown_report, sarif_report

    return {
        ".json": ("json", json_report.render),
        ".md": ("markdown", markdown_report.render),
        ".html": ("html", html_report.render),
        ".sarif": ("sarif", sarif_report.render),
    }


def suffixes() -> list[str]:
    return list(_renderers())


def format_for(path: str | PurePath) -> str:
    """The report format for an output path, from its suffix.

    Raises ValueError, naming the supported suffixes, for any other."""
    suffix = PurePath(path).suffix.lower()
    renderers = _renderers()
    if suffix not in renderers:
        raise ValueError(
            f"can't tell the report format from {str(path)!r}; "
            f"use one of {', '.join(renderers)}"
        )
    return renderers[suffix][0]


def render(
    items: Sequence[ReportItem],
    path: str | PurePath,
    *,
    images: Mapping[tuple[str, str], bytes] | None = None,
) -> str:
    """The report for `items` in the format `path`'s suffix names. `images`
    are page crops by (item path, finding id), for HTML (`api.page_crops`)."""
    if format_for(path) == "html":
        from pdf_probe.report import html_report

        return html_report.render(items, images)
    return _renderers()[PurePath(path).suffix.lower()][1](items)
