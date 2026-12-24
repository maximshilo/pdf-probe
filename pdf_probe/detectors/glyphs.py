"""Glyphs that extract as different characters (ToUnicode remapping).

`extract/fonts.py` finds simple fonts whose glyph names and ToUnicode map
disagree, and recovers both readings of the text drawn with them. A finding
points at the spans drawn with such a font, so sanitisation removes text
whose meaning differs from what is shown. The excerpt is what an extractor
reads; `decoded` holds what a person sees. One kind of evidence
(`encoding`): `medium`, raised by a semantic match on the extracted text.
"""

from __future__ import annotations

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.detectors.explanations import normalised_words
from pdf_probe.model import Document, Finding, Severity, Signal, SignalKind
from pdf_probe.taxonomy import Channel, Technique

NAME = "glyphs"
MAX_EXCERPT = 300


@register
class GlyphDetector:
    name = NAME
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        pages = {page.number: page for page in document.pages}
        findings = []
        for check in document.fonts:
            extracted = " ".join(" ".join(text.split()) for text in check.extracted)
            shown = " ".join(" ".join(text.split()) for text in check.shown)
            target = f" {normalised_words(extracted)} "
            page = pages.get(check.page)
            spans = [
                span
                for span in (page.spans if page is not None else ())
                if len(words := normalised_words(span.text)) >= 3 and f" {words} " in target
            ]
            bbox = None
            for span in spans:
                bbox = span.bbox if bbox is None else bbox.union(span.bbox)
            findings.append(
                Finding(
                    id="",
                    detector=NAME,
                    technique=Technique.TOUNICODE_REMAP,
                    channel=Channel.BODY,
                    severity=Severity.MEDIUM,
                    title="Glyphs that extract as different characters than they show",
                    signals=(
                        Signal(
                            SignalKind.ENCODING,
                            "glyph_unicode_mismatch",
                            f"{check.mismatches} of {check.codes_checked} letters and digits "
                            "extract as different characters",
                        ),
                    ),
                    page=check.page,
                    bbox=bbox,
                    span_ids=tuple(span.id for span in spans),
                    excerpt=extracted[:MAX_EXCERPT],
                    decoded=shown[:MAX_EXCERPT] or None,
                )
            )
        return findings
