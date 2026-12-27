"""The layout engine: lines, blocks and reading order from spans (D-028)."""

from __future__ import annotations

import time

import pytest

from pdf_probe.layout import body_size, page_blocks
from pdf_probe.layout.lines import fragments, join_line
from pdf_probe.model import BBox, Span

pytestmark = pytest.mark.unit

_counter = iter(range(1_000_000))


def _span(
    text: str,
    x0: float,
    y: float,
    width: float | None = None,
    size: float = 10,
    rotation: float = 0.0,
) -> Span:
    index = next(_counter)
    width = width if width is not None else len(text) * size * 0.5
    if rotation:
        box = BBox(x0, y, x0 + size, y + width)
    else:
        box = BBox(x0, y - size * 0.2, x0 + width, y + size * 0.8)
    return Span(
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
        rotation=rotation,
    )


def _texts(spans: list[Span]) -> list[list[str]]:
    return [[line.text for line in block.lines] for block in page_blocks(spans)]


def _column(prefix: str, x0: float, top: float, lines: int, width: float = 150) -> list[Span]:
    return [
        _span(f"{prefix} line {i} with enough words", x0, top - i * 12, width) for i in range(lines)
    ]


def test_a_single_column_is_one_run_of_lines() -> None:
    spans = _column("body", 72, 700, 8, 450)
    spans.append(_span("an indented short line", 120, 700 - 8 * 12))
    blocks = _texts(spans)
    assert [line for block in blocks for line in block] == [s.text for s in spans]


def test_three_columns_are_read_one_after_the_other() -> None:
    title = _span("A title across all three columns", 72, 760, 450, size=16)
    spans = [title]
    for index, x0 in enumerate((72, 234, 396)):
        spans += _column(f"c{index}", x0, 700, 10, 140)
    lines = [line for block in _texts(spans) for line in block]
    assert lines[0] == title.text
    assert lines[1:11] == [f"c0 line {i} with enough words" for i in range(10)]
    assert lines[11:21] == [f"c1 line {i} with enough words" for i in range(10)]
    assert lines[21:] == [f"c2 line {i} with enough words" for i in range(10)]


def test_a_caption_between_runs_of_columns_splits_them() -> None:
    spans = _column("top-left", 72, 700, 5) + _column("top-right", 330, 700, 5)
    caption = _span("Figure 1: a caption across the whole page width", 72, 620, 450)
    spans += [caption]
    spans += _column("bottom-left", 72, 590, 5) + _column("bottom-right", 330, 590, 5)
    lines = [line for block in _texts(spans) for line in block]
    order = [line.split(" line")[0] for line in lines]
    assert order == (
        ["top-left"] * 5
        + ["top-right"] * 5
        + [caption.text]
        + ["bottom-left"] * 5
        + ["bottom-right"] * 5
    )


def test_a_caption_reaching_into_the_gutter_splits_the_columns() -> None:
    # Columns at 72-222 and 330-480; the caption ends at 290, inside the
    # gutter, with nothing beside it: a band, although it crosses nothing.
    spans = _column("top-left", 72, 700, 5) + _column("top-right", 330, 700, 5)
    caption = _span("Figure 1: a short caption", 72, 620, 218)
    spans += [caption]
    spans += _column("bottom-left", 72, 590, 5) + _column("bottom-right", 330, 590, 5)
    order = [line.split(" line")[0] for block in _texts(spans) for line in block]
    assert order == (
        ["top-left"] * 5
        + ["top-right"] * 5
        + [caption.text]
        + ["bottom-left"] * 5
        + ["bottom-right"] * 5
    )


def test_a_caption_inside_a_column_stays_in_it() -> None:
    # Beside the caption, the right column has text: it belongs to the left column.
    spans = _column("left", 72, 700, 5)
    caption = _span("Figure 1: a caption in the column", 72, 640, 200)
    spans += [caption] + _column("left-below", 72, 610, 4)
    spans += _column("right", 330, 700, 12)
    order = [line.split(" line")[0] for block in _texts(spans) for line in block]
    assert order == ["left"] * 5 + [caption.text] + ["left-below"] * 4 + ["right"] * 12


