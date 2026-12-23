"""Report sections shared by the slim and full reports."""

from __future__ import annotations

from collections.abc import Sequence

from pdf_probe.markdown import MarkdownReport
from pdf_probe.pipeline.data import AnalysisGap

UNKNOWN = "Unknown"


def add_analysis_gaps(report: MarkdownReport, gaps: Sequence[AnalysisGap]) -> None:
    """List the optional analysis steps that failed, if any (D-007).

    Placed near the top of the report, so a reader learns the analysis is
    incomplete before reading sections that may be missing data.
    """
    if not gaps:
        return
    report.list_section(
        "Analysis Gaps",
        [f"{gap.title}: {gap.reason}" for gap in gaps],
        "",
        intro=(
            "These optional analysis steps failed, so the parts of this report "
            f"that depend on them are missing or marked {UNKNOWN}:"
        ),
    )
