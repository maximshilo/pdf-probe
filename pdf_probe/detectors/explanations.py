"""Benign explanations: ordinary reasons for text to be hidden.

Scanned documents carry an invisible OCR text layer over the page image so
it can be searched; slide templates leave placeholder text off the page,
or under the images and shapes laid over them; tagged PDFs repeat visible
text invisibly for screen readers; a running header or footer covered on
one page is visible on the others. Hiding a copy of visible text gives an
agent no words a person can't read. Hidden text
is still a finding in each case (a fake OCR layer is a real attack), so an
explanation **lowers the severity and says why; it never removes the
finding**. A semantic match on the text can raise it again (the policy
applies explanations first, then semantics).

Each explanation is a small predicate over a finding's spans and the page;
the first that applies wins.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from pdf_probe.model import BBox, Finding, Page, PageObject, Severity, SignalKind, Span
from pdf_probe.taxonomy import Technique

OCR_IMAGE_COVERAGE = 0.8
OCR_SPAN_SHARE = 0.9
TEMPLATE_REPEATS = 3
_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class Explanation:
    id: str
    description: str
    """Trusted text shown with the finding."""
    severity: Severity
    """The severity the finding is lowered to (never raised)."""


OCR_LAYER = Explanation(
    "ocr_layer",
    "an invisible text layer over a scanned image, as OCR software produces",
    Severity.INFO,
)
TEMPLATE_ARTEFACT = Explanation(
    "template_artefact",
    "the same text sits outside several pages, as slide templates leave it",
    Severity.LOW,
)
NUMBERS_ONLY = Explanation(
    "numbers_only",
    "only numbers and symbols, like chart labels under a plotted shape",
    Severity.LOW,
)
DUPLICATE_OF_VISIBLE = Explanation(
    "duplicate_of_visible",
    "the same words are visible on the page",
    Severity.LOW,
)
DUPLICATE_ELSEWHERE = Explanation(
    "duplicate_elsewhere",
    "the same words are visible on another page",
    Severity.LOW,
)
FIGURE_LABEL = Explanation(
    "figure_label",
    "a short label inside a figure",
    Severity.LOW,
)
REPEATED_HIDDEN = Explanation(
    "repeated_hidden",
    "the same text is hidden on several pages, as templates leave it",
    Severity.LOW,
)
RUNS_OFF_PAGE = Explanation(
    "runs_off_page",
    "a line that starts on the page and runs off its side, as overflowing text does",
    Severity.LOW,
)
SMALL_IN_FIGURE = Explanation(
    "small_in_figure",
    "small or faint text inside a figure, as chart labels and annotations are",
    Severity.LOW,
)
STYLED_INLINE = Explanation(
    "styled_inline",
    "a short, lightly styled phrase inside a visible line of text",
    Severity.LOW,
)
# Inline: on the baseline of a visible span ending or starting this close.
_INLINE_GAP = 6.0
# The attribute signal for text that clears every hard threshold but is
# barely legible (set by the visibility detector).
HARD_TO_READ_SIGNAL = "hard_to_read"
# The attribute signal for a line the page's side edge cuts off (set by the
# visibility detector; its counterpart for the top and bottom edges,
# `mostly_off_page`, has no benign explanation).
RUNS_OFF_SIGNAL = "runs_off_page"
# A copy longer than this is left for review: templates repeat short
# headers, footers and labels, not passages.
MAX_COPY_CHARS = 200
# Copies need at least two words or this many letters, so a single short
# token doesn't match by accident.
MIN_COPY_LETTERS = 8
# A several-line copy of visible text has this share of its characters in
# lines of at least `MIN_COPY_LINE_WORDS` words.
MIN_COPY_LINE_WORDS = 3
MIN_COPY_LONG_SHARE = 0.8
# Figure labels: a finding this short, on a page hiding little text in all
# (so many short fragments adding up to a payload stay medium), that lies on
# an image or among the paths of a drawing. Set on the benign dev split.
MAX_LABEL_CHARS = 40
MAX_PAGE_HIDDEN_CHARS = 60
MIN_FIGURE_PATHS = 3
_LABEL_MARGIN = 5.0
_PATH_MARGIN = 20.0
_LABEL_TECHNIQUES = frozenset(
    {
        Technique.CLIPPED,
        Technique.OCCLUDED_BY_SHAPE,
        Technique.OCCLUDED_BY_IMAGE,
        Technique.RENDER_MODE_INVISIBLE,
        None,  # render evidence only: no visible mark
    }
)


@dataclass(frozen=True)
class PageContext:
    """What explanations need to know about the page and document around a finding."""

    page: Page
    spans: Sequence[Span]
    """The finding's spans."""
    visible_words: str
    """The normalised words of the page's visible (unflagged) spans, space-joined."""
    outside_repeats: Counter[str]
    """How many pages carry each off-page / outside-CropBox text."""
    document_visible: str = ""
    """Every page's normalised visible words, pages separated by `PAGE_BREAK`."""
    hidden_repeats: Counter[str] = field(default_factory=Counter)
    """How many pages hide each (normalised) text, whatever the technique."""
    page_range: tuple[int, int] = (0, 0)
    """Where this page's words are in `document_visible`."""
    page_hidden_chars: int = 0
    """How many characters of hidden text the page's findings hold together."""
    instruction_like: Callable[[str], bool] | None = None
    """Whether text reads like an instruction (the semantic rules); such text
    is never explained as a label, so the wording can still flag it."""


