"""The render diff: how much ink each span actually puts on the page.

Every hiding trick (white or faint text, invisible render mode, zero
opacity, clipping, occlusion, hidden layers, tiny or squeezed glyphs)
comes down to the same fact: the text is extracted, but it changes few or
no pixels. So each page is rendered twice by pdfium, once as it is and once
with every text object switched to invisible render mode, and the
difference inside a span's bounds is that span's ink. Attributes explain
*why* text is hidden; this measures *whether* it is, which is why a span's
attributes alone never make a finding `high` (two kinds of evidence).

Rendering uses the CropBox (what a viewer shows), grayscale, and leaves out
annotations and form widgets, which are not page content. What annotations
themselves draw is measured apart, the page rendered with and without them
(the unread detector, D-048). A page budget
in seconds bounds the cost on long documents; pages past it are recorded
as an analysis gap, never silently skipped.
"""

from __future__ import annotations

import ctypes
import time
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import accumulate
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageChops, ImageDraw

from pdf_probe.extract.spans import APPEARANCE_Z, MAX_FORM_DEPTH, open_pdf
from pdf_probe.model import AnalysisGap, Annotation, BBox, Page, Span
from pdf_probe.text import exception_reason

# A pixel counts as changed when its gray value moves by more than this
# (out of 255): enough to ignore anti-aliasing noise from re-rendering.
CHANGE_THRESHOLD = 8
# A span is `inconclusive` when other spans' bounds cover more of it than this.
MAX_SHARED_FRACTION = 0.7
_GRID = 64.0

_INVISIBLE_MODES = (3, 7)

# PDF limits a page to 14,400 units a side (ISO 32000); larger pages come
# from damaged or hostile files and would render as absurd bitmaps.
MAX_PAGE_SIDE = 14_400.0

RENDERED = "rendered"
OUTSIDE = "outside"
INCONCLUSIVE = "inconclusive"


@dataclass(frozen=True, slots=True)
class RenderOptions:
    scale: float = 1.5
    """Pixels per point."""
    budget: float | None = 20.0
    """Seconds of rendering per document; None renders every page."""
    max_pixels: int = 40_000_000
    """Larger pages (posters, maps) are rendered at a lower scale."""


@dataclass(frozen=True, slots=True)
class SpanInk:
    """What the render diff measured for one span."""

    span_id: str
    status: str
    """`rendered`, `outside` (no part of it is in the CropBox), or
    `inconclusive` (overlapping spans make its pixels unattributable)."""
    changed_px: int = 0
    area_px: int = 0
    max_delta: int = 0
    """The largest gray-level change (0-255) the span causes."""
    ink_per_char: float = 0.0
    """Changed pixels per non-space character, normalised to 72 dpi."""
    background: float = 1.0
    """Median luminance (0-1) under the span on the text-free render."""


@dataclass(frozen=True)
class RenderEvidence:
    inks: Mapping[str, SpanInk] = field(default_factory=dict)
    rendered_pages: tuple[int, ...] = ()
    gaps: tuple[AnalysisGap, ...] = ()
    annotation_inks: Mapping[tuple[int, int], int] = field(default_factory=dict)
    """(page, annotation index) -> pixels its appearance changes (annotations
    that could draw something; widgets need a form environment, never run)."""

    def ink(self, span_id: str) -> SpanInk | None:
        return self.inks.get(span_id)

    def rendered(self, page: int) -> bool:
        return page in self.rendered_pages


def renderable(box: BBox) -> bool:
    """Whether a page of this size can be rendered sensibly."""
    return 0 < box.width <= MAX_PAGE_SIDE and 0 < box.height <= MAX_PAGE_SIDE