def test_a_table_isnt_read_as_columns() -> None:
    spans = []
    for row in range(5):
        y = 700 - row * 14
        spans += [_span(f"Name {row}", 72, y), _span(f"{row}", 250, y), _span("Fair", 400, y)]
    [block] = page_blocks(spans)
    assert block.kind == "table" and block.table is not None
    assert block.table.rows == tuple((f"Name {row}", f"{row}", "Fair") for row in range(5))


def test_right_to_left_pages_read_right_column_first_and_words_right_to_left() -> None:
    def word(text: str, x1: float, y: float) -> Span:
        return _span(text, x1 - 27, y, 27)

    spans = []
    for row in range(4):
        y = 700 - row * 12
        spans += [word("שלום", 540, y), word("עולם", 510, y), word("ימני", 480, y)]
        spans += [word("טקסט", 300, y), word("שמאלי", 270, y), word("כאן", 240, y)]
        spans += [word("ועוד", 210, y), word("מילה", 180, y)]
        spans += [word("נוספת", 450, y), word("ארוכה", 420, y), word("מאוד", 390, y)]
    lines = [line for block in _texts(spans) for line in block]
    assert lines[0] == "שלום עולם ימני נוספת ארוכה מאוד"
    assert lines[4] == "טקסט שמאלי כאן ועוד מילה"


def test_rotated_margin_text_comes_after_the_page_body() -> None:
    body = _column("body", 72, 700, 6, 450)
    stamp = _span("arXiv:2601.04711v2 [cs.CL] 14 Jan 2026", 40, 300, 200, rotation=90)
    blocks = page_blocks([stamp, *body])
    assert blocks[-1].kind == "margin"
    assert blocks[-1].lines[0].text == stamp.text
    assert all(stamp.text not in line.text for b in blocks[:-1] for line in b.lines)


def test_subscripts_stay_on_their_line() -> None:
    main = _span("variance", 72, 700, 40)
    sub = _span("k", 112, 697, 4, size=7)
    rest = _span("and mean", 120, 700, 40)
    line = join_line([main, sub, rest])
    assert line.text == "variancek and mean"
    assert line.baseline == 700


def test_glyph_per_span_text_is_one_fragment() -> None:
    glyphs = [_span(char, 72 + i * 6, 700, 5.5) for i, char in enumerate("Hello")]
    pieces = fragments(glyphs, body_size(glyphs))
    assert [piece.text for piece in pieces] == ["Hello"]


def test_layout_is_fast_on_glyph_per_span_pages() -> None:
    spans = [_span("x", 72 + (i % 90) * 5, 760 - (i // 90) * 12, 4.5) for i in range(5_000)]
    start = time.perf_counter()
    blocks = page_blocks(spans)
    assert time.perf_counter() - start < 2.0
    assert sum(len(b.lines) for b in blocks) == 56


def test_ordering_is_deterministic() -> None:
    spans = _column("a", 72, 700, 6) + _column("b", 330, 700, 6)
    assert _texts(spans) == _texts(list(reversed(spans)))


def test_the_ignorable_table_is_sorted_and_has_the_known_members() -> None:
    from pdf_probe.layout.ignorable import RANGES, is_ignorable

    assert all(a[1] < b[0] for a, b in zip(RANGES, RANGES[1:], strict=False))
    for char in "\u00ad\u034f\u061c\u115f\u180e\u200b\u200f\u2060\u3164\ufe0f\ufeff\uffa0":
        assert is_ignorable(char), hex(ord(char))
    for char in ("\U000e0001", "\U000e0100", "\U0001bca0"):
        assert is_ignorable(char), hex(ord(char))
    for char in "a \u0600\u06dd\u2000\u0009":
        assert not is_ignorable(char), hex(ord(char))
