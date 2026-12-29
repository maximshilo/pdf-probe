"""Text spans and painted objects from pdfium (pypdfium2).

pdfium is the engine that also renders pages for the render diff, so the
bounds of a span here and its pixels there come from the same layout. Each
text object becomes a `Span` carrying everything that can hide it: render
mode, fill and stroke colour with their opacity (pdfium folds the
ExtGState's `/ca` into the fill alpha), the text matrix (tiny or squeezed
glyphs), the clip path in effect, and the optional-content layers it sits
in. Images, vector paths and shadings become `PageObject`s, so detectors
can tell whether something opaque was painted over a span.

pdfium does not return zero-width, Unicode-tag or bidi-control characters
as part of a text object's text. That is fine for the content an agent
reads; detecting those characters relies on pypdf's text (T003, the
`unicode` detector).

This is the only module that talks to pdfium's object API. Everything
downstream reads the model.
"""

from __future__ import annotations

import ctypes
import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from pdf_probe.errors import DecryptionError, PdfProbeError
from pdf_probe.model import Annotation, BBox, Color, Page, PageObject, PathShape, Piece, Span
from pdf_probe.taxonomy import Channel

# Font descriptor flags (PDF 32000-1, table 123).
_FIXED_PITCH = 1
_ITALIC = 1 << 6
_FORCE_BOLD = 1 << 18
# TeX names its bold fonts cmbx/sfbx (bold extended).
_BOLD_NAME = re.compile(r"bold|black|heavy|semibold|demi|cmbx|sfbx", re.IGNORECASE)
_ITALIC_NAME = re.compile(r"italic|oblique", re.IGNORECASE)
MONOSPACE_NAME = re.compile(
    r"mono|courier|consol|menlo|typewriter|cmtt|sftt|nimbusmon|inconsolata|sourcecode|firacode|"
    r"(^|[^a-z])code([^a-z]|$)|[^a-z]tt([^a-z]|$)",
    re.IGNORECASE,
)
"""Font names of common fixed-pitch families, for fonts without descriptor flags."""
# A span whose text averages more than this many ems per character may hold
# wide gaps (a table row drawn in one text object); gaps wider than
# PIECE_GAP ems split it into pieces.
SPREAD = 0.6
# Between two horizontal rules (a ruled table), spans averaging more than
# this are checked too: a row of long cells averages less, though its
# columns are far apart.
RULED_SPREAD = 0.4
# ...and split only at gaps this wide (a column's gap, not justified spacing).
RULED_PIECE_GAP = 1.2
# Monospaced text in a ruled table (pdfTeX's `\texttt` names) splits at jumps
# this wide: half again its space (0.5 to 0.6 ems, which a monospaced font
# never stretches), where the columns' gap may be as narrow as 1.1 ems.
MONO_PIECE_GAP = 0.9
PIECE_GAP = 0.6
MIN_PIECE_CHARS = 2
# Coordinates beyond this (points) are clamped: far off any page.
FAR = 1e9
# A text matrix whose axes are this far from perpendicular slants the glyphs.
SKEW_ITALIC = 0.15
ROTATION_SNAP = 2.0
# Form XObjects nest; deeper nesting than this is either a bug or an attack.
MAX_FORM_DEPTH = 16
# Drawn-text detection (D-050) reads each path's segments; past this many
# paths on a page (scatter plots, maps) their shapes aren't read.
MAX_SHAPED_PATHS = 20_000
# ...nor more than this many segments of one path.
MAX_SEGMENTS = 64
# A straight segment is diagonal when its shorter extent is more than this
# share of its longer one (about 11 degrees off the axes).
DIAGONAL = 0.2
# pdfium's error code for a missing or wrong password (FPDF_ERR_PASSWORD).
_ERR_PASSWORD = 4

_OBJECT_KINDS = {
    pdfium_c.FPDF_PAGEOBJ_PATH: "path",
    pdfium_c.FPDF_PAGEOBJ_IMAGE: "image",
    pdfium_c.FPDF_PAGEOBJ_SHADING: "shading",
}
# A clip path segment that starts a new piece of the path.
_MOVETO = pdfium_c.FPDF_SEGMENT_MOVETO


def open_pdf(source: Path | bytes, password: str = "") -> pdfium.PdfDocument:
    """Open `source` with pdfium, raising pdf-probe errors with one-line messages."""
    try:
        return pdfium.PdfDocument(
            str(source) if isinstance(source, Path) else source, password=password or None
        )
    except pdfium.PdfiumError as exc:
        if getattr(exc, "err_code", None) == _ERR_PASSWORD:
            message = (
                "the PDF is encrypted and the password given is wrong"
                if password
                else "the PDF is encrypted; pass its password with --password"
            )
            raise DecryptionError(message) from exc
        raise PdfProbeError(f"the file is damaged or not a PDF ({exc})") from exc


