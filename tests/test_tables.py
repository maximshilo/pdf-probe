"""Tables: ruled grids and aligned columns, and what isn't a table (D-028)."""

from __future__ import annotations

from itertools import count
from pathlib import Path

import pytest

from pdf_probe import scan
from pdf_probe.layout.lines import Line
from pdf_probe.layout.tables import find_tables
from pdf_probe.model import BBox, PageObject, Span
from tests.markdown_structure import parse, plain_text
from tests.pdfs import write_pdf

_ids = count()


def _fragment(text: str, x0: float, y: float, size: float = 10) -> Line:
    index = next(_ids)
    box = BBox(x0, y - 2, x0 + len(text) * size * 0.5, y + 8)
    span = Span(
        f"p1-s{index:05d}",
        1,
        text,
        box,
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
    )
    return Line((span,), box, text, y, size)


def _rule(x0: float, y0: float, x1: float, y1: float) -> PageObject:
    return PageObject("path", BBox(x0, y0, x1, y1), 0, None, False)


def _grid_rows(rows: list[list[str]], xs: list[float], top: float, step: float = 20) -> list[Line]:
    return [
        _fragment(cell, x, top - (r + 0.6) * step)
        for r, row in enumerate(rows)
        for cell, x in zip(row, xs, strict=True)
    ]


ROWS = [
    ["Structure", "Span", "Priority"],
    ["Eastern viaduct", "Long", "High"],
    ["Mill bridge", "Short", "Low"],
]


@pytest.mark.unit
def test_a_full_grid_is_a_ruled_table() -> None:
    xs = [76.0, 236.0, 336.0]
    fragments = _grid_rows(ROWS, xs, 700)
    rules = [_rule(72, 700 - i * 20 - 0.5, 420, 700 - i * 20 + 0.5) for i in range(4)]
    rules += [_rule(x - 0.5, 640, x + 0.5, 700) for x in (72, 232, 332, 420)]
    tables, rest = find_tables(fragments, rules, 10)
    assert [t.kind for t in tables] == ["ruled"] and rest == []
    assert tables[0].rows == tuple(tuple(row) for row in ROWS)


@pytest.mark.unit
def test_three_rules_and_text_gaps_make_a_paper_table() -> None:
    xs = [76.0, 236.0, 336.0]
    fragments = _grid_rows(ROWS, xs, 700)
    rules = [_rule(72, y - 0.4, 420, y + 0.4) for y in (700, 680, 640)]
    [table], _ = find_tables(fragments, rules, 10)
    assert table.rows[1] == ("Eastern viaduct", "Long", "High")


@pytest.mark.unit
def test_aligned_numbers_are_a_whitespace_table() -> None:
    rows = [
        ["Structure", "Inspected", "Cost"],
        ["Viaduct", "23", "607,000"],
        ["Underpass", "15", "104,000"],
        ["Arch", "17", "710,000"],
    ]
    [table], rest = find_tables(_grid_rows(rows, [76, 236, 336], 700, 16), [], 10)
    assert table.kind == "whitespace" and rest == []
    assert table.rows[3] == ("Arch", "17", "710,000")


@pytest.mark.unit
@pytest.mark.parametrize(
    "rows",
    [
        # a form: labels ending in a colon
        [["Applicant:", "Alex Morgan"], ["Department:", "Transport"], ["Status:", "Under review"]],
        # two columns of text without numbers
        [["Alpha item", "Beta item"], ["Gamma item", "Delta item"], ["Epsilon item", "Zeta item"]],
        # prose in three columns: lines continue sentences
        [
            ["The survey", "and the report", "were published"],
            ["after a long", "consultation with", "residents and"],
            ["the council", "agreed to", "review it"],
        ],
        # side-by-side lists
        [["→", "First point"], ["→", "Second point"], ["→", "Third point"]],
    ],
)
def test_aligned_text_that_isnt_a_table(rows: list[list[str]]) -> None:
    xs = [76.0, 236.0, 336.0][: len(rows[0])]
    tables, rest = find_tables(_grid_rows(rows, xs, 700, 16), [], 10)
    assert tables == [] and len(rest) == sum(len(row) for row in rows)