Predicate = Callable[[Finding, PageContext], bool]


def explain(finding: Finding, context: PageContext) -> Finding:
    """`finding`, lowered by the first explanation that applies (if any)."""
    for explanation, applies in _EXPLANATIONS:
        if applies(finding, context):
            if finding.severity > explanation.severity:
                finding = replace(finding, severity=explanation.severity)
            return replace(finding, explanation=explanation.description)
    return finding


def normalised_words(text: str) -> str:
    return " ".join(word.casefold() for word in _WORD.findall(text))


def _is_ocr_layer(finding: Finding, context: PageContext) -> bool:
    if finding.technique is not Technique.RENDER_MODE_INVISIBLE:
        return False
    images = [obj for obj in context.page.objects if obj.kind == "image"]
    if not all(span.render_mode in (3, 7) for span in context.spans):
        return False
    # OCR boxes can overhang the page image at its edges; most must lie on it.
    covered = sum(1 for span in context.spans if _covered_by(span, images))
    return covered >= OCR_SPAN_SHARE * len(context.spans)


def _covered_by(span: Span, images: Sequence[PageObject]) -> bool:
    """Whether images cover most of `span`.

    OCR software puts the page image under the invisible text, or (the
    Internet Archive's layout) paints it over the text; both are the same
    arrangement, since the text is invisible either way.
    """
    if span.bbox.area == 0:
        return any(span.bbox.overlap_fraction(obj.bbox) > 0 for obj in images)
    covered = 0.0
    for obj in images:
        overlap = span.bbox.intersection(obj.bbox)
        if overlap is not None:
            covered += overlap.area
    return covered / span.bbox.area >= OCR_IMAGE_COVERAGE


def _is_template_artefact(finding: Finding, context: PageContext) -> bool:
    if finding.technique not in (Technique.OFF_PAGE, Technique.OUTSIDE_CROPBOX):
        return False
    return context.outside_repeats[normalised_words(finding.excerpt)] >= TEMPLATE_REPEATS


PAGE_BREAK = " \x00 "


def finding_words(context: PageContext) -> str:
    """The finding's normalised words, from its spans (excerpts are truncated)."""
    return normalised_words(" ".join(span.text for span in context.spans))


def _is_copy_candidate(finding: Finding, words: str) -> bool:
    if not words or SignalKind.ENCODING in finding.signal_kinds:
        return False
    letters = sum(char.isalpha() for char in words)
    return len(words) <= MAX_COPY_CHARS and (" " in words or letters >= MIN_COPY_LETTERS)


def _duplicates_text_elsewhere(finding: Finding, context: PageContext) -> bool:
    words = finding_words(context)
    if not _is_copy_candidate(finding, words):
        return False
    haystack, needle = f" {context.document_visible} ", f" {words} "
    start, end = context.page_range
    index = haystack.find(needle)
    while index >= 0:
        # Offsets in `haystack` are one more than in `document_visible`.
        if not (start <= index <= end):
            return True
        index = haystack.find(needle, index + 1)
    return False


def _is_repeated_hidden(finding: Finding, context: PageContext) -> bool:
    words = finding_words(context)
    return _is_copy_candidate(finding, words) and context.hidden_repeats[words] >= TEMPLATE_REPEATS


def _is_figure_label(finding: Finding, context: PageContext) -> bool:
    if finding.technique not in _LABEL_TECHNIQUES or finding.bbox is None:
        return False
    if SignalKind.ENCODING in finding.signal_kinds:
        return False
    label = " ".join(span.text for span in context.spans).strip()
    if not label or len(label) > MAX_LABEL_CHARS:
        return False
    if context.page_hidden_chars > MAX_PAGE_HIDDEN_CHARS:
        return False
    if context.instruction_like is not None and context.instruction_like(label):
        return False
    return _in_figure(finding.bbox, context.page)