def render_evidence(
    source: Path | bytes,
    pages: Sequence[Page],
    options: RenderOptions = RenderOptions(),
    *,
    password: str = "",
    clock: Callable[[], float] = time.perf_counter,
) -> RenderEvidence:
    """Measure every span's ink on every page, within `options.budget`."""
    inks: dict[str, SpanInk] = {}
    rendered: list[int] = []
    gaps: list[AnalysisGap] = []
    annotation_inks: dict[tuple[int, int], int] = {}
    pdf = open_pdf(source, password)
    copy: pdfium.PdfDocument | None = None
    start = clock()
    try:
        for page in pages:
            if (
                page.spans
                and all(span.render_mode in _INVISIBLE_MODES for span in page.spans)
                and not drawable(page)
            ):
                # Only invisible-mode text (an OCR layer): it can't change a
                # pixel, so rendering would add nothing the attributes don't say.
                continue
            if options.budget is not None and clock() - start >= options.budget:
                gaps.append(
                    AnalysisGap(
                        "render",
                        f"render budget of {options.budget:g} s used up after page "
                        f"{page.number - 1} of {len(pages)}; later pages were checked "
                        "without rendering",
                    )
                )
                break
            if not renderable(page.crop_box):
                gaps.append(
                    AnalysisGap(
                        f"render.page{page.number}",
                        f"page {page.number} is {page.crop_box.width:g} x "
                        f"{page.crop_box.height:g} pt, larger than a PDF page can be; it was "
                        "checked without rendering",
                    )
                )
                continue
            try:
                own = [s for s in page.spans if s.z < APPEARANCE_Z and not s.generated]
                inks.update(_page_inks(pdf, replace(page, spans=tuple(own)), options))
                annotation_inks.update(_annotation_inks(pdf, page, options))
                drawn = [s for s in page.spans if s.z >= APPEARANCE_Z and not s.generated]
                if drawn:
                    if copy is None:
                        copy = open_pdf(source, password)
                    inks.update(_appearance_inks(copy, replace(page, spans=tuple(drawn)), options))
            except Exception as exc:
                gaps.append(AnalysisGap(f"render.page{page.number}", exception_reason(exc)))
                continue
            rendered.append(page.number)
    finally:
        pdf.close()
        if copy is not None:
            copy.close()
    return RenderEvidence(inks, tuple(rendered), tuple(gaps), annotation_inks)


def _appearance_inks(
    copy: pdfium.PdfDocument, page: Page, options: RenderOptions
) -> dict[str, SpanInk]:
    """The ink of text annotations draw, measured on `copy`'s page with its
    annotations flattened into it (as `extract.spans.with_appearances` read
    them), so white or tiny text inside an appearance is caught like any."""
    handle = copy[page.number - 1]
    try:
        pdfium_c.FPDFPage_Flatten(handle.raw, pdfium_c.FLAT_NORMALDISPLAY)
    finally:
        handle.close()
    return _page_inks(copy, page, options)


def drawable(page: Page) -> list[Annotation]:
    """The page's annotations that could draw something a person sees:
    visible, with an appearance, and not a popup or a form widget (pdfium
    draws widgets only in a form environment, which pdf-probe never starts)."""
    return [
        a
        for a in page.annotations
        if not a.hidden and a.appearance and a.subtype not in ("popup", "widget", "xfawidget")
    ]


def _annotation_inks(
    pdf: pdfium.PdfDocument, page: Page, options: RenderOptions
) -> dict[tuple[int, int], int]:
    """Pixels each drawable annotation changes: the page rendered with and
    without annotations, the difference inside each one's rect."""
    annotations = drawable(page)
    if not annotations:
        return {}
    handle = pdf[page.number - 1]
    try:
        crop = page.crop_box
        scale = options.scale
        if crop.area * scale * scale > options.max_pixels:
            scale = (options.max_pixels / crop.area) ** 0.5
        bare = _render(handle, scale)
        drawn = _render(handle, scale, annotations=True)
        to_device = _DeviceMapper(handle, bare.size)
    finally:
        handle.close()
    diff = ImageChops.difference(drawn, bare)
    inks: dict[tuple[int, int], int] = {}
    for annotation in annotations:
        box = to_device(annotation.bbox)
        changed = 0
        if box is not None:
            changed = sum(diff.crop(box).histogram()[CHANGE_THRESHOLD + 1 :])
        inks[(page.number, annotation.index)] = changed
    return inks


def _page_inks(pdf: pdfium.PdfDocument, page: Page, options: RenderOptions) -> dict[str, SpanInk]:
    if not page.spans:
        return {}
    handle = pdf[page.number - 1]
    try:
        crop = page.crop_box
        scale = options.scale
        if crop.area * scale * scale > options.max_pixels:
            scale = (options.max_pixels / crop.area) ** 0.5
        with_text = _render(handle, scale)
        _hide_text(handle)
        without_text = _render(handle, scale)
        to_device = _DeviceMapper(handle, with_text.size)
    finally:
        handle.close()
    diff = ImageChops.difference(with_text, without_text)
    boxes = {span.id: to_device(span.bbox) for span in page.spans}
    neighbours = _overlapping(page.spans, boxes)
    return {
        span.id: _measure(span, boxes, neighbours[span.id], diff, without_text, scale)
        for span in page.spans
    }