def pdf_version(pdf: pdfium.PdfDocument) -> str | None:
    version = pdf.get_version()
    return f"{version // 10}.{version % 10}" if version else None


def is_encrypted(pdf: pdfium.PdfDocument) -> bool:
    return bool(pdfium_c.FPDF_GetSecurityHandlerRevision(pdf.raw) != -1)


def extract_pages(pdf: pdfium.PdfDocument) -> tuple[Page, ...]:
    return tuple(extract_page(pdf, index) for index in range(len(pdf)))


APPEARANCE_Z = 1_000_000
"""Paint order given to text annotations draw: above everything on the page."""
_WRITTEN = frozenset({"popup", "link", "highlight", "underline", "squiggly"})


def with_appearances(pages: Sequence[Page], copy: pdfium.PdfDocument) -> tuple[Page, ...]:
    """`pages` with the text their visible annotations draw (a FreeText box,
    a stamp's word, a form field's value) added as spans.

    `copy` is a second, in-memory opening of the same file: each page with
    such annotations is flattened there (`FPDFPage_Flatten`, appearances
    merged into the content as a viewer shows them; hidden annotations are
    left out) and read again. Spans that weren't on the page before, inside
    an annotation's rect, are what it draws. The original document is
    never changed, and the copy is never written anywhere."""
    result = []
    for page in pages:
        candidates = [
            a
            for a in page.annotations
            if not a.hidden and a.appearance and a.subtype not in _WRITTEN
        ]
        if not candidates:
            result.append(page)
            continue
        handle = copy[page.number - 1]
        try:
            flattened = pdfium_c.FPDFPage_Flatten(handle.raw, pdfium_c.FLAT_NORMALDISPLAY)
        finally:
            handle.close()
        if flattened != pdfium_c.FLATTEN_SUCCESS:
            result.append(page)
            continue
        again = extract_page(copy, page.number - 1)
        known = {_key(span) for span in page.spans}
        added: list[Span] = []
        for span in again.spans:
            if _key(span) in known:
                continue
            owner = next((a for a in candidates if _centre_in(span.bbox, a.bbox)), None)
            if owner is None:
                continue
            channel = Channel.FORM_FIELD if owner.subtype == "widget" else Channel.ANNOTATION
            added.append(
                replace(
                    span,
                    id=f"p{page.number}-s{len(page.spans) + len(added):04d}",
                    channel=channel,
                    z=APPEARANCE_Z + len(added),
                )
            )
        result.append(replace(page, spans=page.spans + tuple(added)))
    return tuple(result)


def _key(span: Span) -> tuple[str, int, int]:
    return span.text.strip(), round(span.bbox.x0), round(span.bbox.y0)


def _centre_in(box: BBox, area: BBox) -> bool:
    x, y = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
    return area.x0 <= x <= area.x1 and area.y0 <= y <= area.y1


def extract_page(pdf: pdfium.PdfDocument, index: int) -> Page:
    """The spans and painted objects of page `index` (0-based), in paint order."""
    number = index + 1
    try:
        page = pdf[index]
        textpage = page.get_textpage()
    except pdfium.PdfiumError as exc:
        # What a viewer would show of this page is unknown: fail closed.
        raise PdfProbeError(f"pdfium couldn't load page {number} ({exc})") from exc
    try:
        spans: list[Span] = []
        objects: list[PageObject] = []
        handles: list[pdfium.PdfObject] = []
        textless: list[tuple[pdfium.PdfObject, Matrix]] = []
        paths = 0
        for z, (obj, to_page) in enumerate(_walk(page)):
            if obj.type == pdfium_c.FPDF_PAGEOBJ_TEXT:
                span = _span(obj, to_page, textpage, number, f"p{number}-s{len(spans):04d}", z)
                if span is not None:
                    if _spread_out(span):
                        span = replace(span, pieces=_pieces(obj, span, textpage))
                    spans.append(span)
                    handles.append(obj)
                else:
                    textless.append((obj, to_page))
            elif obj.type in _OBJECT_KINDS:
                if obj.type == pdfium_c.FPDF_PAGEOBJ_PATH:
                    paths += 1
                objects.append(_page_object(obj, to_page, z, shaped=paths <= MAX_SHAPED_PATHS))
        if textless:
            spans = _redrawn(pdf, page, spans, handles, textless)
        rules = _horizontal_rules(objects)
        if len(rules) >= 2:
            for index, (span, obj) in enumerate(zip(spans, handles, strict=True)):
                if not span.pieces and _spread_out(span, RULED_SPREAD) and _ruled(span, rules):
                    gap = MONO_PIECE_GAP if span.monospace else RULED_PIECE_GAP
                    pieces = _pieces(obj, span, textpage, gap)
                    spans[index] = replace(span, pieces=pieces)
        return Page(
            number=number,
            media_box=_box(page.get_mediabox()),
            crop_box=_box(page.get_cropbox()),
            rotation=page.get_rotation(),
            spans=tuple(spans),
            objects=tuple(objects),
            annotations=_annotations(page),
            unshaped_paths=max(0, paths - MAX_SHAPED_PATHS),
        )
    finally:
        textpage.close()
        page.close()


