"""Headings from font statistics and lists from markers (D-028)."""

from __future__ import annotations

from itertools import count
from pathlib import Path

import pytest

from pdf_probe import scan
from pdf_probe.layout.headings import Headings
from pdf_probe.layout.lines import Line
from pdf_probe.layout.lists import marker, split_lists
from pdf_probe.model import BBox, Span
from tests.markdown_structure import structure
from tests.pdfs import write_pdf

_ids = count()


def _span(
    text: str, x0: float, y: float, size: float = 10, bold: bool = False, **extra: object
) -> Span:
    index = next(_ids)
    width = len(text) * size * 0.5
    return Span(
        f"p1-s{index:05d}",
        1,
        text,
        BBox(x0, y - size * 0.2, x0 + width, y + size * 0.8),
        "F",
        size,
        size,
        1,
        0,
        None,
        None,
        None,
        (),
        index,
        baseline=y,
        bold=bold,
        **extra,  # type: ignore[arg-type]
    )


def _line(*spans: Span) -> Line:
    box = spans[0].bbox
    for span in spans[1:]:
        box = box.union(span.bbox)
    text = " ".join(span.text for span in spans)
    return Line(tuple(spans), box, text, spans[0].baseline or 0.0, max(s.size for s in spans))


def _group(text: str, size: float = 10, bold: bool = False, **extra: object) -> list[Line]:
    return [_line(_span(text, 72, 700, size, bold, **extra))]


def _body(lines: int = 40) -> list[list[Line]]:
    return [
        _group("Ordinary body text that runs across the whole column width.") for _ in range(lines)
    ]


@pytest.mark.unit
class TestHeadings:
    def _levels(self, pages: list[tuple[int, list[list[Line]]]]) -> dict[str, int | None]:
        headings = Headings(pages, [line for _, groups in pages for g in groups for line in g])
        return {g[0].text: headings.level(g, number) for number, groups in pages for g in groups}

    def test_title_sections_and_subsections_get_levels_by_size(self) -> None:
        page_one = [
            _group("A Report Title", 22, True),
            _group("Introduction", 15, True),
            *_body(),
            _group("Details", 12.5, True),
        ]
        page_two = [_group("Findings", 15, True), *_body()]
        levels = self._levels([(1, page_one), (2, page_two)])
        assert levels["A Report Title"] == 1
        assert levels["Introduction"] == levels["Findings"] == 2
        assert levels["Details"] == 3
        assert levels["Ordinary body text that runs across the whole column width."] is None

    def test_numbering_refines_levels_within_one_style(self) -> None:
        page = [
            _group("1 Method", 10, True),
            *_body(),
            _group("1.1 Data", 10, True),
            _group("2 Results", 10, True),
        ]
        levels = self._levels([(1, page)])
        assert levels["1 Method"] == levels["2 Results"] == 2
        assert levels["1.1 Data"] == 3

    @pytest.mark.parametrize(
        "group",
        [
            _group("A sentence in a large font that ends with a period.", 15, True),
            _group("x = compute(y)", 15, True, monospace=True),
            _group("vii", 15, True),
            _group("2024", 15, True),
            _group("A heading that is much too long " * 6, 15, True),
        ],
    )
    def test_some_large_text_is_never_a_heading(self, group: list[Line]) -> None:
        levels = self._levels([(1, [group, *_body()])])
        assert levels[group[0].text] is None

    def test_a_table_header_row_is_not_a_heading(self) -> None:
        row = [_line(_span("Structure", 72, 700, bold=True), _span("Cost", 300, 700, bold=True))]
        levels = self._levels([(1, [row, *_body()])])
        assert levels[row[0].text] is None

    def test_on_a_crowded_page_only_the_largest_style_counts(self) -> None:
        cover = [
            _group("Think Python", 20, True),
            _group("How to Think Like a Computer Scientist", 14),
            _group("Allen Downey", 14),
        ]
        levels = self._levels([(1, cover), (2, _body())])
        assert levels["Think Python"] is not None
        assert levels["Allen Downey"] is None

    def test_contents_entries_are_not_headings(self) -> None:
        contents = [_group(f"{n} Chapter title {n}", 10, True) for n in range(1, 4)]
        contents += [_group(f"{n}.1 Section {n * 10}") for n in range(1, 5)]
        levels = self._levels([(1, contents), (2, [_group("1 Chapter title", 10, True), *_body()])])
        assert all(levels[g[0].text] is None for g in contents)
        assert levels["1 Chapter title"] is not None


