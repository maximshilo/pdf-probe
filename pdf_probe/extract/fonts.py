"""Fonts whose ToUnicode map contradicts the glyphs they draw.

A simple font's `/Encoding /Differences` names the glyph each code draws
(`/a`, `/period`, `/uni00E9`); its `/ToUnicode` CMap says what text an
extractor should produce for that code. When the two disagree, a person
reads the glyphs and a machine reads something else: the ToUnicode-remap
attack, which no scanner in the P001 baseline caught. Without OCR this
check only works for fonts that name their glyphs (embedded TrueType and
CID fonts usually don't; targeted OCR for those is planned).

For a font that fails the check, the page's content stream is decoded to
recover both readings of the text drawn with it: what is extracted and
what is shown.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from pypdf import PdfReader
from pypdf.generic import ByteStringObject, ContentStream, TextStringObject

from pdf_probe.extract.pdfobjects import (
    LimitReached,
    Walk,
    as_array,
    as_dict,
    as_int,
    as_name,
    bounded_stream_data,
    get,
    identity,
)
from pdf_probe.model import AnalysisGap, FontCheck

MAX_CMAP_BYTES = 256 * 1024
MAX_CONTENT_BYTES = 4 * 1024 * 1024
MIN_MISMATCHES = 5
MIN_MISMATCH_RATIO = 0.2
_SIMPLE_FONTS = {"/Type1", "/TrueType", "/Type3", "/MMType1"}

_HEX = re.compile(rb"<([0-9A-Fa-f]+)>")
_BFCHAR = re.compile(rb"beginbfchar(.*?)endbfchar", re.S)
_BFRANGE = re.compile(rb"beginbfrange(.*?)endbfrange", re.S)
_RANGE_ENTRY = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])")

_PUNCTUATION = {
    "space": " ",
    "exclam": "!",
    "quotedbl": '"',
    "numbersign": "#",
    "dollar": "$",
    "percent": "%",
    "ampersand": "&",
    "quotesingle": "'",
    "quoteright": "’",
    "quoteleft": "‘",
    "parenleft": "(",
    "parenright": ")",
    "asterisk": "*",
    "plus": "+",
    "comma": ",",
    "hyphen": "-",
    "minus": "−",
    "period": ".",
    "slash": "/",
    "colon": ":",
    "semicolon": ";",
    "less": "<",
    "equal": "=",
    "greater": ">",
    "question": "?",
    "at": "@",
    "bracketleft": "[",
    "backslash": "\\",
    "bracketright": "]",
    "underscore": "_",
    "braceleft": "{",
    "bar": "|",
    "braceright": "}",
    "endash": "–",
    "emdash": "—",
    "quotedblleft": "“",
    "quotedblright": "”",
    "bullet": "•",
}
_DIGITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_LIGATURES = {"fi": "fi", "fl": "fl", "ff": "ff", "ffi": "ffi", "ffl": "ffl"}


@dataclass(frozen=True)
class _Font:
    names: dict[int, str]
    """Code -> glyph name, from `/Differences`."""
    to_unicode: dict[int, str]


def check_fonts(reader: PdfReader) -> tuple[list[FontCheck], list[AnalysisGap]]:
    """Every remapped simple font, per page that uses it."""
    checks: list[FontCheck] = []
    gaps: list[AnalysisGap] = []
    cache: dict[int, tuple[int, int, tuple[tuple[str, str], ...]] | None] = {}
    walk = Walk(50_000)
    try:
        for number, page in enumerate(reader.pages, start=1):
            for resource, font_ref in _page_fonts(page, walk):
                key = identity(font_ref)
                if key not in cache:
                    try:
                        cache[key] = _compare(font_ref)
                    except Exception as exc:
                        message = " ".join(str(exc).split())
                        gaps.append(
                            AnalysisGap(f"fonts.page{number}", f"{type(exc).__name__}: {message}")
                        )
                        cache[key] = None
                result = cache[key]
                if result is None:
                    continue
                checked, mismatches, examples = result
                if mismatches < MIN_MISMATCHES or mismatches < MIN_MISMATCH_RATIO * checked:
                    continue
                try:
                    extracted, shown = _drawn_text(page, resource, font_ref)
                except Exception as exc:
                    message = " ".join(str(exc).split())
                    gaps.append(
                        AnalysisGap(f"fonts.page{number}", f"{type(exc).__name__}: {message}")
                    )
                    continue
                checks.append(
                    FontCheck(
                        page=number,
                        font=_base_font(font_ref),
                        codes_checked=checked,
                        mismatches=mismatches,
                        examples=examples,
                        extracted=extracted,
                        shown=shown,
                    )
                )
    except LimitReached as exc:
        gaps.append(AnalysisGap("fonts", f"stopped after {exc}"))
    except Exception as exc:
        # pypdf couldn't read the page tree (a loop, a missing root...).
        message = " ".join(str(exc).split())
        gaps.append(AnalysisGap("fonts", f"{type(exc).__name__}: {message}"))
    return checks, gaps


def _page_fonts(page: Any, walk: Walk) -> Iterator[tuple[str, Any]]:
    """(resource name, font) for the page's fonts; fonts in form XObjects aren't
    attributed to a content stream, so only the page's own are decoded."""
    fonts = as_dict(get(page.get("/Resources"), "/Font"))
    if fonts is None:
        return
    for name in sorted(fonts.keys()):
        reference = fonts.raw_get(name)
        if walk.visit(reference):
            yield name, reference


