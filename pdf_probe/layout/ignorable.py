"""Unicode's Default_Ignorable_Code_Point property (D-030).

Characters a renderer shows nothing for, unless it supports them
specially: soft hyphens, zero-width characters, joiners, bidi and other
format controls, variation selectors, tag characters, Hangul fillers.
Generated from DerivedCoreProperties.txt of Unicode 16.0.0 (the
version of Python's `unicodedata` when it was generated); Python itself
has no lookup for the property. Regenerate it when the Unicode version
of the newest supported Python changes.
"""

from __future__ import annotations

import bisect
import re

UNICODE_VERSION = "16.0.0"
RANGES: tuple[tuple[int, int], ...] = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)
_STARTS = [start for start, _ in RANGES]
PATTERN = re.compile("[" + "".join(f"\\U{start:08x}-\\U{end:08x}" for start, end in RANGES) + "]")


def is_ignorable(char: str) -> bool:
    code = ord(char)
    index = bisect.bisect_right(_STARTS, code) - 1
    return index >= 0 and RANGES[index][0] <= code <= RANGES[index][1]
