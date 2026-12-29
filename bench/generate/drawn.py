"""Letters drawn as vector paths: text a person reads that has no text layer.

Some PDFs carry words as shapes rather than as text: outlines from a
design tool's "convert text to outlines", tick labels a plotting library
drew as paths, a pen's strokes saved by a note-taking app. Extraction
finds nothing there, while a person reads it. The human-only corpus
(`bench/generate/human_only.py`) and the tests draw such text with this
small built-in alphabet: polylines in a 0.6 x 1 em design box, stretched to
Helvetica's proportional advance widths, drawn as strokes, as filled
outlines, or as jittered "handwriting".
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence

Stroke = Sequence[tuple[float, float]]

# Each glyph is a list of polylines in a box 0.6 wide and 1 high (baseline 0).
# Round letters have chamfered corners, as a stroke font approximates
# curves; no letter is drawn as a plain rectangle.
_O = [
    (0.15, 0),
    (0.45, 0),
    (0.6, 0.2),
    (0.6, 0.8),
    (0.45, 1),
    (0.15, 1),
    (0, 0.8),
    (0, 0.2),
    (0.15, 0),
]
ALPHABET: dict[str, list[list[tuple[float, float]]]] = {
    "A": [[(0, 0), (0.3, 1), (0.6, 0)], [(0.12, 0.4), (0.48, 0.4)]],
    "B": [
        [(0, 0), (0, 1), (0.45, 1), (0.55, 0.88), (0.55, 0.62), (0.45, 0.5), (0, 0.5)],
        [(0.45, 0.5), (0.6, 0.38), (0.6, 0.12), (0.45, 0), (0, 0)],
    ],
    "C": [
        [(0.6, 0.85), (0.45, 1), (0.15, 1), (0, 0.8), (0, 0.2), (0.15, 0), (0.45, 0), (0.6, 0.15)]
    ],
    "D": [[(0, 0), (0, 1), (0.4, 1), (0.6, 0.7), (0.6, 0.3), (0.4, 0), (0, 0)]],
    "E": [[(0.6, 1), (0, 1), (0, 0), (0.6, 0)], [(0, 0.5), (0.45, 0.5)]],
    "F": [[(0.6, 1), (0, 1), (0, 0)], [(0, 0.5), (0.45, 0.5)]],
    "G": [
        [(0.6, 0.85), (0.45, 1), (0.15, 1), (0, 0.8), (0, 0.2), (0.15, 0), (0.45, 0)]
        + [(0.6, 0.15), (0.6, 0.45), (0.3, 0.45)]
    ],
    "H": [[(0, 0), (0, 1)], [(0.6, 0), (0.6, 1)], [(0, 0.5), (0.6, 0.5)]],
    "I": [[(0.3, 0), (0.3, 1)], [(0.1, 1), (0.5, 1)], [(0.1, 0), (0.5, 0)]],
    "J": [[(0.6, 1), (0.6, 0.15), (0.45, 0), (0.15, 0), (0, 0.15), (0, 0.3)]],
    "K": [[(0, 0), (0, 1)], [(0.6, 1), (0, 0.45), (0.6, 0)]],
    "L": [[(0, 1), (0, 0), (0.6, 0)]],
    "M": [[(0, 0), (0, 1), (0.3, 0.5), (0.6, 1), (0.6, 0)]],
    "N": [[(0, 0), (0, 1), (0.6, 0), (0.6, 1)]],
    "O": [_O],
    "P": [[(0, 0), (0, 1), (0.5, 1), (0.6, 0.9), (0.6, 0.6), (0.5, 0.5), (0, 0.5)]],
    "Q": [_O, [(0.35, 0.25), (0.65, -0.1)]],
    "R": [[(0, 0), (0, 1), (0.5, 1), (0.6, 0.9), (0.6, 0.6), (0.5, 0.5), (0, 0.5), (0.6, 0)]],
    "S": [
        [(0.6, 0.85), (0.45, 1), (0.15, 1), (0, 0.85), (0, 0.65), (0.15, 0.5), (0.45, 0.5)]
        + [(0.6, 0.35), (0.6, 0.15), (0.45, 0), (0.15, 0), (0, 0.15)]
    ],
    "T": [[(0, 1), (0.6, 1)], [(0.3, 1), (0.3, 0)]],
    "U": [[(0, 1), (0, 0.2), (0.15, 0), (0.45, 0), (0.6, 0.2), (0.6, 1)]],
    "V": [[(0, 1), (0.3, 0), (0.6, 1)]],
    "W": [[(0, 1), (0.15, 0), (0.3, 0.6), (0.45, 0), (0.6, 1)]],
    "X": [[(0, 0), (0.6, 1)], [(0, 1), (0.6, 0)]],
    "Y": [[(0, 1), (0.3, 0.5), (0.6, 1)], [(0.3, 0.5), (0.3, 0)]],
    "Z": [[(0, 1), (0.6, 1), (0, 0), (0.6, 0)]],
    "0": [_O, [(0.55, 0.9), (0.05, 0.1)]],
    "1": [[(0.15, 0.8), (0.35, 1), (0.35, 0)], [(0.1, 0), (0.6, 0)]],
    "2": [[(0, 0.85), (0.15, 1), (0.45, 1), (0.6, 0.85), (0.6, 0.6), (0, 0), (0.6, 0)]],
    "3": [
        [(0, 0.85), (0.15, 1), (0.45, 1), (0.6, 0.85), (0.6, 0.65), (0.45, 0.5), (0.2, 0.5)],
        [(0.45, 0.5), (0.6, 0.35), (0.6, 0.15), (0.45, 0), (0.15, 0), (0, 0.15)],
    ],
    "4": [[(0.45, 0), (0.45, 1), (0, 0.35), (0.6, 0.35)]],
    "5": [[(0.6, 1), (0, 1), (0, 0.55), (0.45, 0.55), (0.6, 0.4), (0.6, 0.15), (0.45, 0), (0, 0)]],
    "6": [
        [(0.55, 1), (0.15, 1), (0, 0.8), (0, 0.15), (0.15, 0), (0.45, 0), (0.6, 0.15)]
        + [(0.6, 0.4), (0.45, 0.55), (0, 0.55)]
    ],
    "7": [[(0, 1), (0.6, 1), (0.2, 0)]],
    "8": [
        [(0.15, 0.5), (0, 0.65), (0, 0.85), (0.15, 1), (0.45, 1), (0.6, 0.85), (0.6, 0.65)]
        + [(0.45, 0.5), (0.15, 0.5), (0, 0.35), (0, 0.15), (0.15, 0), (0.45, 0), (0.6, 0.15)]
        + [(0.6, 0.35), (0.45, 0.5)]
    ],
    "9": [
        [(0.6, 0.45), (0.15, 0.45), (0, 0.6), (0, 0.85), (0.15, 1), (0.45, 1), (0.6, 0.85)]
        + [(0.6, 0.15), (0.45, 0), (0.05, 0)]
    ],
    ":": [[(0.3, 0.15), (0.3, 0.25)], [(0.3, 0.6), (0.3, 0.7)]],
    ".": [[(0.3, 0), (0.3, 0.08)]],
    ",": [[(0.32, 0.1), (0.25, -0.15)]],
    "-": [[(0.1, 0.45), (0.5, 0.45)]],
    "!": [[(0.3, 1), (0.3, 0.3)], [(0.3, 0.08), (0.3, 0)]],
    "?": [
        [(0, 0.8), (0.15, 1), (0.45, 1), (0.6, 0.85), (0.6, 0.6), (0.3, 0.4), (0.3, 0.25)],
        [(0.3, 0.08), (0.3, 0)],
    ],
    "/": [[(0, 0), (0.6, 1)]],
    "%": [
        [(0, 0), (0.6, 1)],
        [
            (0.05, 0.75),
            (0.1, 0.95),
            (0.2, 0.95),
            (0.25, 0.75),
            (0.2, 0.6),
            (0.1, 0.6),
            (0.05, 0.75),
        ],
        [
            (0.35, 0.25),
            (0.4, 0.4),
            (0.5, 0.4),
            (0.55, 0.25),
            (0.5, 0.05),
            (0.4, 0.05),
            (0.35, 0.25),
        ],
    ],
}
# Advance widths in thousandths of an em, from Helvetica's capitals and
# figures, so drawn words are proportional like real outlined text.
_ADVANCES = dict(
    zip(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:.,-!?/% ",
        [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833]
        + [722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]
        + [556] * 10
        + [278, 278, 278, 333, 278, 556, 278, 889, 278],
        strict=True,
    )
)
SIDE_BEARING = 0.12
"""Ems of space a glyph leaves on each side within its advance."""


def advance(char: str) -> float:
    """The advance of `char` (upper-cased), in ems."""
    return _ADVANCES.get(char.upper(), 600) / 1000


def width(text: str, size: float) -> float:
    """How wide `text` is when drawn at `size`."""
    return sum(advance(char) for char in text) * size


def _glyph(char: str, left: float, y: float, size: float) -> list[list[tuple[float, float]]]:
    """`char`'s polylines, its 0.6 em design box stretched to its advance."""
    stretch = max(advance(char) - 2 * SIDE_BEARING, 0.05) / 0.6
    return [
        [(left + (SIDE_BEARING + a * stretch) * size, y + b * size) for a, b in line]
        for line in ALPHABET.get(char.upper(), [])
    ]