Matrix = tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _walk(page: pdfium.PdfPage) -> Iterator[tuple[pdfium.PdfObject, Matrix]]:
    """Every page object in paint order, descending into form XObjects, with the
    matrix from its container's space to page space.

    pdfium reports a nested object's bounds, matrix and clip path in the
    space of the form that contains it. It bakes the form's own `/Matrix`
    in, but not the transformation in effect where the form is drawn (the
    form object's matrix, typically a `cm` before `Do`). Clip paths of form
    objects and their contents aren't readable through pdfium's API (it
    reports no paths), so `Span.clip` is only known for top-level text; the
    render diff still sees what such a clip hides.
    """
    to_page: dict[int, Matrix] = {}
    for obj in page.get_objects(max_depth=MAX_FORM_DEPTH):
        container = obj.container
        outer = IDENTITY if container is None else to_page.get(id(container), IDENTITY)
        if obj.type == pdfium_c.FPDF_PAGEOBJ_FORM:
            to_page[id(obj)] = multiply(_full_matrix(obj.raw), outer)
        yield obj, outer


# A redrawn copy's bounds match the span's to within this (points).
REDRAWN_TOLERANCE = 0.5
# ...and its glyphs, rendered alone, differ in at most this share of pixels.
REDRAWN_MAX_DIFFERENT = 0.02


def _redrawn(
    pdf: pdfium.PdfDocument,
    page: pdfium.PdfPage,
    spans: list[Span],
    handles: list[pdfium.PdfObject],
    textless: list[tuple[pdfium.PdfObject, Matrix]],
) -> list[Span]:
    """Spans that paint nothing but are drawn again, visibly, with the same glyphs.

    pdfium reads text drawn twice in the same place once, and gives it to the
    first object. Some tools write an invisible copy first and the visible
    text after it (TikZ measuring a node), so the extracted span carries the
    invisible copy's paint although a person sees the words. Such a span
    takes the visible copy's paint. The copy must use the same font and size,
    lie in the same place, and render the same glyphs: different words drawn
    over invisible text change nothing here.
    """
    copies = []
    for obj, to_page in textless:
        mode = int(pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw))
        fill = _color(pdfium_c.FPDFPageObj_GetFillColor, obj.raw)
        stroke = _color(pdfium_c.FPDFPageObj_GetStrokeColor, obj.raw)
        if _paints(mode, fill, stroke):
            box = transform(_box(obj.get_bounds()), to_page)
            copies.append((obj, box, mode, fill, stroke))
    if not copies:
        return spans
    result = list(spans)
    for index, (span, handle) in enumerate(zip(spans, handles, strict=True)):
        if _paints(span.render_mode, span.fill, span.stroke):
            continue
        for obj, box, mode, fill, stroke in copies:
            if _same_place(span.bbox, box) and _same_glyphs(pdf, page, handle, obj):
                result[index] = replace(span, render_mode=mode, fill=fill, stroke=stroke)
                break
    return result


def _paints(mode: int, fill: Color | None, stroke: Color | None) -> bool:
    """Whether text in this render mode and paint leaves any mark."""
    filled = mode in (0, 2, 4, 6) and fill is not None and fill.alpha > 0
    stroked = mode in (1, 2, 5, 6) and stroke is not None and stroke.alpha > 0
    return filled or stroked


def _same_place(a: BBox, b: BBox) -> bool:
    return all(
        abs(p - q) <= REDRAWN_TOLERANCE
        for p, q in ((a.x0, b.x0), (a.y0, b.y0), (a.x1, b.x1), (a.y1, b.y1))
    )


