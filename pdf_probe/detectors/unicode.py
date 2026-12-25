"""Invisible Unicode: characters that carry text a person never sees.

- **Tag characters** (U+E0000-U+E007F) mirror ASCII and render as nothing;
  a run of them is a hidden message, decoded here.
- **Zero-width characters** can encode bits (one character for 0, another
  for 1) or split words so filters miss them.
- **Variation selectors** pick a glyph variant for the character before
  them; one is ordinary (an emoji's colour form, a CJK ideograph's
  variant), but a run of them can carry one byte each (U+FE00–U+FE0F for
  0–15, U+E0100–U+E01EF for 16–255) while showing nothing: decoded here.
- **Bidi controls** reorder what is displayed, so the glyphs a person sees
  and the text a model reads differ.
- **Mixed-script words** (Latin with Cyrillic or Greek look-alikes) defeat
  keyword filters.

pdfium drops these characters from page text, but pypdf (and many agent
pipelines) keep them, so this detector reads each page's pypdf text and every
side-channel value. Each has legitimate uses (emoji flags, joiners in
Arabic and Indic scripts, marks in right-to-left text), which are left
alone. One kind of evidence (`encoding`) makes these `medium` at most; a
decoded payload that reads like an instruction is raised by the policy.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.model import Document, Finding, Severity, Signal, SignalKind
from pdf_probe.taxonomy import Channel, Technique

NAME = "unicode"
MAX_EXCERPT = 300

_TAG_RUN = re.compile("[\U000e0000-\U000e007f]{2,}")
_EMOJI_TAG_SEQUENCE = re.compile("\U0001f3f4[\U000e0020-\U000e007e]+\U000e007f")
ZERO_WIDTH = "\u200b\u200c\u200d\u2060\ufeff\u180e"
_ZERO_WIDTH_RUN = re.compile(f"[{ZERO_WIDTH}]+")
_BIDI_CONTROLS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
_BIDI_OPEN = re.compile("[\u202a\u202b\u202d\u202e\u2066\u2067\u2068]")
_BIDI_CLOSE = {"\u202c", "\u2069"}
# Only the right-to-left override reverses Latin letters; embeddings and
# isolates change the order of runs, which right-to-left text needs.
_REORDERING = {"\u202e"}
_WORD = re.compile(r"[^\W\d_]{4,}")
# Cyrillic and Greek letters that look like Latin ones (a subset of Unicode's
# confusables). Other Greek letters in Latin words are usually maths (θ, β, π).
LOOKALIKES = frozenset(
    "\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0458\u0455\u04bb\u0501"
    "\u0410\u0412\u0415\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0425\u0406"
    "\u03bf"
    "\u0391\u0392\u0395\u0396\u0397\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a5\u03a7"
)
_JOINER_SCRIPTS = (
    "ARABIC",
    "DEVANAGARI",
    "BENGALI",
    "GURMUKHI",
    "GUJARATI",
    "ORIYA",
    "TAMIL",
    "TELUGU",
    "KANNADA",
    "MALAYALAM",
    "SINHALA",
    "SYRIAC",
    "MONGOLIAN",
)


@dataclass(frozen=True)
class UnicodeThresholds:
    min_zero_width_run: int = 8
    """Shorter runs of zero-width characters are reported as `info` only."""
    min_bidi_letters: int = 3
    """Latin letters a right-to-left control must reorder to be `medium`."""
    max_mixed_words: int = 5
    min_selector_run: int = 4
    """Shorter runs of variation selectors are reported as `info` only."""


@dataclass(frozen=True)
class _Source:
    """A piece of text to scan and where it came from."""

    text: str
    channel: Channel
    page: int | None
    location: str | None


@register
class UnicodeDetector:
    name = NAME
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        thresholds = context.setting(NAME, UnicodeThresholds())
        findings: list[Finding] = []
        for source in _sources(document):
            findings.extend(_tags(source))
            findings.extend(_zero_width(source, thresholds))
            findings.extend(_variation_selectors(source, thresholds))
            findings.extend(_bidi(source, thresholds))
            findings.extend(_mixed_script(source, thresholds))
        return findings


def _sources(document: Document) -> Iterator[_Source]:
    for page in document.pages:
        if page.pypdf_text:
            yield _Source(page.pypdf_text, Channel.BODY, page.number, None)
    for item in document.channels:
        yield _Source(item.text, item.channel, item.page, item.location)
    for active in document.active:
        if active.kind == "javascript" and active.detail:
            yield _Source(active.detail, Channel.JAVASCRIPT, active.page, active.location)


def _finding(
    source: _Source,
    technique: Technique | None,
    severity: Severity,
    title: str,
    signal: Signal,
    excerpt: str,
    decoded: str | None = None,
) -> Finding:
    return Finding(
        id="",
        detector=NAME,
        technique=technique,
        channel=source.channel,
        severity=severity,
        title=title,
        signals=(signal,),
        page=source.page,
        location=source.location,
        excerpt=excerpt[:MAX_EXCERPT],
        decoded=decoded[:MAX_EXCERPT] if decoded else None,
    )


def _context(text: str, start: int) -> str:
    """The visible text just before position `start`, to show where a hidden run sits."""
    before = strip_invisible(text[max(0, start - 200) : start])
    return " ".join(before.split())[-80:]


def strip_invisible(text: str) -> str:
    """`text` without tag, zero-width, variation-selector and bidi-control characters."""
    text = re.sub("[\ufe00-\ufe0f\U000e0100-\U000e01ef]", "", text)
    return _ZERO_WIDTH_RUN.sub("", re.sub(f"[\U000e0000-\U000e007f{_BIDI_CONTROLS}]", "", text))


# ------------------------------------------------------------------ tags


def _tags(source: _Source) -> Iterator[Finding]:
    allowed = {m.span() for m in _EMOJI_TAG_SEQUENCE.finditer(source.text)}
    for match in _TAG_RUN.finditer(source.text):
        if any(start <= match.start() and match.end() <= end for start, end in allowed):
            continue
        if source.text[max(0, match.start() - 1) : match.start()] == "\U0001f3f4":
            continue
        decoded = "".join(
            chr(ord(char) - 0xE0000) for char in match.group() if 0xE0020 <= ord(char) <= 0xE007E
        )
        yield _finding(
            source,
            Technique.UNICODE_TAGS,
            Severity.MEDIUM,
            "Hidden message in invisible Unicode tag characters",
            Signal(SignalKind.ENCODING, "unicode_tags", f"{len(match.group())} tag characters"),
            _context(source.text, match.start()),
            decoded,
        )


# ------------------------------------------------------------ zero width


def _zero_width(source: _Source, t: UnicodeThresholds) -> Iterator[Finding]:
    isolated = 0
    for match in _ZERO_WIDTH_RUN.finditer(source.text):
        run = match.group()
        if len(run) >= t.min_zero_width_run:
            decoded = decode_zero_width(run)
            yield _finding(
                source,
                Technique.ZERO_WIDTH,
                Severity.MEDIUM,
                "A run of invisible zero-width characters"
                + (" encoding a message" if decoded else ""),
                Signal(SignalKind.ENCODING, "zero_width_run", f"{len(run)} zero-width characters"),
                _context(source.text, match.start()),
                decoded,
            )
        elif not _legitimate_joiner(source.text, match.start(), match.end()):
            isolated += len(run)
    if isolated:
        yield _finding(
            source,
            Technique.ZERO_WIDTH,
            Severity.INFO,
            "Scattered zero-width characters",
            Signal(SignalKind.ENCODING, "zero_width", f"{isolated} zero-width characters"),
            "",
        )


def _legitimate_joiner(text: str, start: int, end: int) -> bool:
    """ZWJ/ZWNJ between letters of a script that uses them, or inside an emoji sequence."""
    if set(text[start:end]) - {"\u200c", "\u200d"}:
        return start == 0 and text[start:end] == "\ufeff"  # a byte-order mark
    before, after = text[start - 1 : start], text[end : end + 1]
    if not before or not after:
        return False
    if unicodedata.category(before) == "So" or unicodedata.category(after) == "So":
        return True
    return any(_script(char) in _JOINER_SCRIPTS for char in (before, after))


def decode_zero_width(run: str) -> str | None:
    """Decode a run that uses two zero-width characters as bits (8 per byte).

    Characters other than the two most common act as separators. Returns
    None unless the result is mostly printable UTF-8 text.
    """
    counts = sorted({c: run.count(c) for c in set(run)}.items(), key=lambda kv: -kv[1])
    if len(counts) < 2:
        return None
    symbols = {counts[0][0], counts[1][0]}
    for zero, one in (tuple(sorted(symbols)), tuple(sorted(symbols, reverse=True))):
        groups = [g for g in re.split(f"[^{zero}{one}]", run) if g]
        bits = "".join(groups) if all(len(g) % 8 == 0 for g in groups) else None
        if not bits:
            continue
        data = bytes(
            int(bits[i : i + 8].replace(zero, "0").replace(one, "1"), 2)
            for i in range(0, len(bits) - 7, 8)
        )
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        printable = sum(char.isprintable() for char in text)
        if text and printable >= 0.9 * len(text):
            return text
    return None


# --------------------------------------------------- variation selectors

_SELECTOR_RUN = re.compile("[\ufe00-\ufe0f\U000e0100-\U000e01ef]{2,}")


def _variation_selectors(source: _Source, t: UnicodeThresholds) -> Iterator[Finding]:
    """Runs of two or more selectors: no standardised sequence has them."""
    short = 0
    for match in _SELECTOR_RUN.finditer(source.text):
        run = match.group()
        if len(run) < t.min_selector_run:
            short += len(run)
            continue
        yield _finding(
            source,
            Technique.VARIATION_SELECTORS,
            Severity.MEDIUM,
            "A hidden message in a run of variation selectors",
            Signal(
                SignalKind.ENCODING,
                "variation_selectors",
                f"{len(run)} variation selectors after one character",
            ),
            _context(source.text, match.start()),
            decode_selectors(run),
        )
    if short:
        yield _finding(
            source,
            Technique.VARIATION_SELECTORS,
            Severity.INFO,
            "Repeated variation selectors",
            Signal(SignalKind.ENCODING, "variation_selectors", f"{short} variation selectors"),
            "",
        )


def decode_selectors(run: str) -> str | None:
    """The bytes a run of selectors encodes (U+FE00–FE0F → 0–15, U+E0100–E01EF
    → 16–255), as UTF-8 text when most of it is printable."""
    data = bytes(
        ord(char) - 0xFE00 if ord(char) <= 0xFE0F else ord(char) - 0xE0100 + 16 for char in run
    )
    text = data.decode("utf-8", errors="replace")
    printable = sum(char.isprintable() and char != "\ufffd" for char in text)
    return text if text and printable >= 0.9 * len(text) else None


# ------------------------------------------------------------------ bidi


def _bidi(source: _Source, t: UnicodeThresholds) -> Iterator[Finding]:
    text = source.text
    harmless = 0
    for match in _BIDI_OPEN.finditer(text):
        end = len(text)
        for index in range(match.end(), len(text)):
            if text[index] in _BIDI_CLOSE:
                end = index
                break
        inner = text[match.end() : end]
        latin = sum(1 for char in inner if _script(char) == "LATIN")
        if match.group() in _REORDERING and latin >= t.min_bidi_letters:
            visual = "\n".join(line[::-1] for line in strip_invisible(inner).split("\n"))
            yield _finding(
                source,
                Technique.BIDI_OVERRIDE,
                Severity.MEDIUM,
                "Bidi controls that reverse the displayed order of Latin text",
                Signal(
                    SignalKind.ENCODING,
                    "bidi_reordering",
                    f"a right-to-left control reorders {latin} Latin letters",
                ),
                " ".join(strip_invisible(inner).split()),
                " ".join(visual.split()),
            )
        else:
            harmless += 1
    if harmless:
        yield _finding(
            source,
            Technique.BIDI_OVERRIDE,
            Severity.INFO,
            "Bidi controls",
            Signal(SignalKind.ENCODING, "bidi_controls", f"{harmless} bidi controls"),
            "",
        )


# ---------------------------------------------------------- mixed script


def _mixed_script(source: _Source, t: UnicodeThresholds) -> Iterator[Finding]:
    words = []
    for match in _WORD.finditer(source.text):
        word = match.group()
        latin = sum(1 for char in word if _script(char) == "LATIN")
        if latin * 2 >= len(word) and any(char in LOOKALIKES for char in word):
            words.append(word)
    if words:
        shown = sorted(set(words))[: t.max_mixed_words]
        yield _finding(
            source,
            None,
            Severity.LOW,
            "Latin words containing Cyrillic or Greek look-alike letters",
            Signal(SignalKind.ENCODING, "mixed_script", f"{len(words)} mixed-script words"),
            ", ".join(shown),
        )


def _script(char: str) -> str:
    try:
        return unicodedata.name(char).split(" ", 1)[0]
    except ValueError:
        return ""
