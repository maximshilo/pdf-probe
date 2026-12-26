"""Hostile structures the fuzzer found (P004-T017, scripts/fuzz.py): each
fails closed or becomes an analysis gap, never an unexpected exception or
a hang."""

from __future__ import annotations

import time

import pypdfium2 as pdfium
import pytest
from pypdf.errors import LimitReachedError, PdfReadError

from pdf_probe.detectors.visibility import _ObjectIndex
from pdf_probe.errors import PdfProbeError
from pdf_probe.extract import fonts
from pdf_probe.extract.document import _with_pypdf_text
from pdf_probe.extract.spans import extract_page
from pdf_probe.model import BBox, Page, PageObject, Span

pytestmark = pytest.mark.unit


class _Raises:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def __getitem__(self, index: int) -> object:
        raise self._exc

    def __len__(self) -> int:
        raise self._exc

    def __iter__(self):  # type: ignore[no-untyped-def]
        raise self._exc


def test_a_page_pdfium_cant_load_is_a_one_line_error() -> None:
    with pytest.raises(PdfProbeError, match="pdfium couldn't load page 3"):
        extract_page(_Raises(pdfium.PdfiumError("Failed to load page.")), 2)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "exc", [LimitReachedError("Detected loop"), PdfReadError("Cannot find Root object in pdf")]
)
def test_a_page_tree_pypdf_cant_read_is_a_gap(exc: Exception) -> None:
    class Reader:
        pages = _Raises(exc)

    page = Page(1, BBox(0, 0, 612, 792), BBox(0, 0, 612, 792), 0, (), ())
    pages, gaps = _with_pypdf_text((page,), Reader())  # type: ignore[arg-type]
    assert pages == (page,)
    assert [gap.step for gap in gaps] == ["pypdf_text"]
    checks, font_gaps = fonts.check_fonts(Reader())  # type: ignore[arg-type]
    assert checks == [] and [gap.step for gap in font_gaps] == ["fonts"]


def test_an_enormous_object_doesnt_stall_the_occlusion_index() -> None:
    huge = PageObject("path", BBox(-1e11, -1e11, 1e11, 1e11), 5, None, True)
    index = _ObjectIndex([huge], BBox(-612, -792, 1224, 1584))
    span = Span(
        "p1-s0000",
        1,
        "covered",
        BBox(72, 700, 140, 710),
        "F",
        10,
        10,
        1,
        0,
        None,
        None,
        None,
        (),
        1,
    )
    start = time.perf_counter()
    assert index.cover(span, 0.9) is huge
    unbounded = _ObjectIndex([huge])
    assert unbounded.cover(span, 0.9) is huge
    assert time.perf_counter() - start < 1.0


@pytest.mark.integration
@pytest.mark.parametrize(
    "operators",
    [
        "BT /F1 1e300 Tf 72 700 Td (An overflowing size) Tj ET",
        "BT /F1 11 Tf 1e300 0 0 1e300 72 700 Tm (An overflowing matrix) Tj ET",
        "BT /F1 11 Tf 0 0 0 0 72 700 Tm (A degenerate matrix) Tj ET",
    ],
)
def test_overflowing_geometry_is_finite_and_never_visible(tmp_path, operators: str) -> None:  # type: ignore[no-untyped-def]
    import math

    from pdf_probe import inspect, scan
    from tests.pdfs import text, write_pdf

    path = write_pdf(
        tmp_path / "overflow.pdf", lambda b, p: p.add(text("An ordinary line.", y=600), operators)
    )
    for span in inspect(path, isolate=False).spans():
        box = span.bbox
        values = (
            box.x0,
            box.y0,
            box.x1,
            box.y1,
            span.size,
            span.effective_size,
            span.horizontal_scale,
        )
        assert all(math.isfinite(value) for value in values)
    result = scan(path, isolate=False, content=True)
    assert not [gap for gap in result.gaps if gap.step.startswith("detector.")], result.gaps
    assert "overflowing" not in (result.content or "") or "An ordinary line." in result.content


@pytest.mark.integration
def test_a_page_larger_than_pdf_allows_isnt_rendered(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import time

    from pypdf.generic import ArrayObject, FloatObject, NameObject

    from pdf_probe import scan
    from tests.pdfs import text, write_pdf

    path = write_pdf(tmp_path / "tall.pdf", lambda b, p: p.add(text("A very tall page.")))
    data = path.read_bytes().replace(
        b"/MediaBox [ 0 0 612 792 ]", b"/MediaBox [ 0 0 612 99999999999 ]"
    )
    if data == path.read_bytes():  # the writer's spacing differs: patch through pypdf instead
        import pypdf

        writer = pypdf.PdfWriter(clone_from=str(path))
        writer.pages[0][NameObject("/MediaBox")] = ArrayObject(
            [FloatObject(0), FloatObject(0), FloatObject(612), FloatObject(99999999999)]
        )
        writer.write(str(path))
    else:
        path.write_bytes(data)
    start = time.perf_counter()
    result = scan(path, isolate=False)
    assert time.perf_counter() - start < 10
    assert any("larger than a PDF page can be" in gap.reason for gap in result.gaps)