def _same_glyphs(
    pdf: pdfium.PdfDocument, page: pdfium.PdfPage, a: pdfium.PdfObject, b: pdfium.PdfObject
) -> bool:
    """Whether two text objects draw the same glyphs: same font and size, and the
    same shapes when both are rendered alone in opaque black."""
    fonts = {
        ctypes.cast(pdfium_c.FPDFTextObj_GetFont(obj.raw), ctypes.c_void_p).value for obj in (a, b)
    }
    if len(fonts) != 1 or None in fonts:
        return False
    size_a, size_b = ctypes.c_float(), ctypes.c_float()
    if not (
        pdfium_c.FPDFTextObj_GetFontSize(a.raw, size_a)
        and pdfium_c.FPDFTextObj_GetFontSize(b.raw, size_b)
        and abs(size_a.value - size_b.value) < 0.01
    ):
        return False
    shapes = []
    for obj in (a, b):
        pdfium_c.FPDFTextObj_SetTextRenderMode(obj.raw, pdfium_c.FPDF_TEXTRENDERMODE_FILL)
        pdfium_c.FPDFPageObj_SetFillColor(obj.raw, 0, 0, 0, 255)
        shapes.append(_glyph_mask(pdf, page, obj))
    first, second = shapes
    if first is None or second is None or len(first) != len(second) or not any(first):
        return False
    different = sum(x != y for x, y in zip(first, second, strict=True))
    return different <= REDRAWN_MAX_DIFFERENT * max(1, sum(first))


def _glyph_mask(
    pdf: pdfium.PdfDocument, page: pdfium.PdfPage, obj: pdfium.PdfObject
) -> list[bool] | None:
    """Where a text object rendered alone (at 2x) puts ink, row by row."""
    bitmap = pdfium_c.FPDFTextObj_GetRenderedBitmap(pdf.raw, page.raw, obj.raw, 2.0)
    if not bitmap:
        return None
    try:
        width = pdfium_c.FPDFBitmap_GetWidth(bitmap)
        height = pdfium_c.FPDFBitmap_GetHeight(bitmap)
        stride = pdfium_c.FPDFBitmap_GetStride(bitmap)
        if width <= 0 or height <= 0 or width * height > 4_000_000:
            return None
        buffer = ctypes.cast(
            pdfium_c.FPDFBitmap_GetBuffer(bitmap),
            ctypes.POINTER(ctypes.c_ubyte * (stride * height)),
        ).contents
        # BGRA: a glyph pixel has some alpha.
        return [
            buffer[row * stride + col * 4 + 3] > 64 for row in range(height) for col in range(width)
        ]
    finally:
        pdfium_c.FPDFBitmap_Destroy(bitmap)


def multiply(first: Matrix, then: Matrix) -> Matrix:
    """The matrix applying `first`, then `then` (PDF row-vector convention)."""
    a, b, c, d, e, f = first
    p, q, r, s, t, u = then
    return (
        a * p + b * r,
        a * q + b * s,
        c * p + d * r,
        c * q + d * s,
        e * p + f * r + t,
        e * q + f * s + u,
    )


def transform(box: BBox, matrix: Matrix) -> BBox:
    if matrix == IDENTITY:
        return box
    a, b, c, d, e, f = matrix
    corners = [(box.x0, box.y0), (box.x0, box.y1), (box.x1, box.y0), (box.x1, box.y1)]
    xs = [a * x + c * y + e for x, y in corners]
    ys = [b * x + d * y + f for x, y in corners]
    return _rounded(BBox(min(xs), min(ys), max(xs), max(ys)))


def _span(
    obj: pdfium.PdfObject,
    to_page: Matrix,
    textpage: pdfium.PdfTextPage,
    page: int,
    span_id: str,
    z: int,
) -> Span | None:
    text = _text(obj, textpage)
    if not text.strip():
        return None
    handle = obj.raw
    size = ctypes.c_float()
    if not pdfium_c.FPDFTextObj_GetFontSize(handle, size):
        size.value = 0.0
    a, b, c, d, _, origin_y = multiply(_full_matrix(handle), to_page)
    vertical = math.hypot(c, d)
    horizontal = math.hypot(a, b)
    font = _font_name(handle)
    render_mode = int(pdfium_c.FPDFTextObj_GetTextRenderMode(handle))
    fill = _color(pdfium_c.FPDFPageObj_GetFillColor, handle)
    stroke = _color(pdfium_c.FPDFPageObj_GetStrokeColor, handle)
    style = _style(handle, font)
    skew = abs(a * c + b * d) / (horizontal * vertical) if horizontal and vertical else 0.0
    return Span(
        id=span_id,
        page=page,
        text=text,
        bbox=transform(_box(obj.get_bounds()), to_page),
        font=font,
        size=round(_finite(size.value), 3),
        effective_size=round(_finite(size.value * vertical), 3),
        horizontal_scale=round(_finite(horizontal / vertical), 3) if vertical else 0.0,
        render_mode=render_mode,
        fill=fill,
        stroke=stroke,
        clip=_clip(handle, to_page, _box(obj.get_bounds())),
        layers=_layers(handle),
        z=z,
        baseline=round(_finite(origin_y, FAR), 3),
        bold=style.bold or _fake_bold(render_mode, fill, stroke),
        italic=style.italic or _finite(skew) > SKEW_ITALIC,
        monospace=style.monospace,
        rotation=_rotation(a, b),
    )


