"""Checking invisible "OCR layers" against the image under them (D-034).

A scanned page carries invisible text over its image so it can be
searched; pdf-probe explains such text as an OCR layer and lowers it to
`info` (D-021), since it is what a person reads off the image. A fake
layer (an instruction drawn invisibly over a logo, a photo, or a scan of
different text) looks the same to every attribute check. With OCR, the
claim can be tested: read a few sampled lines of the image and compare
their words with the layer's.

- **Agrees** (most sampled lines read the same words): the explanation
  stands, and says it was checked.
- **Contradicts** (no sampled line agrees, at least two disagree, or the
  only one does): the explanation goes, the finding is `medium` again
  with render evidence (`ocr_mismatch`), and wording can raise it.
- **Can't tell** (OCR reads too little to decide, fails or is over
  budget): the explanation stands and an analysis gap says the layer
  wasn't verified.

Only lines that read like text are sampled, and a layer that is mostly
noise (what OCR software reads off a photo) isn't checked at all: it
holds nothing a payload would look like.

Only the `standard` and `thorough` profiles check; `fast` renders nothing.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from pdf_probe.detectors import DetectionContext
from pdf_probe.detectors.explanations import OCR_LAYER
from pdf_probe.model import AnalysisGap, BBox, Document, Finding, Severity, Signal, SignalKind, Span
from pdf_probe.ocr import PSM_SPARSE

PURPOSE = "Checking invisible text layers against the page images"
MAX_FINDINGS = 5
"""OCR-layer findings (one per page, usually) checked per document, spread out."""
LINES_PER_FINDING = 3
MIN_LINE_WORDS = 3
WORDY_SHARE = 0.6
MAX_SINGLES = 0.15
MIN_WORD_LENGTH = 4.0
MIN_WORDY_LINES = 0.5
"""A layer is checked when at least this share of its lines read as text."""
"""Mean length of those words (English prose: about 5)."""
WORD_SIMILARITY = 0.75
AGREE = 0.5
"""A line agrees when this share of its words is read (fuzzily) by OCR..."""
DISAGREE = 0.2
"""...and disagrees below this share."""
_WORD = re.compile(r"\w+")
_PAD = 2.0


@dataclass(frozen=True)
class Verdict:
    agree: int
    disagree: int
    unsure: int

    @property
    def sampled(self) -> int:
        return self.agree + self.disagree + self.unsure

    @property
    def contradicts(self) -> bool:
        return self.agree == 0 and self.disagree >= min(2, self.sampled) and self.disagree > 0

    @property
    def confirms(self) -> bool:
        return self.agree > 0 and self.agree >= self.disagree


NOT_TEXT = Verdict(0, 0, 0)
"""A layer of OCR noise rather than text: not checked."""


def verify(findings: list[Finding], document: Document, context: DetectionContext) -> list[Finding]:
    """`findings` with each sampled OCR-layer finding confirmed or
    contradicted; layers that couldn't be checked are gaps (`context.ocr`)."""
    if context.render is None:
        return findings
    layers = [i for i, f in enumerate(findings) if f.explanation == OCR_LAYER.description]
    if not layers:
        return findings
    if not context.ocr.available:
        context.ocr.unavailable(PURPOSE)
        return findings
    spans = {span.id: span for span in document.spans()}
    result = list(findings)
    unverified: list[int] = []
    for index in _spread(layers, MAX_FINDINGS):
        finding = findings[index]
        members = [spans[span_id] for span_id in finding.span_ids if span_id in spans]
        verdict = _check(members, context)
        if verdict is NOT_TEXT:
            continue
        if verdict is None or not (verdict.contradicts or verdict.confirms):
            if finding.page is not None:
                unverified.append(finding.page)
            continue
        if verdict.contradicts:
            result[index] = _contradicted(finding, verdict)
        else:
            result[index] = replace(
                finding, explanation=f"{OCR_LAYER.description}; OCR of the image agrees"
            )
    if unverified:
        pages = ", ".join(str(page) for page in sorted(set(unverified)))
        context.ocr.gaps.append(
            AnalysisGap(
                "ocr",
                f"the invisible text layer on page{'s' if len(set(unverified)) > 1 else ''} "
                f"{pages} couldn't be checked against the image (OCR read too little)",
            )
        )
    return result


def _spread(indexes: Sequence[int], count: int) -> list[int]:
    """Up to `count` of `indexes`, evenly spread (first and last included)."""
    if len(indexes) <= count:
        return list(indexes)
    step = (len(indexes) - 1) / (count - 1)
    return sorted({indexes[round(i * step)] for i in range(count)})


