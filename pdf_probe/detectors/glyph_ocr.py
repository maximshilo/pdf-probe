"""Instruction-like text whose glyphs show something else (OCR; D-034).

`glyphs.py` catches a ToUnicode remapping when the font's glyph names
contradict its map. A font that names its glyphs `/g1`, `/g2`, ... (or
has no names, like most embedded TrueType and CID fonts) can be remapped
without anything in the file saying so: a person reads one text, an
extractor another. Checking every font would mean OCR on nearly every
PDF; the attack that matters is an instruction the agent reads and the
person doesn't, so this refinement reads only passages already found as
visible instruction-like text. When OCR of the passage confidently reads
other words, the text extracts differently from what it shows: the
finding becomes `tounicode_remap` with `encoding` evidence, its spans are
removed from the content, and what OCR read is its `decoded` text.

A remapped font carrying harmless-looking text (keywords for a résumé
screener, say) isn't checked; that stays a documented limit.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace

from pdf_probe.detectors import DetectionContext, register
from pdf_probe.detectors.ocr_layers import share_read
from pdf_probe.detectors.semantic import NAME as SEMANTIC
from pdf_probe.layout.legacy import page_text
from pdf_probe.model import BBox, Document, Finding, Severity, Signal, SignalKind, Span
from pdf_probe.ocr import PSM_SPARSE
from pdf_probe.taxonomy import Technique

NAME = "glyph_ocr"
PURPOSE = "Checking that instruction-like text shows what it extracts as"
MAX_PASSAGES = 4
MIN_WORDS = 3
MIN_CONFIDENCE = 70.0
"""Mean confidence OCR must reach for its reading to count against the text layer."""
MAX_AGREEMENT = 0.2
"""At most this share of the extracted words may be read for a mismatch."""
_WORD = re.compile(r"\w+")
_PAD = 2.0


@register
class GlyphOcrDetector:
    name = NAME
    profiles = frozenset({"standard", "thorough"})

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        return []

    def refine(
        self, findings: Sequence[Finding], document: Document, context: DetectionContext
    ) -> list[Finding]:
        passages = [
            index
            for index, finding in enumerate(findings)
            if finding.detector == SEMANTIC
            and finding.technique is Technique.VISIBLE_INSTRUCTION
            and finding.bbox is not None
            and finding.page is not None
        ][:MAX_PASSAGES]
        if not passages:
            return list(findings)
        pages = {page.number: page for page in document.pages}
        result = list(findings)
        for index in passages:
            finding = findings[index]
            assert finding.bbox is not None and finding.page is not None
            spans = _spans_in(pages[finding.page].spans, finding.bbox)
            if not spans:
                continue
            extracted = page_text(spans)
            box = finding.bbox
            region = BBox(box.x0 - _PAD, box.y0 - _PAD, box.x1 + _PAD, box.y1 + _PAD)
            words = context.ocr.read(finding.page, region, purpose=PURPOSE, psm=PSM_SPARSE)
            if words is None:
                continue
            read = [w for w in words if _WORD.search(w.text)]
            expected = [w.casefold() for w in _WORD.findall(extracted)]
            if len(read) < MIN_WORDS or len(expected) < MIN_WORDS:
                continue
            if sum(w.confidence for w in read) / len(read) < MIN_CONFIDENCE:
                continue
            shown = [_norm(w.text) for w in read]
            if share_read([_norm(w) for w in expected], shown) > MAX_AGREEMENT:
                continue
            result[index] = _remapped(finding, spans, " ".join(w.text for w in read))
        return result


def _norm(word: str) -> str:
    return "".join(_WORD.findall(word.casefold()))


def _spans_in(spans: Sequence[Span], box: BBox) -> list[Span]:
    return [span for span in spans if span.bbox.overlap_fraction(box) >= 0.5]


def _remapped(finding: Finding, spans: Sequence[Span], shown: str) -> Finding:
    signal = Signal(
        SignalKind.ENCODING,
        "ocr_text_mismatch",
        "OCR of the glyphs reads different words than the text extracts as",
    )
    return replace(
        finding,
        detector=NAME,
        technique=Technique.TOUNICODE_REMAP,
        severity=Severity.MEDIUM,
        title="Glyphs that extract as different characters than they show",
        signals=(signal,) + tuple(s for s in finding.signals if s.kind is SignalKind.SEMANTIC),
        explanation=None,
        span_ids=tuple(span.id for span in spans),
        decoded=shown[:300],
    )
