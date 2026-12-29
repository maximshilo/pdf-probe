"""A flattened, image-only copy of a PDF: the last-resort safe output.

When a document is quarantined, or a person needs to pass on a PDF they
don't trust, the safe copy is a picture of each page. Rendering the pages
and writing the bitmaps as a new PDF drops every text object, font,
annotation, form, script, attachment and metadata entry, so what is left is
what a person sees, and nothing a person doesn't (hidden text leaves no
ink). The copy has no text layer at all.

The pages are rendered in the analysing child process under the usual
limits (`api.flatten`), which writes each page's pixels, zlib-compressed,
into a folder the parent made. Over the JSON pipe it sends only their
sizes. Files rather than the pipe, because a long document's pixels would
outgrow the pipe's bound and the parent's memory; the parent reads one
page at a time. The parent never decodes an image format the child
produced: it checks each page decompresses to exactly the advertised
width × height pixels, encodes them itself, and writes the PDF with a
minimal writer of its own, so even a child taken over by a hostile file
can only change the pictures, not add anything else to the copy. The
output is deterministic: the same input and options give the same bytes.

Annotations are drawn as a viewer draws them (a stamp, a filled-in form
field's appearance), because a person sees them: each page's appearances
are merged into its content in memory first, since pdfium draws form
widgets only in a form environment, which is never started (and this
pdfium has no JavaScript engine). A field without an appearance, which
viewers draw from its value, isn't drawn.
"""

from __future__ import annotations

import io
import math
import zlib
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from pdf_probe.errors import PdfProbeError
from pdf_probe.model import page_ranges

DPI = 150
MIN_DPI = 36
MAX_DPI = 600
MAX_PIXELS = 36_000_000
"""Per page (A0 at 150 dpi); larger pages are rendered at a lower resolution."""
JPEG_QUALITY = 85
JPEG_SHARE = 1 / 3
"""A page is stored as JPEG only when that is under this share of its lossless size."""
_MAX_SIDE_POINTS = 14_400.0


@dataclass(frozen=True)
class RenderedPage:
    """One page as the child rendered it: the pixels are in `page-<number>.z`."""

    number: int
    width: int
    height: int
    gray: bool
    scale: float
    """Pixels per point."""
    points: tuple[float, float]
    """The page's size as a viewer shows it (rotated), in points."""

    @property
    def size(self) -> int:
        return self.width * self.height * (1 if self.gray else 3)


@dataclass(frozen=True)
class Flattened:
    """What `pdf_probe.flatten()` wrote."""

    path: Path
    pages: int
    """Pages in the copy."""
    page_count: int
    """Pages in the original."""
    dpi: int
    bytes: int
    unread_pages: tuple[int, ...] = ()
    """Pages whose visible content pdf-probe couldn't read (drawn text,
    handwriting, pictures, what annotations draw): the copy passes it on as
    pixels, unchecked (D-048)."""


def selected(spec: str | None, page_count: int) -> list[int]:
    """The page numbers `spec` (`--pages`) picks out of `page_count`, in order."""
    if not spec:
        return list(range(1, page_count + 1))
    ranges = page_ranges(spec)
    return [
        number
        for number in range(1, page_count + 1)
        if any(start <= number <= (end or page_count) for start, end in ranges)
    ]


# ------------------------------------------------------- in the analyser


def render_pages(
    path: Path,
    folder: Path,
    *,
    password: str = "",
    dpi: int = DPI,
    pages: str | None = None,
    annotations: bool = True,
    max_pages: int = 5_000,
) -> dict[str, Any]:
    """Render the selected pages into `folder`; their sizes as JSON."""
    from pdf_probe.extract.spans import open_pdf

    pdf = open_pdf(path, password)
    try:
        count = len(pdf)
        if count > max_pages:
            raise PdfProbeError(
                f"the PDF has more pages than the limit ({count:,} > {max_pages:,})"
            )
        numbers = selected(pages, count)
        if not numbers:
            noun = "page" if count == 1 else "pages"
            raise PdfProbeError(f"the page range {pages} selects none of its {count:,} {noun}")
        unread = _unread_pages(path, password, pdf, numbers, annotations)
        rendered = []
        for number in numbers:
            if annotations:
                _merge_appearances(pdf, number)
            handle = pdf[number - 1]
            try:
                width, height = handle.get_size()  # as shown: /Rotate is applied
                if not (0 < width <= _MAX_SIDE_POINTS and 0 < height <= _MAX_SIDE_POINTS):
                    raise PdfProbeError(
                        f"page {number} is too large to render ({width:.0f} × {height:.0f} pt)"
                    )
                scale = min(dpi / 72, math.sqrt(MAX_PIXELS / (width * height)))
                bitmap = handle.render(scale=scale, draw_annots=annotations, may_draw_forms=False)
                image = bitmap.to_pil().convert("RGB")
                bitmap.close()
            finally:
                handle.close()
            red, green, blue = (channel.tobytes() for channel in image.split())
            gray = red == green == blue
            pixels = red if gray else image.tobytes()
            (folder / f"page-{number}.z").write_bytes(zlib.compress(pixels, 1))
            rendered.append(
                {
                    "number": number,
                    "width": image.width,
                    "height": image.height,
                    "gray": gray,
                    "scale": scale,
                    "points": [width, height],
                }
            )
        return {"page_count": count, "pages": rendered, "unread_pages": unread}
    finally:
        pdf.close()


