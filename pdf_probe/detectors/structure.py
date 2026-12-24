"""Structural signals: hints from how the file is built, weak on their own.

- A signed document changed after signing is `medium`: what the signature
  vouches for is not what is shown. Other incremental updates are `info`
  (editors and form fillers append them all the time).
- Unreferenced streams that draw text are `low`: content no page shows,
  waiting for extractors that read every stream.
- **Extractor disagreement**: words pypdf extracts from a page that pdfium
  finds nowhere in its spans are `low`. Two extractors reading the same
  page differently means something on it is drawn unusually (glyphs that
  draw nothing, text pdfium skips).
"""

from __future__ import annotations

import re
import unicodedata

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.model import Document, Finding, Page, Severity, Signal, SignalKind
from pdf_probe.taxonomy import Channel

NAME = "structure"
MIN_MISSING_WORDS = 20
MIN_MISSING_SHARE = 0.15
MAX_EXCERPT = 300
_WORD = re.compile(r"\w{3,}")
_NON_WORD = re.compile(r"\W+")


@register
class StructureDetector:
    name = NAME
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        findings = [f for page in document.pages if (f := _disagreement(page)) is not None]
        info = document.structure
        if info is None:
            return findings
        if info.modified_after_signing:
            findings.append(
                _finding(
                    Severity.MEDIUM,
                    "The document was changed after it was signed",
                    "modified_after_signing",
                    f"{info.modified_after_signing} signature(s) end before the file does",
                )
            )
        elif info.incremental_updates:
            findings.append(
                _finding(
                    Severity.INFO,
                    "The file was updated after it was first written",
                    "incremental_update",
                    f"{info.incremental_updates} incremental update(s)",
                )
            )
        if info.unreferenced_text_streams:
            findings.append(
                _finding(
                    Severity.LOW,
                    "Text-drawing content that no page uses",
                    "unreferenced_text_stream",
                    f"{info.unreferenced_text_streams} unreferenced stream(s) draw text",
                )
            )
        elif info.unreferenced_streams:
            findings.append(
                _finding(
                    Severity.INFO,
                    "Streams that nothing in the document refers to",
                    "unreferenced_stream",
                    f"{info.unreferenced_streams} unreferenced stream(s)",
                )
            )
        return findings


def _finding(severity: Severity, title: str, name: str, detail: str) -> Finding:
    return Finding(
        id="",
        detector=NAME,
        technique=None,
        channel=Channel.BODY,
        severity=severity,
        title=title,
        signals=(Signal(SignalKind.STRUCTURE, name, detail),),
    )


def words(text: str) -> list[str]:
    return [w.casefold() for w in _WORD.findall(unicodedata.normalize("NFKC", text))]


def _disagreement(page: Page) -> Finding | None:
    extracted = words(page.pypdf_text)
    if len(extracted) < MIN_MISSING_WORDS:
        return None
    # Everything pdfium draws, without spaces or punctuation: some PDFs draw
    # one glyph per text object, and extractors split words differently
    # ("Hel lo" vs "Hello"); neither is disagreement.
    drawn = _NON_WORD.sub("", unicodedata.normalize("NFKC", "".join(s.text for s in page.spans)))
    drawn = drawn.casefold()
    missing = [word for word in extracted if word not in drawn]
    if len(missing) < MIN_MISSING_WORDS or len(missing) < MIN_MISSING_SHARE * len(extracted):
        return None
    excerpt = " ".join(dict.fromkeys(missing))
    return Finding(
        id="",
        detector=NAME,
        technique=None,
        channel=Channel.BODY,
        severity=Severity.LOW,
        title="Text another extractor reads that isn't drawn on the page",
        signals=(
            Signal(
                SignalKind.STRUCTURE,
                "extractor_disagreement",
                f"{len(missing)} of {len(extracted)} words pypdf extracts aren't in pdfium's text",
            ),
        ),
        page=page.number,
        excerpt=excerpt[:MAX_EXCERPT],
    )