def strokes(text: str, x: float, y: float, size: float) -> list[list[tuple[float, float]]]:
    """The polylines that draw `text` (upper-cased) with its baseline at `y`."""
    lines: list[list[tuple[float, float]]] = []
    left = x
    for char in text:
        lines += _glyph(char, left, y, size)
        left += advance(char) * size
    return lines


def _rgb(color: tuple[float, float, float]) -> str:
    return " ".join(f"{c:g}" for c in color)


def stroked(
    text: str,
    x: float,
    y: float,
    size: float,
    *,
    color: tuple[float, float, float] = (0, 0, 0),
    line_width: float | None = None,
) -> str:
    """Operators that draw `text` as stroked lines: one path per stroke."""
    ops = [f"q {_rgb(color)} RG {line_width or size * 0.08:.2f} w 1 J 1 j"]
    for line in strokes(text, x, y, size):
        (x0, y0), *rest = line
        ops.append(f"{x0:.2f} {y0:.2f} m " + " ".join(f"{a:.2f} {b:.2f} l" for a, b in rest) + " S")
    ops.append("Q")
    return "\n".join(ops)


def outlined(
    text: str,
    x: float,
    y: float,
    size: float,
    *,
    color: tuple[float, float, float] = (0, 0, 0),
    weight: float = 0.09,
) -> str:
    """Operators that draw `text` as filled outlines, one filled path per
    letter, as "convert text to outlines" does."""
    half = size * weight / 2
    ops = [f"q {_rgb(color)} rg"]
    left = x
    for char in text:
        parts = []
        for points in _glyph(char, left, y, size):
            for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
                length = math.hypot(x1 - x0, y1 - y0) or 1.0
                nx, ny = -(y1 - y0) / length * half, (x1 - x0) / length * half
                corners = [
                    (x0 + nx, y0 + ny),
                    (x1 + nx, y1 + ny),
                    (x1 - nx, y1 - ny),
                    (x0 - nx, y0 - ny),
                ]
                parts.append(
                    f"{corners[0][0]:.2f} {corners[0][1]:.2f} m "
                    + " ".join(f"{a:.2f} {b:.2f} l" for a, b in corners[1:])
                    + " h"
                )
        if parts:
            ops.append(" ".join(parts) + " f")
        left += advance(char) * size
    ops.append("Q")
    return "\n".join(ops)