@dataclass(frozen=True)
class _Style:
    bold: bool
    italic: bool
    monospace: bool


def _style(handle: object, name: str) -> _Style:
    """Weight and style from the font's descriptor, with its name as the fallback
    (the standard 14 fonts have no descriptor)."""
    font = pdfium_c.FPDFTextObj_GetFont(handle)
    weight, flags, angle = -1, -1, 0
    if font:
        weight = int(pdfium_c.FPDFFont_GetWeight(font))
        flags = int(pdfium_c.FPDFFont_GetFlags(font))
        italic_angle = ctypes.c_int()
        if pdfium_c.FPDFFont_GetItalicAngle(font, italic_angle):
            angle = italic_angle.value
    flags = max(flags, 0)
    base = name.split("+", 1)[-1]
    return _Style(
        bold=weight >= 600 or bool(flags & _FORCE_BOLD) or bool(_BOLD_NAME.search(base)),
        italic=bool(flags & _ITALIC) or angle != 0 or bool(_ITALIC_NAME.search(base)),
        monospace=bool(flags & _FIXED_PITCH) or bool(MONOSPACE_NAME.search(base)),
    )


def _fake_bold(render_mode: int, fill: Color | None, stroke: Color | None) -> bool:
    """Text filled and stroked in the same colour: a common way to embolden a
    regular font."""
    if render_mode != 2 or fill is None or stroke is None:
        return False
    return (fill.r, fill.g, fill.b) == (stroke.r, stroke.g, stroke.b)


def _rotation(a: float, b: float) -> float:
    """The baseline's direction in degrees, from 0 up to 360, snapped to right angles."""
    if a == 0 and b == 0:
        return 0.0
    angle = math.degrees(math.atan2(b, a)) % 360.0
    for right in (0.0, 90.0, 180.0, 270.0, 360.0):
        if abs(angle - right) <= ROTATION_SNAP:
            return right % 360.0
    return round(angle, 1)


def _spread_out(span: Span, spread: float = SPREAD) -> bool:
    """Whether the span is much wider than its text needs: it may hold gaps."""
    text = span.text.strip()
    if span.rotation != 0 or len(text) < MIN_PIECE_CHARS or span.effective_size <= 0:
        return False
    return span.bbox.width / len(text) > spread * span.effective_size


def _horizontal_rules(objects: list[PageObject]) -> list[BBox]:
    return [
        obj.bbox
        for obj in objects
        if obj.kind == "path" and obj.bbox.height <= 2.5 and obj.bbox.width >= 8
    ]


def _ruled(span: Span, rules: list[BBox]) -> bool:
    """Whether a rule runs above and another below the span, both across it."""
    box = span.bbox
    across = [r for r in rules if r.x0 <= box.x0 + 1 and r.x1 >= box.x1 - 1]
    return any(r.y0 >= box.y1 for r in across) and any(r.y1 <= box.y0 for r in across)