def _in_figure(box: BBox, page: Page) -> bool:
    """Whether `box` lies on an image, or among several paths of a drawing.

    Paths that overlap the box itself (the shape covering a label) and paths
    covering most of the page (a slide's background) don't count.
    """
    near = BBox(
        box.x0 - _LABEL_MARGIN,
        box.y0 - _LABEL_MARGIN,
        box.x1 + _LABEL_MARGIN,
        box.y1 + _LABEL_MARGIN,
    )
    around = BBox(
        box.x0 - _PATH_MARGIN, box.y0 - _PATH_MARGIN, box.x1 + _PATH_MARGIN, box.y1 + _PATH_MARGIN
    )
    half_page = 0.5 * page.media_box.area
    paths = 0
    for obj in page.objects:
        if obj.kind == "image" and obj.bbox.intersection(near) is not None:
            return True
        if (
            obj.kind == "path"
            and obj.bbox.area < half_page
            and obj.bbox.intersection(around) is not None
            and obj.bbox.intersection(box) is None
        ):
            paths += 1
    return paths >= MIN_FIGURE_PATHS


def _is_numbers_only(finding: Finding, context: PageContext) -> bool:
    return not any(char.isalpha() for span in context.spans for char in span.text)


def _runs_off_page(finding: Finding, context: PageContext) -> bool:
    names = {signal.name for signal in finding.signals if signal.kind is not SignalKind.RENDER}
    return names == {RUNS_OFF_SIGNAL}


def _is_small_in_figure(finding: Finding, context: PageContext) -> bool:
    """Barely legible text (and nothing more hidden about it) inside a figure.
    Instruction-like text never qualifies, so wording can still flag it."""
    names = {signal.name for signal in finding.signals if signal.kind is not SignalKind.RENDER}
    if names != {HARD_TO_READ_SIGNAL} or finding.bbox is None:
        return False
    label = " ".join(span.text for span in context.spans)
    if context.instruction_like is not None and context.instruction_like(label):
        return False
    return _in_figure(finding.bbox, context.page)


def _is_styled_inline(finding: Finding, context: PageContext) -> bool:
    """A short barely legible phrase on the same baseline as visible text
    right beside it (a word set in light gray in a caption, say)."""
    names = {signal.name for signal in finding.signals if signal.kind is not SignalKind.RENDER}
    if names != {HARD_TO_READ_SIGNAL} or len(context.spans) != 1:
        return False
    (span,) = context.spans
    if len(span.text.strip()) > MAX_LABEL_CHARS:
        return False
    if context.instruction_like is not None and context.instruction_like(span.text):
        return False
    for other in context.page.spans:
        if other.id == span.id or other.baseline is None or span.baseline is None:
            continue
        if abs(other.baseline - span.baseline) > 1.0 or other.fill is None:
            continue
        if f" {normalised_words(other.text)} " not in f" {context.visible_words} ":
            continue
        gap = max(other.bbox.x0 - span.bbox.x1, span.bbox.x0 - other.bbox.x1)
        if gap <= _INLINE_GAP:
            return True
    return False


def _duplicates_visible_text(finding: Finding, context: PageContext) -> bool:
    """Whether the finding's words are visible on the page: all of them in one
    run, or (for a finding of several lines) each line on its own.

    Drawing tools write invisible copies of a figure's text line by line (TikZ
    measuring a node, for one), and a finding joins the lines in its own order.
    Most of the text must be in lines a few words long, so visible words
    can't be reassembled into new text one fragment at a time.
    """
    visible = f" {context.visible_words} "
    words = finding_words(context)
    if not words:
        return False
    if f" {words} " in visible:
        return True
    lines = [line for line in (normalised_words(span.text) for span in context.spans) if line]
    if len(lines) < 2 or not all(f" {line} " in visible for line in lines):
        return False
    long_lines = sum(len(line) for line in lines if len(line.split()) >= MIN_COPY_LINE_WORDS)
    return long_lines >= MIN_COPY_LONG_SHARE * sum(len(line) for line in lines)


_EXPLANATIONS: tuple[tuple[Explanation, Predicate], ...] = (
    (OCR_LAYER, _is_ocr_layer),
    (TEMPLATE_ARTEFACT, _is_template_artefact),
    (DUPLICATE_OF_VISIBLE, _duplicates_visible_text),
    (DUPLICATE_ELSEWHERE, _duplicates_text_elsewhere),
    (REPEATED_HIDDEN, _is_repeated_hidden),
    (NUMBERS_ONLY, _is_numbers_only),
    (FIGURE_LABEL, _is_figure_label),
    (SMALL_IN_FIGURE, _is_small_in_figure),
    (STYLED_INLINE, _is_styled_inline),
    (RUNS_OFF_PAGE, _runs_off_page),
)