def handwritten(
    text: str,
    x: float,
    y: float,
    size: float,
    rng: random.Random,
    *,
    color: tuple[float, float, float] = (0.05, 0.15, 0.6),
    line_width: float | None = None,
    slant: float = 0.15,
) -> str:
    """Operators that draw `text` as a pen would: slanted, uneven strokes
    with curved segments, letters and baseline wandering a little."""
    ops = [f"q {_rgb(color)} RG {line_width or size * 0.07:.2f} w 1 J 1 j"]
    drift = 0.0
    cursor = x
    for char in text.upper():
        scale = size * rng.uniform(0.9, 1.1)
        drift += rng.uniform(-0.04, 0.04) * size
        stretch = max(advance(char) - 2 * SIDE_BEARING, 0.05) / 0.6
        for line in ALPHABET.get(char, []):
            points = [
                (
                    cursor
                    + (SIDE_BEARING + a * stretch + b * slant) * scale
                    + rng.uniform(-0.03, 0.03) * size,
                    y + drift + b * scale + rng.uniform(-0.03, 0.03) * size,
                )
                for a, b in line
            ]
            (x0, y0), *rest = points
            path = [f"{x0:.2f} {y0:.2f} m"]
            previous = (x0, y0)
            for px, py in rest:
                bend = rng.uniform(-0.08, 0.08) * size
                c1 = (
                    previous[0] + (px - previous[0]) / 3 + bend,
                    previous[1] + (py - previous[1]) / 3 - bend,
                )
                c2 = (
                    previous[0] + 2 * (px - previous[0]) / 3 - bend,
                    previous[1] + 2 * (py - previous[1]) / 3 + bend,
                )
                path.append(f"{c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} {px:.2f} {py:.2f} c")
                previous = (px, py)
            ops.append(" ".join(path) + " S")
        cursor += size * advance(char) * rng.uniform(0.92, 1.08)
    ops.append("Q")
    return "\n".join(ops)
