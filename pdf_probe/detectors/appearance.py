"""Annotations and form fields that store one text and show another (D-053).

What a person sees of a FreeText comment or a filled-in field is its
appearance, and that is what goes into the content. The text it stores
(`/Contents`, a field's `/V`) is what an agent reading the raw PDF gets,
and what a viewer may show on request. When the two say different things,
the document tells the agent one story and the person another: a `low`
finding, raised by its wording like any other, with the stored text as its
excerpt. The stored text never reaches the content.

Appearances that show only the start of a long text (a box too small for
it) aren't a difference.
"""

from __future__ import annotations

import re

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.model import BBox, ChannelText, Document, Finding, Page, Severity, Signal, SignalKind
from pdf_probe.taxonomy import Channel

NAME = "appearance"
_WORD = re.compile(r"\w+")
MAX_EXCERPT = 300
TITLES = {
    Channel.ANNOTATION: "An annotation stores different text from what it shows",
    Channel.FORM_FIELD: "A form field stores a different value from what it shows",
}


@register
class AppearanceDetector:
    name = NAME
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        pages = {page.number: page for page in document.pages}
        findings = []
        for item in document.channels:
            if item.channel not in TITLES or item.hidden or item.page is None or item.bbox is None:
                continue
            if item.location.endswith("default value"):
                continue  # what the field resets to, not what it holds
            page = pages.get(item.page)
            if page is None:
                continue
            shown = _shown(page, item.channel, item.bbox)
            if shown and _differs(item.text, shown):
                findings.append(_finding(item, shown))
        return findings


def _shown(page: Page, channel: Channel, box: BBox) -> str:
    """The text the page shows inside `box` for an annotation or field."""
    return " ".join(
        span.text
        for span in page.spans
        if span.channel is channel and not span.generated and _centre_in(span.bbox, box)
    )


def _centre_in(box: BBox, area: BBox) -> bool:
    x, y = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
    return area.x0 <= x <= area.x1 and area.y0 <= y <= area.y1


def _differs(stored: str, shown: str) -> bool:
    kept = _WORD.findall(stored.casefold())
    drawn = _WORD.findall(shown.casefold())
    if not kept or not drawn:
        return False
    return kept[: len(drawn)] != drawn


def _finding(item: ChannelText, shown: str) -> Finding:
    words = len(_WORD.findall(shown))
    return Finding(
        id="",
        detector=NAME,
        technique=None,
        channel=item.channel,
        severity=Severity.LOW,
        title=TITLES[item.channel],
        signals=(
            Signal(
                SignalKind.STRUCTURE,
                "stored_text_differs",
                f"it shows {words} word{'s' if words != 1 else ''} that don't match what it stores",
            ),
        ),
        page=item.page,
        location=item.location,
        bbox=item.bbox,
        excerpt=item.text[:MAX_EXCERPT],
    )