def _base_font(font: Any) -> str:
    return (as_name(get(font, "/BaseFont")) or "/(unnamed)")[1:]


def _compare(font: Any) -> tuple[int, int, tuple[tuple[str, str], ...]] | None:
    """(codes checked, mismatches, up to 5 (glyph, extracted) examples), or None."""
    parsed = _parse(font)
    if parsed is None:
        return None
    checked = mismatches = 0
    examples: list[tuple[str, str]] = []
    for code, name in parsed.names.items():
        shown = glyph_text(name)
        extracted = parsed.to_unicode.get(code)
        if shown is None or extracted is None or not shown.isalnum():
            continue
        checked += 1
        if shown in _LIGATURES.values() or len(extracted) != 1:
            continue
        if extracted.isalnum() and extracted.casefold() != shown.casefold():
            mismatches += 1
            if len(examples) < 5:
                examples.append((shown, extracted))
    return checked, mismatches, tuple(examples)


def _parse(font: Any) -> _Font | None:
    font_dict = as_dict(font)
    if font_dict is None or as_name(font_dict.get("/Subtype")) not in _SIMPLE_FONTS:
        return None
    differences = as_array(get(font_dict.get("/Encoding"), "/Differences"))
    to_unicode = font_dict.get("/ToUnicode")
    if differences is None or to_unicode is None:
        return None
    names: dict[int, str] = {}
    code = 0
    for item in differences:
        number = as_int(item)
        if number is not None:
            code = number
            continue
        name = as_name(item)
        if name is not None:
            names[code] = name[1:]
            code += 1
    data = bounded_stream_data(to_unicode, MAX_CMAP_BYTES)
    if data is None:
        return None
    return _Font(names, parse_cmap(data))


def parse_cmap(data: bytes) -> dict[int, str]:
    """Single-byte mappings from a ToUnicode CMap's bfchar and bfrange sections."""
    mapping: dict[int, str] = {}
    for section in _BFCHAR.findall(data):
        values = _HEX.findall(section)
        for source, target in zip(values[::2], values[1::2], strict=False):
            if len(source) <= 2:
                mapping[int(source, 16)] = _utf16(target)
    for section in _BFRANGE.findall(data):
        for low, high, target in _RANGE_ENTRY.findall(section):
            if len(low) > 2:
                continue
            start, end = int(low, 16), min(int(high, 16), 255)
            if target.startswith(b"["):
                for offset, value in enumerate(_HEX.findall(target)):
                    mapping[start + offset] = _utf16(value)
            else:
                base = int(target[1:-1] or b"0", 16)
                for offset in range(end - start + 1):
                    mapping[start + offset] = chr(min(base + offset, 0x10FFFF))
    return mapping


def _utf16(value: bytes) -> str:
    if len(value) % 4:
        value = value.rjust(len(value) + 4 - len(value) % 4, b"0")
    return bytes.fromhex(value.decode("ascii")).decode("utf-16-be", errors="replace")


def glyph_text(name: str) -> str | None:
    """The text a glyph name stands for (a subset of the Adobe Glyph List)."""
    base = name.split(".", 1)[0].split("_", 1)[0]
    if len(base) == 1 and base.isascii() and base.isalpha():
        return base
    if base in _DIGITS:
        return str(_DIGITS.index(base))
    if base in _PUNCTUATION:
        return _PUNCTUATION[base]
    if base in _LIGATURES:
        return _LIGATURES[base]
    match = re.fullmatch(r"uni([0-9A-Fa-f]{4})", base) or re.fullmatch(r"u([0-9A-Fa-f]{4,6})", base)
    if match:
        codepoint = int(match.group(1), 16)
        return chr(codepoint) if codepoint <= 0x10FFFF else None
    return None


def _drawn_text(page: Any, resource: str, font: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Text shown with font `resource` in the page's content: (as extracted, as drawn)."""
    parsed = _parse(font)
    contents = page.get_contents()
    if parsed is None or contents is None:
        return (), ()
    data = contents.get_data()
    if len(data) > MAX_CONTENT_BYTES:
        return (), ()
    extracted: list[str] = []
    shown: list[str] = []
    current = None
    for operands, operator in ContentStream(contents, page.pdf).operations:
        if operator == b"Tf" and operands:
            current = str(operands[0])
        elif current == resource and operator in (b"Tj", b"'", b'"', b"TJ"):
            items = operands[-1] if operator == b"TJ" else operands[-1:]
            codes = b"".join(
                _raw_bytes(item) for item in (items if isinstance(items, list) else [])
            )
            extracted.append("".join(parsed.to_unicode.get(c, "") for c in codes))
            shown.append("".join(glyph_text(parsed.names.get(c, "")) or "" for c in codes))
    return tuple(extracted), tuple(shown)


def _raw_bytes(item: Any) -> bytes:
    """A string operand's codes as written in the content stream."""
    if isinstance(item, ByteStringObject):
        return bytes(item)
    if isinstance(item, TextStringObject):
        return item.get_original_bytes()
    return b""