def _unread_pages(
    path: Path, password: str, pdf: Any, numbers: list[int], annotations: bool
) -> list[int]:
    """The pages among `numbers` with visible content pdf-probe can't read
    (drawn text, handwriting, pictures, what annotations draw): the copy
    passes it on as pixels, unchecked (D-048). Read before any page is
    changed for drawing; without annotations in the copy, theirs don't count."""
    from dataclasses import replace

    from pdf_probe.detectors import DetectionContext
    from pdf_probe.detectors.unread import UnreadDetector
    from pdf_probe.extract.spans import extract_page, open_pdf, with_appearances
    from pdf_probe.model import Document

    pages = [extract_page(pdf, number - 1) for number in numbers]
    if not annotations:
        pages = [replace(page, annotations=()) for page in pages]
    elif any(page.annotations for page in pages):
        copy = open_pdf(path, password)
        try:
            pages = list(with_appearances(pages, copy))
        finally:
            copy.close()
    found = UnreadDetector().detect(Document(pages=tuple(pages)), DetectionContext("fast"))
    return sorted({finding.page for finding in found if finding.page is not None})


def check_unread(answer: Any, rendered: list[RenderedPage]) -> tuple[int, ...]:
    """The pages the child says carry unread content, or PdfProbeError when
    they aren't sorted, distinct pages of the copy."""
    unread = answer.get("unread_pages", []) if isinstance(answer, dict) else None
    numbers = {page.number for page in rendered}
    if (
        not isinstance(unread, list)
        or any(not isinstance(n, int) or isinstance(n, bool) or n not in numbers for n in unread)
        or unread != sorted(set(unread))
    ):
        raise PdfProbeError(
            "the analysis sent back an inconsistent result (unread pages outside the copy)"
        )
    return tuple(unread)


def _merge_appearances(pdf: Any, number: int) -> None:
    """Merge page `number`'s annotation appearances into its content, in
    memory only, as a viewer shows them. pdfium draws form widgets (filled
    values, ticked boxes) only in a form environment, which is never
    started (D-040); merged into the page, they're drawn like any content.
    Annotations without an appearance stay annotations, drawn as before."""
    import pypdfium2.raw as pdfium_c

    handle = pdf[number - 1]
    try:
        pdfium_c.FPDFPage_Flatten(handle.raw, pdfium_c.FLAT_NORMALDISPLAY)
    finally:
        handle.close()


# ------------------------------------------------------- in the parent


def check_answer(
    answer: Any, *, pages: str | None, dpi: int, max_pages: int
) -> tuple[int, list[RenderedPage]]:
    """The child's answer as rendered pages, or PdfProbeError if it contradicts
    the request: other pages than asked for, more pixels than allowed, a
    resolution above the one asked for."""

    def bad(reason: str) -> PdfProbeError:
        return PdfProbeError(f"the analysis sent back an inconsistent result ({reason})")

    if not isinstance(answer, dict) or not isinstance(answer.get("pages"), list):
        raise bad("not a list of pages")
    count = answer.get("page_count")
    if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= max_pages:
        raise bad("an impossible page count")
    rendered = []
    for item in answer["pages"]:
        try:
            page = RenderedPage(
                number=_whole(item["number"]),
                width=_whole(item["width"]),
                height=_whole(item["height"]),
                gray=item["gray"] is True,
                scale=float(item["scale"]),
                points=(float(item["points"][0]), float(item["points"][1])),
            )
        except (KeyError, TypeError, ValueError):
            raise bad("a malformed page") from None
        if not (0 < page.scale <= dpi / 72 + 1e-9) or page.width * page.height > MAX_PIXELS:
            raise bad(f"page {page.number} is larger than asked for")
        width, height = page.points
        if not (0 < width <= _MAX_SIDE_POINTS and 0 < height <= _MAX_SIDE_POINTS):
            raise bad(f"page {page.number} has an impossible size")
        if abs(page.width - width * page.scale) > 2 or abs(page.height - height * page.scale) > 2:
            raise bad(f"page {page.number}'s image doesn't fit its size")
        rendered.append(page)
    if [page.number for page in rendered] != selected(pages, count):
        raise bad("other pages than were asked for")
    return count, rendered


