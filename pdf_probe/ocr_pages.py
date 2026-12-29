"""Pages that only show pictures of text, read with OCR for the content.

A scan without a text layer, a screenshot, a slide exported as an image,
or text drawn as vector outlines gives the agent nothing: the page has no
text to extract while a person reads it. With `--ocr on` (or the
`thorough` profile) such pages are rendered and read by Tesseract (D-034),
and their paragraphs go into the content after a `<!-- page N (ocr) -->`
marker. What OCR reads is visible text, so the wording check reads it too;
it is never hidden text, and it is escaped like any PDF text.

A page qualifies when it has (almost) no text of its own but shows a lot:
images over a good part of it, or many vector paths.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from pdf_probe.model import UNREAD_PAGE, BBox, Document, Finding, Page
from pdf_probe.ocr import PSM_PAGE, Access, Word
from pdf_probe.taxonomy import Channel

PURPOSE = "Reading pages that are only images of text"
MAX_TEXT_LETTERS = 20
"""A page with more letters of its own text than this isn't read."""
MIN_IMAGE_SHARE = 0.25
"""...and it needs images over this share of its visible area,"""
MIN_PATHS = 150
"""...or at least this many vector paths (text drawn as outlines)."""
MIN_CONFIDENCE = 50.0
"""Paragraphs whose words OCR is less sure of than this (on average) are dropped."""
MIN_WORDS = 2


@dataclass(frozen=True)
class OcrParagraph:
    text: str
    bbox: BBox


@dataclass(frozen=True)
class OcrPage:
    number: int
    paragraphs: tuple[OcrParagraph, ...]


def candidates(document: Document) -> list[Page]:
    """The pages that look like pictures of text."""
    found = []
    for page in document.pages:
        letters = sum(char.isalpha() for span in page.spans for char in span.text)
        if letters > MAX_TEXT_LETTERS:
            continue
        area = page.crop_box.area or 1.0
        images = sum(
            overlap.area
            for obj in page.objects
            if obj.kind == "image" and (overlap := obj.bbox.intersection(page.crop_box))
        )
        paths = sum(1 for obj in page.objects if obj.kind == "path")
        if images >= MIN_IMAGE_SHARE * area or paths >= MIN_PATHS:
            found.append(page)
    return found


def read(document: Document, access: Access) -> dict[int, OcrPage]:
    """OCR of every candidate page that reads as text, by page number."""
    pages: dict[int, OcrPage] = {}
    for page in candidates(document):
        words = access.read(page.number, None, purpose=PURPOSE, psm=PSM_PAGE)
        if words is None:
            break
        paragraphs = paragraphs_of(words)
        if paragraphs:
            pages[page.number] = OcrPage(page.number, tuple(paragraphs))
    return pages


def paragraphs_of(
    words: list[Word], *, min_words: int = MIN_WORDS, min_confidence: float = MIN_CONFIDENCE
) -> list[OcrParagraph]:
    """Tesseract's paragraphs (block, paragraph), each as one line of text,
    in its reading order; words broken by a hyphen at a line end are joined."""
    grouped: dict[tuple[int, int], list[Word]] = {}
    for word in words:
        grouped.setdefault((word.block, word.paragraph), []).append(word)
    paragraphs = []
    for members in grouped.values():
        if len(members) < min_words:
            continue
        if statistics.mean(w.confidence for w in members) < min_confidence:
            continue
        text = ""
        line = None
        for word in members:
            if not text:
                text = word.text
            elif word.line != line and text.endswith("-") and text[-2:-1].isalpha():
                text = text[:-1] + word.text
            else:
                text += " " + word.text
            line = word.line
        box = members[0].box
        for word in members[1:]:
            box = box.union(word.box)
        paragraphs.append(OcrParagraph(text, box))
    return paragraphs


PLACES_PURPOSE = "Reading drawn text, handwriting and what annotations draw"
MIN_PLACE_CONFIDENCE = 60.0
"""A place is read only when OCR is this sure of its words (on average);
a lone word (a stamp's) counts, unlike on whole pages."""
PLACE_MARGIN = 4.0
"""Points of page added around a place before it is read."""


def read_places(
    places: Sequence[Finding], access: Access, annotated: Access
) -> tuple[dict[int, OcrPage], dict[tuple[int, BBox], tuple[OcrParagraph, ...]]]:
    """OCR of the places pdf-probe couldn't read otherwise (D-048, D-054):
    whole pages of pictures, and regions of drawn text, handwriting or what
    annotations draw (rendered with annotations, by `annotated`). Returns
    the pages and the regions that read as text; the rest stay unread."""
    pages: dict[int, OcrPage] = {}
    regions: dict[tuple[int, BBox], tuple[OcrParagraph, ...]] = {}
    for place in places:
        if place.page is None or place.bbox is None:
            continue
        whole = any(signal.detail == UNREAD_PAGE for signal in place.signals)
        reader = annotated if place.channel is Channel.ANNOTATION else access
        region = None if whole else _grown(place.bbox, PLACE_MARGIN)
        words = reader.read(place.page, region, purpose=PLACES_PURPOSE, psm=PSM_PAGE)
        if not words:
            continue
        if whole:
            paragraphs = paragraphs_of(words)
            if paragraphs:
                pages[place.page] = OcrPage(place.page, tuple(paragraphs))
            continue
        found = paragraphs_of(words, min_words=1, min_confidence=MIN_PLACE_CONFIDENCE)
        if found:
            regions[(place.page, place.bbox)] = tuple(found)
    return pages, regions


def _grown(box: BBox, margin: float) -> BBox:
    return BBox(box.x0 - margin, box.y0 - margin, box.x1 + margin, box.y1 + margin)