@pytest.mark.e2e
def test_tables_render_with_escaped_cells(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        cells = [
            ["Name", "Value", "Note"],
            ["a | b", "12", "---"],
            ["<b>x</b>", "13", "# y"],
            ["c", "14", "z"],
        ]
        for r, row in enumerate(cells):
            for c, cell in enumerate(row):
                page.add(f"BT /F1 10 Tf {76 + c * 120} {686 - r * 20} Td ({cell}) Tj ET")
        for i in range(5):
            page.add(f"0.6 w 72 {700 - i * 20} m 432 {700 - i * 20} l S")
        for x in (72, 192, 312, 432):
            page.add(f"0.6 w {x} 620 m {x} 700 l S")

    result = scan(write_pdf(tmp_path / "t.pdf", draw), content=True, isolate=False)
    assert result.content is not None
    tokens = parse(result.content)
    cells = [
        plain_text(tokens[i + 1]) for i, t in enumerate(tokens) if t.type in ("th_open", "td_open")
    ]
    assert cells[3:9] == ["a | b", "12", "---", "<b>x</b>", "13", "# y"]
    children = {child.type for t in tokens for child in t.children or []}
    assert not children & {"html_inline", "link_open", "image"}


@pytest.mark.e2e
def test_rows_drawn_as_one_text_object_become_table_rows(tmp_path: Path) -> None:
    rows = [("Structure", "Inspected", "Cost"), ("Viaduct", "23", "607,000")]
    rows += [("Underpass", "15", "104,000"), ("Arch", "17", "710,000")]

    def draw(builder, page):  # type: ignore[no-untyped-def]
        for index, (a, b, c) in enumerate(rows):
            y = 700 - index * 16
            gap_a = -(150 - len(a) * 5.5) * 100
            gap_b = -(110 - len(b) * 5.5) * 100
            page.add(f"BT /F1 10 Tf 72 {y} Td [({a}) {gap_a:.0f} ({b}) {gap_b:.0f} ({c})] TJ ET")

    result = scan(write_pdf(tmp_path / "rows.pdf", draw), content=True, isolate=False)
    assert result.content is not None
    assert "| Structure | Inspected | Cost |" in result.content
    assert "| Arch | 17 | 710,000 |" in result.content


def _booktabs(rows: list[list[str]], *, size: float = 7.5, divided: bool = False):  # type: ignore[no-untyped-def]
    """A paper table: rules above, under the header and at the bottom, the
    body in a smaller font than the page's 10 pt text, rows 1.25 apart."""
    xs = [72.0, 232.0, 322.0, 412.0]
    leading = size * 1.25
    top = 600.0
    lines = []
    for r, row in enumerate(rows):
        y = top - (r + 1) * leading - (size * 0.6 if r else 0)
        lines += [_fragment(cell, x, y, size) for cell, x in zip(row, xs, strict=True)]
    mid = top - leading - size * 0.5
    bottom = top - (len(rows) + 1) * leading - size
    rules = [_rule(72, top, 500, top + 0.5), _rule(72, bottom, 500, bottom + 0.5)]
    if divided:
        rules += [_rule(72, mid, 300, mid + 0.5), _rule(308, mid, 500, mid + 0.5)]
        rules.append(_rule(304, bottom, 304.5, top))
    else:
        rules.append(_rule(72, mid, 500, mid + 0.5))
    return lines, rules


BODY = [["Structure", "Inspected", "Defects", "Cost"]] + [
    [name, str(10 + n), str(n), f"{100 + n},000"]
    for n, name in enumerate(
        [
            "Canal arch",
            "Station crossing",
            "Market underpass",
            "River lane",
            "Eastern viaduct",
            "Mill footbridge",
            "Town bridge",
            "Old ford",
        ]
    )
]


@pytest.mark.unit
@pytest.mark.parametrize("divided", [False, True])
def test_a_long_booktabs_table_in_small_print(divided: bool) -> None:
    # The bottom rule is far below the header rule (more than six text sizes),
    # the rows are closer than the page's text, and in one variant a vertical
    # rule breaks the header rule between two column groups.
    lines, rules = _booktabs(BODY, divided=divided)
    tables, rest = find_tables(lines, rules, 10.0)
    assert len(tables) == 1 and rest == []
    assert tables[0].rows == tuple(tuple(row) for row in BODY)


@pytest.mark.unit
def test_rules_around_a_chart_dont_make_a_table() -> None:
    # A figure framed by rules, its axis labels in columns beside a caption:
    # the plotted series (a large path) says it is a drawing.
    lines, rules = _booktabs(BODY)
    series = PageObject("path", BBox(120, 520, 480, 590), 0, None, False)
    tables, _ = find_tables(lines, rules[:2] + [series], 10.0)
    assert tables == [] or all(t.kind != "ruled" for t in tables)


@pytest.mark.unit
def test_prose_beside_axis_labels_isnt_a_whitespace_table() -> None:
    rows = [
        ["7", "14", "the upper end of its historical distribution"],
        ["6", "12", "(figure 3.3). Implied stock price volatility for"],
        ["5", "10", "the index, captured by the measure, rebounded"],
    ]
    lines = _grid_rows(rows, [72, 100, 160], 600)
    assert find_tables(lines, [], 10.0)[0] == []


@pytest.mark.integration
@pytest.mark.parametrize(
    "doc_id",
    [
        "layout-kerned-tables-01",  # rows drawn one TJ each: cells from pieces
        "layout-kerned-tables-02",  # a narrow first column under its header word
        "layout-kerned-tables-04",  # cells wrapping with a line-end hyphen
        "layout-kerned-tables-06",  # a row split across text objects
        "layout-tables-04",  # a prose line just above a table stays prose
    ],
)
def test_layout_tables_read_as_tables(tmp_path: Path, doc_id: str) -> None:
    import random

    from bench import quality
    from bench.generate import layout
    from bench.generate.pdf import PdfBuilder
    from pdf_probe import scan

    recipe = doc_id.rsplit("-", 1)[0].removeprefix("layout-")
    number = int(doc_id.rsplit("-", 1)[1])
    draft = layout.Draft(doc_id, PdfBuilder(doc_id))
    layout.RECIPES[recipe](draft, random.Random(f"1234-{recipe}-{number}"), layout.load_text())
    path = tmp_path / f"{doc_id}.pdf"
    path.write_bytes(draft.builder.to_bytes())
    parsed = quality.parse(scan(path, isolate=False, content=True, profile="fast").content or "")
    failed = [
        c
        for c in draft.checks
        if c.type in ("table", "not_table") and not quality.evaluate(c, parsed)
    ]
    assert not failed, failed[:3]


@pytest.mark.integration
def test_a_kerned_row_is_split_even_when_probes_fall_in_its_gaps(tmp_path: Path) -> None:
    from bench.generate.layout import Sheet, _kerned_row
    from bench.generate.pdf import PdfBuilder
    from pdf_probe.extract.document import load

    builder = PdfBuilder("row")
    sheet = Sheet(builder)
    # The 2%, 10%, 30% and 50% points of this row all fall between cells.
    _kerned_row(
        sheet,
        ["1", "BarGPT-1", "LLM", "2022", "0.0200", "2"],
        [72, 150, 240, 345, 430, 525],
        700,
        9.6,
    )
    path = tmp_path / "row.pdf"
    path.write_bytes(builder.to_bytes())
    document, _ = load(path)
    (span,) = document.pages[0].spans
    assert [piece.text for piece in span.pieces] == ["1", "BarGPT-1", "LLM", "2022", "0.0200", "2"]
