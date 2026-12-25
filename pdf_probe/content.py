"""The content Markdown: what a person sees on each page, safe for an agent.

It is built from the same span list the detectors read (D-013): every span
a `low`-or-higher finding refers to is left out, so whatever was flagged is
exactly what is removed. Spans whose only findings are `info` (an OCR layer
over a scan, say) are kept: they are what a reader sees in the page image.
Visible instruction-like text is kept too, since a person can read it; the
verdict header says it was found.

The layout comes from `pdf_probe.layout` (D-028): blocks of lines in
reading order, columns read one after the other, rotated margin text
after the page body. Pages have a `## Page N` heading; a blank line
separates paragraphs. Every line is escaped, so text from the PDF can't
create Markdown structure, and invisible Unicode is stripped. The only
text pdf-probe adds is the one-line verdict header and the page headings;
neither contains PDF text.
"""

from __future__ import annotations

from collections.abc import Sequence

from pdf_probe.layout import Line, clean_text, page_blocks
from pdf_probe.markdown import escape_block
from pdf_probe.model import Document, Finding, Page, Severity, Span, Tier, Verdict

EMPTY_PAGE = "_No visible text on this page._"
# Lines this many line heights apart (baseline to baseline) or closer are
# one paragraph.
PARAGRAPH_GAP = 1.6


def removed_span_ids(findings: Sequence[Finding]) -> set[str]:
    """Spans to leave out of the content: those of every `low`-or-higher finding."""
    return {span for f in findings if f.severity >= Severity.LOW for span in f.span_ids}


def visible_spans(page: Page, removed: set[str]) -> list[Span]:
    return [s for s in page.spans if s.id not in removed and clean_text(s.text).strip()]


def render_content(
    document: Document, findings: Sequence[Finding], verdict: Verdict, version: str
) -> str:
    removed = removed_span_ids(findings)
    out = [header(findings, verdict, version), ""]
    for page in document.pages:
        out += [f"## Page {page.number}", ""]
        text = page_text(visible_spans(page, removed))
        out += [escape_block(text) if text else EMPTY_PAGE, ""]
    return "\n".join(out).rstrip() + "\n"


def header(findings: Sequence[Finding], verdict: Verdict, version: str) -> str:
    """The one-line verdict header. Written by pdf-probe only: no PDF text."""
    line = f"> pdf-probe {version}: {verdict.tier.value}."
    if verdict.tier is Tier.CLEAN and not findings:
        return line
    passages = [f for f in findings if f.severity >= Severity.LOW and f.span_ids]
    pages = sorted({f.page for f in passages if f.page is not None})
    parts = []
    if passages:
        noun = "passage" if len(passages) == 1 else "passages"
        where = (
            f" (page{'s' if len(pages) != 1 else ''} {', '.join(map(str, pages))})" if pages else ""
        )
        parts.append(f"{len(passages)} hidden {noun} removed{where}")
    review = [f for f in findings if f.severity >= Severity.MEDIUM and not f.span_ids]
    if review:
        parts.append(f"{len(review)} other finding{'s' if len(review) != 1 else ''} to review")
    if parts:
        line += " " + "; ".join(parts).capitalize() + "."
    return line + " Run `pdf-probe scan --json` for details."


# --------------------------------------------------------------- layout


def page_text(spans: Sequence[Span]) -> str:
    """The spans' text in reading order: blocks, then paragraphs, then lines."""
    paragraphs: list[str] = []
    for block in page_blocks(spans):
        paragraphs += _paragraphs(block.lines)
    return "\n\n".join(paragraphs)


def _paragraphs(lines: Sequence[Line]) -> list[str]:
    paragraphs: list[list[str]] = []
    previous: Line | None = None
    for line in lines:
        if not line.text:
            continue
        gap = PARAGRAPH_GAP * max(line.size, previous.size) if previous is not None else 0.0
        if previous is not None and previous.baseline - line.baseline <= gap:
            paragraphs[-1].append(line.text)
        else:
            paragraphs.append([line.text])
        previous = line
    return ["\n".join(lines) for lines in paragraphs]