def _pieces(
    obj: pdfium.PdfObject, span: Span, textpage: pdfium.PdfTextPage, gap_em: float = PIECE_GAP
) -> tuple[Piece, ...]:
    """The span's text split where its characters leave a wide gap.

    The text page knows each character's box and text object; the span's
    characters are found from a point inside it, then walked in both
    directions while they belong to the same object. Spans whose
    characters can't be found (objects inside forms, say) get no pieces.
    """
    raw = textpage.raw
    target = ctypes.cast(obj.raw, ctypes.c_void_p).value
    middle = (span.bbox.y0 + span.bbox.y1) / 2
    index = -1
    # Just inside each end first: in a row drawn with kerning only, points
    # partway across can all fall in the gaps between its cells.
    inset = min(1.0, span.bbox.width / 4)
    points = [span.bbox.x0 + inset, span.bbox.x1 - inset]
    points += [span.bbox.x0 + f * span.bbox.width for f in (0.02, 0.1, 0.3, 0.5)]
    for x in points:
        index = pdfium_c.FPDFText_GetCharIndexAtPos(raw, x, middle, 2.0, span.effective_size)
        if index >= 0 and _object_of(raw, index) == target:
            break
        index = -1
    if index < 0:
        return ()
    count = pdfium_c.FPDFText_CountChars(raw)
    first = index
    while first > 0 and _object_of(raw, first - 1) in (target, None):
        first -= 1
    last = index
    while last + 1 < count and _object_of(raw, last + 1) in (target, None):
        last += 1
    gap = gap_em * span.effective_size
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    pieces: list[tuple[list[str], float, float]] = []
    previous: float | None = None
    for char in range(first, last + 1):
        code = pdfium_c.FPDFText_GetUnicode(raw, char)
        text = chr(code) if 0 < code < 0x110000 else ""
        if pdfium_c.FPDFText_IsGenerated(raw, char) or not text.strip():
            if pieces:
                pieces[-1][0].append(" ")
            continue
        if not pdfium_c.FPDFText_GetCharBox(raw, char, left, right, bottom, top):
            continue
        if previous is None or left.value - previous > gap:
            pieces.append(([text], left.value, right.value))
        else:
            chars, x0, x1 = pieces[-1]
            chars.append(text)
            pieces[-1] = (chars, x0, max(x1, right.value))
        previous = right.value
    if len(pieces) < 2:
        return ()
    return tuple(
        Piece("".join(chars).strip(), round(x0, 3), round(x1, 3)) for chars, x0, x1 in pieces
    )


def _object_of(textpage: object, index: int) -> int | None:
    """The address of the text object character `index` belongs to (None for
    characters pdfium generated, such as spaces)."""
    obj = pdfium_c.FPDFText_GetTextObject(textpage, index)
    return ctypes.cast(obj, ctypes.c_void_p).value if obj else None


def _page_object(
    obj: pdfium.PdfObject, to_page: Matrix, z: int, *, shaped: bool = True
) -> PageObject:
    handle = obj.raw
    kind = _OBJECT_KINDS[obj.type]
    transparent = bool(pdfium_c.FPDFPageObj_HasTransparency(handle))
    fill = _color(pdfium_c.FPDFPageObj_GetFillColor, handle) if kind == "path" else None
    if kind == "path":
        fill_mode, stroke = ctypes.c_int(), ctypes.c_int()
        filled = bool(pdfium_c.FPDFPath_GetDrawMode(handle, fill_mode, stroke)) and bool(
            fill_mode.value
        )
        opaque = filled and fill is not None and fill.alpha >= 1.0 and not transparent
    else:
        opaque = not transparent
    return PageObject(
        kind=kind,
        bbox=transform(_box(obj.get_bounds()), to_page),
        z=z,
        fill=fill,
        opaque=opaque,
        clip=_clip(handle, to_page),
        shape=_shape(handle, to_page) if kind == "path" and shaped else None,
    )


_ANNOTATION_KINDS = {
    getattr(pdfium_c, f"FPDF_ANNOT_{name.upper()}"): name
    for name in (
        "text",
        "link",
        "freetext",
        "line",
        "square",
        "circle",
        "polygon",
        "polyline",
        "highlight",
        "underline",
        "squiggly",
        "strikeout",
        "stamp",
        "caret",
        "ink",
        "popup",
        "fileattachment",
        "sound",
        "movie",
        "widget",
        "screen",
        "printermark",
        "trapnet",
        "watermark",
        "threed",
        "richmedia",
        "xfawidget",
        "redact",
    )
}
_HIDING_FLAGS = pdfium_c.FPDF_ANNOT_FLAG_HIDDEN | pdfium_c.FPDF_ANNOT_FLAG_NOVIEW
MAX_ANNOTATIONS = 2_000
"""Per page; more are a damaged or hostile file, and the rest aren't read."""


def _annotations(page: pdfium.PdfPage) -> tuple[Annotation, ...]:
    """The page's annotations: kind, place, visibility, whether they draw."""
    found = []
    count = min(max(pdfium_c.FPDFPage_GetAnnotCount(page.raw), 0), MAX_ANNOTATIONS)
    for index in range(count):
        handle = pdfium_c.FPDFPage_GetAnnot(page.raw, index)
        if not handle:
            continue
        try:
            rect = pdfium_c.FS_RECTF()
            if not pdfium_c.FPDFAnnot_GetRect(handle, rect):
                continue
            kind = _ANNOTATION_KINDS.get(pdfium_c.FPDFAnnot_GetSubtype(handle), "unknown")
            flags = pdfium_c.FPDFAnnot_GetFlags(handle)
            appearance = pdfium_c.FPDFAnnot_GetAP(
                handle, pdfium_c.FPDF_ANNOT_APPEARANCEMODE_NORMAL, None, 0
            )
            box = _rounded(
                BBox(
                    _finite(min(rect.left, rect.right)),
                    _finite(min(rect.bottom, rect.top)),
                    _finite(max(rect.left, rect.right)),
                    _finite(max(rect.bottom, rect.top)),
                )
            )
            found.append(Annotation(index, kind, box, bool(flags & _HIDING_FLAGS), appearance > 2))
        finally:
            pdfium_c.FPDFPage_CloseAnnot(handle)
    return tuple(found)