def _whole(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(value)
    return value


def pixels(folder: Path, page: RenderedPage) -> bytes:
    """The page's pixels from the child's file, checked to be exactly its size."""
    expected = page.size
    path = folder / f"page-{page.number}.z"
    try:
        with path.open("rb") as handle:
            # zlib never expands data by more than a few bytes per 16 KiB block.
            data = handle.read(expected + expected // 1000 + 1024)
            if handle.read(1):
                raise PdfProbeError(f"the analysis sent back too much data for page {page.number}")
    except FileNotFoundError:
        raise PdfProbeError(f"the analysis sent back no image of page {page.number}") from None
    decompressor = zlib.decompressobj()
    try:
        raw = decompressor.decompress(data, expected + 1)
    except zlib.error:
        raw = b""
    if len(raw) != expected or not decompressor.eof or decompressor.unused_data:
        raise PdfProbeError(f"the analysis sent back a malformed image of page {page.number}")
    return raw


def write_pdf(
    stream: IO[bytes], pages: Sequence[RenderedPage], images: Iterable[bytes], producer: str
) -> None:
    """An image-only PDF: one page per rendered page, each showing its pixels
    at the original page size. `images` yields each page's raw pixels in turn."""
    writer = _Writer(stream)
    writer.write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    kids = " ".join(f"{_page_object(index)} 0 R" for index in range(len(pages)))
    writer.object(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    writer.object(2, f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    writer.object(3, b"<< /Producer " + _string(producer) + b" >>")
    for index, (page, raw) in enumerate(zip(pages, images, strict=True)):
        number = _page_object(index)
        width, height = (_number(value) for value in page.points)
        writer.object(
            number,
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
                f"/Resources << /XObject << /Page {number + 2} 0 R >> >> "
                f"/Contents {number + 1} 0 R >>"
            ).encode(),
        )
        writer.stream(number + 1, b"", f"q {width} 0 0 {height} 0 0 cm /Page Do Q".encode())
        coding, data = _encoded(page, raw)
        writer.stream(
            number + 2,
            (
                f"/Type /XObject /Subtype /Image /Width {page.width} /Height {page.height} "
                f"/ColorSpace /{'DeviceGray' if page.gray else 'DeviceRGB'} "
                f"/BitsPerComponent 8 {coding}"
            ).encode(),
            data,
        )
    writer.finish(size=_page_object(len(pages)))


def _page_object(index: int) -> int:
    return 4 + 3 * index


def _encoded(page: RenderedPage, raw: bytes) -> tuple[str, bytes]:
    """The image stream's filter entries and data for the page's pixels.

    Lossless by default: the pixels PNG-filtered and deflated, as Pillow's
    PNG encoder writes them, which is exactly what a PDF image stream with
    PNG predictors holds. A page that is mostly photograph or scan
    compresses far better as JPEG; it is used when it is under
    `JPEG_SHARE` of the lossless size, which text pages never are."""
    from PIL import Image

    image = Image.frombytes("L" if page.gray else "RGB", (page.width, page.height), raw)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=6)
    lossless = b"".join(_chunks(buffer.getvalue(), b"IDAT"))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    if len(buffer.getvalue()) < JPEG_SHARE * len(lossless):
        return "/Filter /DCTDecode", buffer.getvalue()
    colors = 1 if page.gray else 3
    return (
        "/Filter /FlateDecode /DecodeParms << /Predictor 15 "
        f"/Colors {colors} /BitsPerComponent 8 /Columns {page.width} >>",
        lossless,
    )


def _chunks(png: bytes, kind: bytes) -> Iterator[bytes]:
    position = 8
    while position < len(png):
        length = int.from_bytes(png[position : position + 4], "big")
        if png[position + 4 : position + 8] == kind:
            yield png[position + 8 : position + 8 + length]
        position += 12 + length


def _number(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def _string(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return b"(" + escaped.encode("ascii", "replace") + b")"


class _Writer:
    def __init__(self, stream: IO[bytes]) -> None:
        self._stream = stream
        self._offset = 0
        self._offsets: dict[int, int] = {}

    def write(self, data: bytes) -> None:
        self._stream.write(data)
        self._offset += len(data)

    def object(self, number: int, body: bytes) -> None:
        self._offsets[number] = self._offset
        self.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")

    def stream(self, number: int, entries: bytes, data: bytes) -> None:
        head = b"<< " + entries + (b" " if entries else b"") + f"/Length {len(data)} >>".encode()
        self.object(number, head + b"\nstream\n" + data + b"\nendstream")

    def finish(self, size: int) -> None:
        start = self._offset
        lines = [f"xref\n0 {size}\n0000000000 65535 f \n"]
        lines += [f"{self._offsets[number]:010d} 00000 n \n" for number in range(1, size)]
        self.write("".join(lines).encode())
        self.write(
            f"trailer\n<< /Size {size} /Root 1 0 R /Info 3 0 R >>\n"
            f"startxref\n{start}\n%%EOF\n".encode()
        )