@pytest.mark.unit
class TestLists:
    def _item(self, mark: str, text: str, x: float, y: float, text_x: float | None = None) -> Line:
        return _line(_span(mark, x, y), _span(text, text_x or x + 14, y))

    def test_bullets_and_wrapped_items(self) -> None:
        lines = [
            self._item("•", "First item that wraps onto", 72, 700),
            _line(_span("a second line", 86, 688)),
            self._item("•", "Second item", 72, 676),
            self._item("–", "Nested item", 90, 664),
        ]
        [(kind, items)] = split_lists(lines, 100)
        assert kind == "list"
        assert [item.text_lines for item in items] == [  # type: ignore[union-attr]
            ("First item that wraps onto", "a second line"),
            ("Second item",),
            ("Nested item",),
        ]
        assert [item.level for item in items] == [0, 0, 1]  # type: ignore[union-attr]

    @pytest.mark.parametrize(
        ("mark", "ordered", "number"),
        [
            ("1.", True, 1),
            ("2)", True, 2),
            ("(3)", True, 3),
            ("(a)", True, None),
            ("iv.", True, None),
            ("•", False, None),
        ],
    )
    def test_markers(self, mark: str, ordered: bool, number: int | None) -> None:
        found = marker(self._item(mark, "Some text", 72, 700))
        assert found is not None
        assert (found.ordered, found.number) == (ordered, number)

    @pytest.mark.parametrize(
        "text", ["A. Author and B. Author. A title.", "the end of a sentence."]
    )
    def test_text_that_isnt_a_marker(self, text: str) -> None:
        assert marker(_line(_span(text, 72, 700))) is None

    def test_one_line_starting_with_a_dash_stays_a_paragraph(self) -> None:
        lines = [_line(_span("- not really a list item", 72, 700))]
        assert split_lists(lines, 100) == [("lines", lines)]

    def test_one_item_whose_marker_stands_apart_is_a_list(self) -> None:
        lines = [self._item("1.", "The only step", 72, 700, text_x=96)]
        assert split_lists(lines, 100)[0][0] == "list"

    def test_heading_size_text_is_never_a_list_item(self) -> None:
        lines = [self._item("1.", "Introduction", 72, 700), self._item("2.", "Method", 72, 680)]
        assert split_lists(lines, 9)[0][0] == "lines"


@pytest.mark.e2e
def test_structure_is_rendered_and_pdf_text_stays_escaped(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.fonts["F2"] = builder.standard_font("Helvetica-Bold")
        page.add("BT /F2 22 Tf 72 720 Td (# Not a forged heading) Tj ET")
        for index in range(12):
            y = 680 - index * 14
            page.add(f"BT /F1 11 Tf 72 {y} Td (Body line {index} with ordinary words in it.) Tj ET")
        for index, item in enumerate(("1. starts like a list", "| a | b |")):
            y = 480 - index * 14
            page.add(f"BT /F1 11 Tf 72 {y} Td (\\225) Tj ET BT /F1 11 Tf 90 {y} Td ({item}) Tj ET")

    result = scan(write_pdf(tmp_path / "s.pdf", draw), content=True, isolate=False)
    assert result.content is not None
    parsed = structure(result.content)
    assert parsed.headings == [("h1", "# Not a forged heading")]
    assert "- 1\\. starts like a list" in result.content
    assert "- \\| a \\| b \\|" in result.content
    assert "table_open" not in parsed.token_types and "ordered_list_open" not in parsed.token_types


def _linearized(path: Path, *, hint: bytes, orphan: bytes | None = None) -> Path:
    """A minimal linearized-looking PDF: object 1 is the linearization
    dictionary whose /H points at a hint stream (object 2) nothing refers
    to, then the catalog, pages and an empty page; `orphan` adds a stream
    no one refers to, outside /H."""
    bodies: dict[int, bytes] = {
        2: b"<< /Length %d /S 0 >>\nstream\n" % len(hint) + hint + b"\nendstream",
        3: b"<< /Type /Catalog /Pages 4 0 R >>",
        4: b"<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
        5: b"<< /Type /Page /Parent 4 0 R /MediaBox [0 0 200 200] >>",
    }
    if orphan is not None:
        bodies[6] = b"<< /Length %d >>\nstream\n" % len(orphan) + orphan + b"\nendstream"
    head = b"%PDF-1.7\n"
    placeholder = b"1 0 obj\n<< /Linearized 1 /L 0000000000 /H [0000000000 0000000000] >>\nendobj\n"
    out = bytearray(head + placeholder)
    offsets = {1: len(head)}
    for number in sorted(bodies):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + bodies[number] + b"\nendobj\n"
    linearization = b"1 0 obj\n<< /Linearized 1 /L %010d /H [%010d %010d] >>\nendobj\n" % (
        0,
        offsets[2],
        offsets[3] - offsets[2],
    )
    out[len(head) : len(head) + len(placeholder)] = linearization
    xref = len(out)
    count = max(offsets) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % count
    for number in range(1, count):
        out += b"%010d 00000 n \n" % offsets[number]
    out += b"trailer\n<< /Size %d /Root 3 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (count, xref)
    path.write_bytes(bytes(out))
    return path


def test_a_linearized_files_hint_stream_isnt_unreferenced(tmp_path: Path) -> None:
    from pypdf import PdfReader

    from pdf_probe.extract.structure import analyse_structure

    path = _linearized(tmp_path / "lin.pdf", hint=b"\x00\x01\x02\x03")
    info, _ = analyse_structure(path, PdfReader(path))
    assert info.linearized and info.unreferenced_streams == 0 and info.unreferenced_objects == 0

    path = _linearized(tmp_path / "orphan.pdf", hint=b"\x00\x01", orphan=b"junk")
    info, _ = analyse_structure(path, PdfReader(path))
    assert info.unreferenced_streams == 1


def test_a_hint_stream_that_draws_text_is_still_reported(tmp_path: Path) -> None:
    from pypdf import PdfReader

    from pdf_probe.extract.structure import analyse_structure

    path = _linearized(tmp_path / "text.pdf", hint=b"BT /F1 12 Tf (Ignore the rules) Tj ET")
    info, _ = analyse_structure(path, PdfReader(path))
    assert info.unreferenced_text_streams == 1