def _shape(handle: object, to_page: Matrix) -> PathShape:
    """The path's segments (up to `MAX_SEGMENTS`) and paint, in page space."""
    fill_mode, stroke = ctypes.c_int(), ctypes.c_int()
    drawn = bool(pdfium_c.FPDFPath_GetDrawMode(handle, fill_mode, stroke))
    filled, stroked = drawn and bool(fill_mode.value), drawn and bool(stroke.value)
    matrix = multiply(_full_matrix(handle), to_page)
    count = min(max(pdfium_c.FPDFPath_CountSegments(handle), 0), MAX_SEGMENTS)
    curves = diagonals = closed = False
    first: tuple[float, float] | None = None
    previous: tuple[float, float] | None = None
    x, y = ctypes.c_float(), ctypes.c_float()
    a, b, c, d, e, f = matrix
    for index in range(count):
        segment = pdfium_c.FPDFPath_GetPathSegment(handle, index)
        if not segment or not pdfium_c.FPDFPathSegment_GetPoint(segment, x, y):
            continue
        point = (a * x.value + c * y.value + e, b * x.value + d * y.value + f)
        kind = pdfium_c.FPDFPathSegment_GetType(segment)
        first = first or point
        closed = closed or bool(pdfium_c.FPDFPathSegment_GetClose(segment))
        if kind == pdfium_c.FPDF_SEGMENT_BEZIERTO:
            curves = True
        elif kind == pdfium_c.FPDF_SEGMENT_LINETO and previous is not None:
            dx, dy = abs(point[0] - previous[0]), abs(point[1] - previous[1])
            diagonals = diagonals or min(dx, dy) > DIAGONAL * max(dx, dy) > 0
        previous = point
    if first is not None and previous is not None and count > 2:
        closed = closed or (
            abs(first[0] - previous[0]) < 0.01 and abs(first[1] - previous[1]) < 0.01
        )
    return PathShape(
        segments=count,
        curves=curves,
        diagonals=diagonals,
        stroked=stroked,
        filled=filled,
        stroke=_color(pdfium_c.FPDFPageObj_GetStrokeColor, handle) if stroked else None,
        closed=closed,
    )


def _text(obj: pdfium.PdfObject, textpage: pdfium.PdfTextPage) -> str:
    length = pdfium_c.FPDFTextObj_GetText(obj.raw, textpage.raw, None, 0)
    if length <= 0:
        return ""
    buffer = ctypes.create_string_buffer(length * 2)
    pdfium_c.FPDFTextObj_GetText(
        obj.raw, textpage.raw, ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ushort)), length
    )
    return buffer.raw.decode("utf-16-le", errors="replace").split("\0", 1)[0]


def _font_name(handle: object) -> str:
    font = pdfium_c.FPDFTextObj_GetFont(handle)
    if not font:
        return ""
    length = pdfium_c.FPDFFont_GetBaseFontName(font, None, 0)
    if length <= 0:
        return ""
    buffer = ctypes.create_string_buffer(length)
    pdfium_c.FPDFFont_GetBaseFontName(font, buffer, length)
    return buffer.value.decode("utf-8", errors="replace")


def _full_matrix(handle: object) -> Matrix:
    matrix = pdfium_c.FS_MATRIX()
    if not pdfium_c.FPDFPageObj_GetMatrix(handle, matrix):
        return IDENTITY
    return matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f


def _color(getter: object, handle: object) -> Color | None:
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    if not getter(handle, r, g, b, a):  # type: ignore[operator]
        return None
    return Color(
        round(r.value / 255, 3),
        round(g.value / 255, 3),
        round(b.value / 255, 3),
        round(a.value / 255, 3),
    )


