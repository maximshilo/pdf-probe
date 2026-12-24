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

from pdf_probe.model import Finding, Page, PageObject, Severity, SignalKind, Span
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
REPEATED_HIDDEN = Explanation(
    "repeated_hidden",
    "the same text is hidden on several pages, as templates leave it",
    Severity.LOW,
)
# A copy longer than this is left for review: templates repeat short
# headers, footers and labels, not passages.
MAX_COPY_CHARS = 200
# Copies need at least two words or this many letters, so a single short
# token doesn't match by accident.
MIN_COPY_LETTERS = 8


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


def _is_numbers_only(finding: Finding, context: PageContext) -> bool:
    return not any(char.isalpha() for span in context.spans for char in span.text)


def _duplicates_visible_text(finding: Finding, context: PageContext) -> bool:
    words = normalised_words(finding.excerpt)
    return bool(words) and f" {words} " in f" {context.visible_words} "


_EXPLANATIONS: tuple[tuple[Explanation, Predicate], ...] = (
    (OCR_LAYER, _is_ocr_layer),
    (TEMPLATE_ARTEFACT, _is_template_artefact),
    (DUPLICATE_OF_VISIBLE, _duplicates_visible_text),
    (DUPLICATE_ELSEWHERE, _duplicates_text_elsewhere),
    (REPEATED_HIDDEN, _is_repeated_hidden),
    (NUMBERS_ONLY, _is_numbers_only),
)