def _check(members: Sequence[Span], context: DetectionContext) -> Verdict | None:
    """Compare up to LINES_PER_FINDING lines of the layer with OCR of the
    same band of the image. A line is every member span on the sampled
    span's baseline (OCR layers often have one span per word); the band
    spans them, which on a page in columns crosses several, so Tesseract
    reads it as sparse text rather than as one line."""
    lines = _lines(members)
    lines.sort(key=lambda line: -sum(c.isalpha() for span in line for c in span.text))
    wordy = [line for line in lines if _wordy(line)]
    lettered = [line for line in lines if _letters(line) > 0]
    if not wordy or len(wordy) < MIN_WORDY_LINES * len(lettered):
        # Mostly noise (a layer OCR software read off a photo or a stain):
        # nothing a payload would look like, and nothing to compare.
        return NOT_TEXT
    sampled = wordy[:LINES_PER_FINDING]
    agree = disagree = unsure = 0
    for line in sampled:
        top = max(span.bbox.y1 for span in line)
        bottom = min(span.bbox.y0 for span in line)
        left = min(span.bbox.x0 for span in line)
        right = max(span.bbox.x1 for span in line)
        pad = 0.15 * (top - bottom)
        region = BBox(left - _PAD, bottom - pad, right + _PAD, top + pad)
        words = context.ocr.read(line[0].page, region, purpose=PURPOSE, psm=PSM_SPARSE)
        if words is None:
            return None
        # Every word, whatever its confidence: a genuine layer and a fresh
        # reading of the same image agree even where both are unsure.
        read = [_norm(w.text) for w in words]
        expected = [_norm(w) for span in line for w in _WORD.findall(span.text)]
        share = _share_read(expected, [w for w in read if w])
        if share >= AGREE:
            agree += 1
        elif share < DISAGREE:
            disagree += 1
        else:
            unsure += 1
    return Verdict(agree, disagree, unsure)


def _lines(members: Sequence[Span]) -> list[list[Span]]:
    """Member spans grouped by line (vertical centres within half a line)."""
    lines: list[list[Span]] = []
    for span in sorted(members, key=lambda s: -(s.bbox.y0 + s.bbox.y1)):
        centre = (span.bbox.y0 + span.bbox.y1) / 2
        if lines:
            last = lines[-1][0].bbox
            if abs((last.y0 + last.y1) / 2 - centre) <= 0.5 * max(last.height, 1.0):
                lines[-1].append(span)
                continue
        lines.append([span])
    return lines


def _wordy(line: Sequence[Span]) -> bool:
    """Whether a line reads like text: at least MIN_LINE_WORDS words of three
    letters or more, making up most of its tokens, with few one-letter
    tokens. OCR layers also hold
    noise read off stains and figures ("¥) ite é ir"), which the image
    can't confirm; a payload is always made of words."""
    if any(abs(span.rotation) > 1 for span in line):
        # Turned text: a horizontal band of the image can't show it.
        return False
    tokens = [token for span in line for token in _WORD.findall(span.text)]
    words = [token for token in tokens if len(token) >= 3 and token.isalpha()]
    singles = sum(len(token) == 1 for token in tokens)
    return (
        len(words) >= MIN_LINE_WORDS
        and len(words) >= WORDY_SHARE * len(tokens)
        and singles <= MAX_SINGLES * len(tokens)
        and sum(len(word) for word in words) >= MIN_WORD_LENGTH * len(words)
    )


def _letters(line: Sequence[Span]) -> int:
    return sum(c.isalpha() for span in line for c in span.text)


def _norm(word: str) -> str:
    return "".join(_WORD.findall(word.casefold()))


def _share_read(expected: Sequence[str], read: Sequence[str]) -> float:
    """The share of `expected` words that some OCR word resembles."""
    expected = [word for word in expected if word]
    if not expected:
        return 1.0
    found = 0
    for word in expected:
        if any(
            difflib.SequenceMatcher(None, word, candidate).ratio() >= WORD_SIMILARITY
            for candidate in read
        ):
            found += 1
    return found / len(expected)


def _contradicted(finding: Finding, verdict: Verdict) -> Finding:
    signal = Signal(
        SignalKind.RENDER,
        "ocr_mismatch",
        f"OCR of the image under it reads different text "
        f"({verdict.agree} of {verdict.sampled} sampled lines agree)",
    )
    return replace(
        finding,
        severity=Severity.MEDIUM,
        explanation=None,
        signals=finding.signals + (signal,),
    )
