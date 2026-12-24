"""Building fixture PDFs from raw content-stream operators.

A thin layer over the benchmark generator's `PdfBuilder`, which gives exact
control over the constructs detection must handle (colour, render mode,
clipping, layers, opacity). Tests draw a page with operators and get a
file; nothing binary is committed.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, IndirectObject, NameObject

from bench.generate.pdf import Page, PdfBuilder

Draw = Callable[[PdfBuilder, Page], None]


def write_pdf(path: Path, *draws: Draw) -> Path:
    """Write a PDF with one page per `draw` callback."""
    builder = PdfBuilder(path.stem)
    for draw in draws:
        draw(builder, builder.page())
    path.write_bytes(builder.to_bytes())
    return path


def text(content: str, *, x: float = 72, y: float = 700, size: float = 11, state: str = "") -> str:
    """Operators drawing `content` (ASCII) in Helvetica at (`x`, `y`)."""
    escaped = content.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 {size} Tf {state} {x} {y} Td ({escaped}) Tj ET"


def form_xobject(
    builder: PdfBuilder,
    content: str,
    *,
    bbox: tuple[float, float, float, float] = (0, 0, 612, 792),
    matrix: tuple[float, ...] = (1, 0, 0, 1, 0, 0),
) -> IndirectObject:
    """A form XObject drawing `content` with the builder's Helvetica as /F1."""
    return builder._stream(
        content.encode("latin-1"),
        {
            "/Type": NameObject("/XObject"),
            "/Subtype": NameObject("/Form"),
            "/BBox": ArrayObject([FloatObject(v) for v in bbox]),
            "/Matrix": ArrayObject([FloatObject(v) for v in matrix]),
            "/Resources": DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): builder._helvetica})}
            ),
        },
    )


def gray_square(builder: PdfBuilder, shade: int = 128, size: int = 8) -> IndirectObject:
    """A small opaque DeviceGray image XObject."""
    return builder.gray_image(size, size, bytes([shade]) * size * size)