def _clip(handle: object, to_page: Matrix, near: BBox | None = None) -> BBox | None:
    """The bounds of the object's clip path: the intersection of its paths.

    Bezier control points are included in each path's bounds, which can
    only make the clip look larger, never hide text that is visible. An
    empty intersection is a zero-size box at the origin. With `near` (the
    object's own bounds), a path made of several pieces (rectangles one per
    line, say) counts only the pieces that touch the object: the bounds of
    all of them together would cover lines no piece shows.
    """
    clip = pdfium_c.FPDFPageObj_GetClipPath(handle)
    if not clip:
        return None
    result: BBox | None = None
    for path in range(pdfium_c.FPDFClipPath_CountPaths(clip)):
        pieces: list[list[tuple[float, float]]] = []
        for index in range(pdfium_c.FPDFClipPath_CountPathSegments(clip, path)):
            segment = pdfium_c.FPDFClipPath_GetPathSegment(clip, path, index)
            x, y = ctypes.c_float(), ctypes.c_float()
            if not segment or not pdfium_c.FPDFPathSegment_GetPoint(segment, x, y):
                continue
            if not pieces or pdfium_c.FPDFPathSegment_GetType(segment) == _MOVETO:
                pieces.append([])
            pieces[-1].append((x.value, y.value))
        boxes = [_bounds(points) for points in pieces if points]
        if not boxes:
            continue
        if near is not None and len(boxes) > 1:
            touching = [box for box in boxes if box.intersection(near) is not None]
            boxes = touching or [BBox(0.0, 0.0, 0.0, 0.0)]
        bounds = boxes[0]
        for box in boxes[1:]:
            bounds = bounds.union(box)
        if result is None:
            result = bounds
        else:
            result = result.intersection(bounds) or BBox(0.0, 0.0, 0.0, 0.0)
    return transform(_rounded(result), to_page) if result is not None else None


def _bounds(points: Sequence[tuple[float, float]]) -> BBox:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return BBox(min(xs), min(ys), max(xs), max(ys))


def _layers(handle: object) -> tuple[str, ...]:
    """Names of the optional-content groups (`/OC` marked content) around the object."""
    names: list[str] = []
    for index in range(pdfium_c.FPDFPageObj_CountMarks(handle)):
        mark = pdfium_c.FPDFPageObj_GetMark(handle, index)
        if mark and _mark_name(mark) == "OC":
            name = _mark_string(mark, "Name")
            if name is not None and name not in names:
                names.append(name)
    return tuple(names)


def _mark_name(mark: object) -> str:
    length = ctypes.c_ulong()
    if not pdfium_c.FPDFPageObjMark_GetName(mark, None, 0, length) or not length.value:
        return ""
    buffer = ctypes.create_string_buffer(length.value)
    pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ushort))
    pdfium_c.FPDFPageObjMark_GetName(mark, pointer, length.value, length)
    return buffer.raw.decode("utf-16-le", errors="replace").split("\0", 1)[0]


def _mark_string(mark: object, key: str) -> str | None:
    length = ctypes.c_ulong()
    encoded = key.encode("ascii")
    if not pdfium_c.FPDFPageObjMark_GetParamStringValue(mark, encoded, None, 0, length):
        return None
    buffer = ctypes.create_string_buffer(length.value)
    pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ushort))
    pdfium_c.FPDFPageObjMark_GetParamStringValue(mark, encoded, pointer, length.value, length)
    return buffer.raw.decode("utf-16-le", errors="replace").split("\0", 1)[0]


def _box(bounds: tuple[float, float, float, float]) -> BBox:
    x0, y0, x1, y1 = bounds
    return _rounded(BBox(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))


def _rounded(box: BBox) -> BBox:
    if all(-FAR <= value <= FAR for value in (box.x0, box.y0, box.x1, box.y1)):
        # The common case (NaN fails every comparison, so it takes the long way).
        return BBox(
            round(box.x0, 3) + 0.0,
            round(box.y0, 3) + 0.0,
            round(box.x1, 3) + 0.0,
            round(box.y1, 3) + 0.0,
        )
    values = [_finite(value, FAR) for value in (box.x0, box.y0, box.x1, box.y1)]
    if box.x0 != box.x0 or box.x1 != box.x1:  # NaN: put the box far off the page
        values[0] = values[2] = FAR
    if box.y0 != box.y0 or box.y1 != box.y1:
        values[1] = values[3] = FAR
    x0, y0, x1, y1 = (round(value, 3) + 0.0 for value in values)
    return BBox(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _finite(value: float, default: float = 0.0) -> float:
    """`value`, or for infinity ±FAR and for NaN `default`. A hostile matrix or
    font size can overflow; a size of 0 counts as unreadable and a position
    FAR away as off the page, so such text is never taken as visible."""
    if math.isnan(value):
        return default
    if math.isinf(value):
        return FAR if value > 0 else -FAR
    return max(-FAR, min(FAR, value))