def _hide_text(handle: pdfium.PdfPage) -> None:
    """Switch every text object on the page to invisible render mode."""
    for obj in handle.get_objects(max_depth=MAX_FORM_DEPTH):
        if obj.type == pdfium_c.FPDF_PAGEOBJ_TEXT:
            pdfium_c.FPDFTextObj_SetTextRenderMode(obj.raw, pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE)


def _render(handle: pdfium.PdfPage, scale: float, *, annotations: bool = False) -> Image.Image:
    bitmap = handle.render(
        scale=scale, grayscale=True, draw_annots=annotations, may_draw_forms=False
    )
    image = bitmap.to_pil().convert("L").copy()
    bitmap.close()
    return image


class _DeviceMapper:
    """Page space to bitmap pixels, with pdfium's own mapping (CropBox, /Rotate)."""

    def __init__(self, handle: pdfium.PdfPage, size: tuple[int, int]) -> None:
        self._page = handle.raw
        self._width, self._height = size
        # FPDF_PageToDevice needs the page alive; map eagerly via a matrix instead.
        origin = self._point(0.0, 0.0)
        x_axis = self._point(1000.0, 0.0)
        y_axis = self._point(0.0, 1000.0)
        self._matrix = (
            (x_axis[0] - origin[0]) / 1000.0,
            (x_axis[1] - origin[1]) / 1000.0,
            (y_axis[0] - origin[0]) / 1000.0,
            (y_axis[1] - origin[1]) / 1000.0,
            origin[0],
            origin[1],
        )

    def _point(self, x: float, y: float) -> tuple[float, float]:
        device_x, device_y = ctypes.c_int(), ctypes.c_int()
        pdfium_c.FPDF_PageToDevice(
            self._page, 0, 0, self._width, self._height, 0, x, y, device_x, device_y
        )
        return float(device_x.value), float(device_y.value)

    def inverse(self, left: float, top: float) -> Callable[[float, float], tuple[float, float]]:
        """Pixels of a crop whose corner is at (`left`, `top`) back to page space."""
        a, b, c, d, e, f = self._matrix
        determinant = a * d - b * c

        def to_page(x: float, y: float) -> tuple[float, float]:
            dx, dy = x + left - e, y + top - f
            return (d * dx - c * dy) / determinant, (a * dy - b * dx) / determinant

        return to_page

    def __call__(self, box: BBox) -> tuple[int, int, int, int] | None:
        """The pixel box (left, top, right, bottom) clamped to the bitmap; None if outside."""
        a, b, c, d, e, f = self._matrix
        xs, ys = [], []
        for x, y in ((box.x0, box.y0), (box.x0, box.y1), (box.x1, box.y0), (box.x1, box.y1)):
            xs.append(a * x + c * y + e)
            ys.append(b * x + d * y + f)
        left, right = max(0, int(min(xs))), min(self._width, int(max(xs)) + 1)
        top, bottom = max(0, int(min(ys))), min(self._height, int(max(ys)) + 1)
        if left >= right or top >= bottom:
            return None
        return left, top, right, bottom


def _overlapping(
    spans: Sequence[Span], boxes: Mapping[str, tuple[int, int, int, int] | None]
) -> dict[str, list[str]]:
    """For each span, the other spans whose pixel boxes overlap it (via a coarse grid)."""
    grid: dict[tuple[int, int], list[str]] = defaultdict(list)
    for span in spans:
        box = boxes[span.id]
        if box is not None:
            for cell in _cells(box):
                grid[cell].append(span.id)
    result: dict[str, list[str]] = {}
    for span in spans:
        box = boxes[span.id]
        found: set[str] = set()
        if box is not None:
            for cell in _cells(box):
                for other in grid[cell]:
                    other_box = boxes[other]
                    if other != span.id and other_box is not None and _intersects(box, other_box):
                        found.add(other)
        result[span.id] = sorted(found)
    return result


