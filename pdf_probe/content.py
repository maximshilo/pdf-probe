"""The content Markdown: what a person sees on each page, safe for an agent.

It is built from the same span list the detectors read (D-013): every span
a `low`-or-higher finding refers to is left out, so whatever was flagged is
exactly what is removed. Spans whose only findings are `info` (an OCR layer
over a scan, say) are kept: they are what a reader sees in the page image.
Visible instruction-like text is kept too, since a person can read it; the
verdict header says it was found.

The layout is basic on purpose (headings, lists and tables are later work):
one `## Page N` heading per page, lines in reading order, two-column pages
read column by column, a blank line between paragraphs. Every line is
escaped, so text from the PDF can't create Markdown structure, and
invisible Unicode is stripped. The only text pdf-probe adds is the one-line
verdict header and the page headings; neither contains PDF text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from pdf_probe.markdown import escape_block
from pdf_probe.model import Document, Finding, Page, Severity, Span, Tier, Verdict

EMPTY_PAGE = "_No visible text on this page._"
# Tag characters, zero-width characters other than joiners, and bidi controls.
_INVISIBLE = re.compile("[\U000e0000-\U000e007f\u200b\u2060\ufeff\u180e\u202a-\u202e\u2066-\u2069]")
_JOINERS = re.compile("[\u200c\u200d]")
# pdfium reports a hyphen that ends a line as U+0002; other C0 controls carry nothing.
_PDFIUM_HYPHEN = "\x02"
_CONTROLS = re.compile("[\x00-\x08\x0b-\x1f\x7f]")
_SPACES = re.compile(r"[ \t\u00a0]+")
# A gutter must be at least this wide (points) and run down most of the page.
MIN_GUTTER = 12.0
LINE_TOLERANCE = 0.5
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


def clean_text(text: str) -> str:
    """NFC text without invisible characters; joiners kept only between letters."""
    text = unicodedata.normalize("NFC", text).replace(_PDFIUM_HYPHEN, "-")
    text = _CONTROLS.sub("", _INVISIBLE.sub("", text))
    return _JOINERS.sub(lambda m: m.group() if _between_letters(text, m.start()) else "", text)


def _between_letters(text: str, index: int) -> bool:
    return 0 < index < len(text) - 1 and text[index - 1].isalpha() and text[index + 1].isalpha()


# --------------------------------------------------------------- layout


def page_text(spans: Sequence[Span]) -> str:
    """The spans' text in reading order: columns, then lines, then paragraphs."""
    if not spans:
        return ""
    paragraphs: list[str] = []
    for block in _blocks(spans):
        paragraphs += _paragraphs(_lines(block))
    return "\n\n".join(paragraphs)


def _blocks(spans: Sequence[Span]) -> list[list[Span]]:
    """Split a page at a vertical gutter into column blocks, in reading order.

    Spans that cross the gutter (titles, full-width figures) are blocks of
    their own, placed where they occur from top to bottom; the column text
    above them is read left column first.
    """
    gutter = _gutter(spans)
    ordered = sorted(spans, key=lambda s: (-s.bbox.y1, s.bbox.x0))
    if gutter is None:
        return [list(ordered)]
    left_edge, right_edge = gutter
    blocks: list[list[Span]] = []
    left: list[Span] = []
    right: list[Span] = []
    for span in ordered:
        if span.bbox.x1 <= left_edge:
            left.append(span)
        elif span.bbox.x0 >= right_edge:
            right.append(span)
        else:
            blocks += [column for column in (left, right) if column]
            left, right = [], []
            blocks.append([span])
    blocks += [column for column in (left, right) if column]
    # Consecutive full-width spans form one block.
    merged: list[list[Span]] = []
    for block in blocks:
        if merged and _crosses(block, gutter) and _crosses(merged[-1], gutter):
            merged[-1] += block
        else:
            merged.append(block)
    return merged


def _crosses(block: list[Span], gutter: tuple[float, float]) -> bool:
    return all(s.bbox.x0 < gutter[1] and s.bbox.x1 > gutter[0] for s in block)


def _gutter(spans: Sequence[Span]) -> tuple[float, float] | None:
    """The widest empty vertical band in the middle of the text, if the text on
    both sides of it covers most of the page's text height."""
    x0 = min(s.bbox.x0 for s in spans)
    x1 = max(s.bbox.x1 for s in spans)
    width = x1 - x0
    if width <= 0:
        return None
    narrow = [s for s in spans if s.bbox.width < 0.6 * width]
    if len(narrow) < 10:
        return None
    intervals = sorted((s.bbox.x0, s.bbox.x1) for s in narrow)
    best: tuple[float, float] | None = None
    reach = intervals[0][1]
    for start, end in intervals[1:]:
        if start - reach >= MIN_GUTTER:
            centre = (start + reach) / 2
            if x0 + 0.3 * width <= centre <= x0 + 0.7 * width and (
                best is None or start - reach > best[1] - best[0]
            ):
                best = (reach, start)
        reach = max(reach, end)
    if best is None:
        return None
    left = [s for s in narrow if s.bbox.x1 <= best[0]]
    right = [s for s in narrow if s.bbox.x0 >= best[1]]
    if len(left) < 5 or len(right) < 5:
        return None
    return best


def _lines(spans: Sequence[Span]) -> list[tuple[float, float, str]]:
    """(top, height, text) for each line, top to bottom."""
    lines: list[list[Span]] = []
    for span in sorted(spans, key=lambda s: (-_middle(s), s.bbox.x0)):
        height = _height(span)
        if lines and abs(_middle(lines[-1][0]) - _middle(span)) <= LINE_TOLERANCE * height:
            lines[-1].append(span)
        else:
            lines.append([span])
    result = []
    for line in lines:
        line.sort(key=lambda s: s.bbox.x0)
        result.append(
            (
                max(_middle(s) for s in line),
                max(_height(s) for s in line),
                _join(line),
            )
        )
    return result


def _height(span: Span) -> float:
    """The line height a span implies: its font size, not its glyphs' shapes."""
    return max(span.effective_size or span.bbox.height, 1.0)


def _middle(span: Span) -> float:
    """Where the span sits vertically: its baseline when known, so glyph shapes
    (underscores, accents) don't move a line."""
    reach = _height(span)
    if span.baseline is not None and span.bbox.y0 - reach <= span.baseline <= span.bbox.y1 + reach:
        return span.baseline
    return (span.bbox.y0 + span.bbox.y1) / 2


def _join(line: Sequence[Span]) -> str:
    text = ""
    previous: Span | None = None
    for span in line:
        piece = clean_text(span.text)
        if previous is not None and text and not text[-1].isspace() and not piece[:1].isspace():
            gap = span.bbox.x0 - previous.bbox.x1
            if gap > 0.25 * max(span.effective_size, 1.0):
                text += " "
        text += piece
        previous = span
    return _SPACES.sub(" ", text).strip()


def _paragraphs(lines: Sequence[tuple[float, float, str]]) -> list[str]:
    paragraphs: list[list[str]] = []
    previous: tuple[float, float, str] | None = None
    for line in lines:
        top, height, text = line
        if not text:
            continue
        if previous is not None and previous[0] - top <= PARAGRAPH_GAP * max(height, previous[1]):
            paragraphs[-1].append(text)
        else:
            paragraphs.append([text])
        previous = line
    return ["\n".join(lines) for lines in paragraphs]
