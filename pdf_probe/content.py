"""The content Markdown: what a person sees on each page, safe for an agent.

It is built from the same span list the detectors read (D-013): every span
a `low`-or-higher finding refers to is left out, so whatever was flagged is
exactly what is removed. Spans whose only findings are `info` (an OCR layer
over a scan, say) are kept: they are what a reader sees in the page image.
Visible instruction-like text is kept too, since a person can read it; the
verdict header says it was found.

The layout comes from `pdf_probe.layout` (D-028): blocks of lines in
reading order, columns read one after the other, rotated margin text
after the page body, each paragraph reflowed onto one line with
hyphenated words joined. Pages start with a `<!-- page N -->` marker; a
blank line separates paragraphs. Every paragraph is escaped, so text from
the PDF can't create Markdown structure (or a page marker), and invisible
Unicode is stripped. The only text pdf-probe adds is the one-line verdict
header and the page markers; neither contains PDF text.
"""

from __future__ import annotations

from collections.abc import Sequence

from pdf_probe.layout import clean_text, page_blocks
from pdf_probe.layout.paragraphs import Vocabulary, paragraphs
from pdf_probe.markdown import escape_inline
from pdf_probe.model import Document, Finding, Page, Severity, Span, Tier, Verdict

EMPTY_PAGE = "_No visible text on this page._"


def removed_span_ids(findings: Sequence[Finding]) -> set[str]:
    """Spans to leave out of the content: those of every `low`-or-higher finding."""
    return {span for f in findings if f.severity >= Severity.LOW for span in f.span_ids}


def visible_spans(page: Page, removed: set[str]) -> list[Span]:
    return [s for s in page.spans if s.id not in removed and clean_text(s.text).strip()]


def render_content(
    document: Document, findings: Sequence[Finding], verdict: Verdict, version: str
) -> str:
    removed = removed_span_ids(findings)
    pages = [(page.number, page_blocks(visible_spans(page, removed))) for page in document.pages]
    vocabulary = Vocabulary([line.text for line in block.lines] for _, b in pages for block in b)
    out = [header(findings, verdict, version), ""]
    for number, blocks in pages:
        out += [page_marker(number), ""]
        texts = [p for block in blocks for p in paragraphs(block.lines, vocabulary)]
        out += [escape_inline(text) for text in texts if text.strip()] or [EMPTY_PAGE]
    return _blank_lines_between(out)


def page_marker(number: int) -> str:
    """The line that starts page `number`. PDF text can't produce one: `<` is escaped."""
    return f"<!-- page {number} -->"


def _blank_lines_between(lines: Sequence[str]) -> str:
    """One block per line (the header and markers included), a blank line between."""
    return "\n\n".join(line for line in lines if line) + "\n"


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
    """The spans' text in reading order, one paragraph per line (unescaped)."""
    blocks = page_blocks(spans)
    vocabulary = Vocabulary([line.text for line in block.lines] for block in blocks)
    return "\n\n".join(p for block in blocks for p in paragraphs(block.lines, vocabulary))