def _cells(box: tuple[int, int, int, int]) -> list[tuple[int, int]]:
    left, top, right, bottom = box
    return [
        (cx, cy)
        for cx in range(int(left // _GRID), int((right - 1) // _GRID) + 1)
        for cy in range(int(top // _GRID), int((bottom - 1) // _GRID) + 1)
    ]


def _intersects(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _measure(
    span: Span,
    boxes: Mapping[str, tuple[int, int, int, int] | None],
    neighbours: Sequence[str],
    diff: Image.Image,
    background: Image.Image,
    scale: float,
) -> SpanInk:
    box = boxes[span.id]
    if box is None:
        return SpanInk(span.id, OUTSIDE)
    left, top, right, bottom = box
    region = diff.crop(box)
    mask = None
    area = region.width * region.height
    if neighbours:
        mask = Image.new("L", region.size, 255)
        draw = ImageDraw.Draw(mask)
        for other in neighbours:
            other_box = boxes[other]
            assert other_box is not None
            draw.rectangle(
                (
                    other_box[0] - left,
                    other_box[1] - top,
                    other_box[2] - left - 1,
                    other_box[3] - top - 1,
                ),
                fill=0,
            )
        area = mask.histogram()[255]
        if area < (1 - MAX_SHARED_FRACTION) * region.width * region.height:
            return SpanInk(span.id, INCONCLUSIVE, area_px=area)
    histogram = region.histogram(mask=mask)
    changed = sum(histogram[CHANGE_THRESHOLD + 1 :])
    max_delta = next((value for value in range(255, -1, -1) if histogram[value]), 0)
    characters = max(1, len("".join(span.text.split())))
    return SpanInk(
        span_id=span.id,
        status=RENDERED,
        changed_px=changed,
        area_px=area,
        max_delta=max_delta,
        ink_per_char=round(changed / (scale * scale) / characters, 3),
        background=_median(background.crop(box).histogram(mask=mask)) / 255,
    )


def _median(histogram: Sequence[int]) -> int:
    """The lowest value at which half the pixels are counted (255 if none)."""
    running = list(accumulate(histogram))
    if not running or not running[-1]:
        return 255
    index = bisect_left(running, (running[-1] + 1) // 2)
    return index if index < len(running) else 255


class PageImages:
    """Pages of one document rendered for OCR (`ocr.Reader`): grayscale, the
    CropBox, without annotations (unless asked to draw them, to read what
    they draw), with or without the page's own text (without, to read only
    what is drawn over it), at up to `max_pixels`. The last page
    rendered is kept, since checks often read several regions of a page."""

    def __init__(
        self,
        source: Path | bytes,
        password: str = "",
        max_pixels: int = 12_000_000,
        *,
        annotations: bool = False,
        text: bool = True,
    ):
        self._pdf = open_pdf(source, password)
        self._max_pixels = max_pixels
        self._annotations = annotations
        self._text = text
        self._cached: tuple[int, float, Image.Image, _DeviceMapper] | None = None

    def close(self) -> None:
        self._pdf.close()

    def __call__(
        self, page: int, region: BBox | None, scale: float
    ) -> tuple[Image.Image, Callable[[float, float], tuple[float, float]]]:
        image, mapper = self._page(page, scale)
        left, top = 0, 0
        if region is not None:
            box = mapper(region)
            if box is None:
                raise ValueError("the region is outside the rendered page")
            left, top, right, bottom = box
            image = image.crop((left, top, max(right, left + 1), max(bottom, top + 1)))
        to_page = mapper.inverse(left, top)
        return image, to_page

    def _page(self, number: int, scale: float) -> tuple[Image.Image, _DeviceMapper]:
        if self._cached is not None and self._cached[:2] == (number, scale):
            return self._cached[2], self._cached[3]
        handle = self._pdf[number - 1]
        try:
            width, height = handle.get_size()
            if not renderable(BBox(0, 0, width, height)):
                raise ValueError(f"page {number} is too large to render")
            if width * height * scale * scale > self._max_pixels:
                scale = (self._max_pixels / (width * height)) ** 0.5
            if not self._text:
                _hide_text(handle)
            image = _render(handle, scale, annotations=self._annotations)
            mapper = _DeviceMapper(handle, image.size)
        finally:
            handle.close()
        self._cached = (number, scale, image, mapper)
        return image, mapper
