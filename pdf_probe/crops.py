"""Page crops for the HTML report: what a finding's part of the page looks like.

Rendering means parsing the PDF, so this runs in the analysing child
process like a scan (`api.page_crops`). Each region is the finding's box
plus a margin, cut from a page rendered by pdfium, with the box outlined
in the brand's finding colour. Hidden text leaves no ink, so the crop of
a hidden-text finding shows what a person sees there: usually nothing.
"""

from __future__ import annotations

import base64
import io
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import ImageDraw

from pdf_probe.extract.spans import open_pdf
from pdf_probe.model import BBox
from pdf_probe.render import _DeviceMapper, renderable

MAX_CROPS = 24
MAX_SIDE = 900
"""Pixels; larger crops are scaled down."""
MARGIN = 24.0
"""Points of page around the finding's box."""
OUTLINE = (245, 158, 11)
"""Signal amber (docs/brand/BRAND.md): pdf-probe's colour for findings."""


@dataclass(frozen=True)
class Region:
    id: str
    page: int
    bbox: BBox


def render_crops(
    path: Path, regions: Sequence[Region], password: str = "", scale: float = 1.5
) -> dict[str, str]:
    """Base64 PNGs by region id; regions off the page get none."""
    pdf = open_pdf(path, password)
    result: dict[str, str] = {}
    try:
        by_page: dict[int, list[Region]] = {}
        for region in regions[:MAX_CROPS]:
            if 1 <= region.page <= len(pdf):
                by_page.setdefault(region.page, []).append(region)
        for number, wanted in sorted(by_page.items()):
            handle = pdf[number - 1]
            try:
                width, height = handle.get_size()
                if not renderable(BBox(0, 0, width, height)):
                    continue  # no crop for an absurdly large page
                bitmap = handle.render(scale=scale, draw_annots=True, may_draw_forms=False)
                image = bitmap.to_pil().convert("RGB")
                bitmap.close()
                mapper = _DeviceMapper(handle, image.size)
                for region in wanted:
                    crop = _crop(image, mapper, region.bbox)
                    if crop is not None:
                        result[region.id] = crop
            finally:
                handle.close()
    finally:
        pdf.close()
    return result


def _crop(image: object, mapper: _DeviceMapper, box: BBox) -> str | None:
    outer = mapper(BBox(box.x0 - MARGIN, box.y0 - MARGIN, box.x1 + MARGIN, box.y1 + MARGIN))
    inner = mapper(box)
    if outer is None:
        return None
    left, top, right, bottom = outer
    if right - left < 2 or bottom - top < 2:
        return None
    piece = image.crop(outer).copy()  # type: ignore[attr-defined]
    if inner is not None:
        draw = ImageDraw.Draw(piece)
        x0, y0, x1, y1 = inner
        draw.rectangle(
            (x0 - left - 2, y0 - top - 2, x1 - left + 2, y1 - top + 2), outline=OUTLINE, width=3
        )
    if max(piece.size) > MAX_SIDE:
        piece.thumbnail((MAX_SIDE, MAX_SIDE))
    buffer = io.BytesIO()
    piece.save(buffer, format="PNG", optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")
