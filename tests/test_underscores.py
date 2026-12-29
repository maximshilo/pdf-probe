"""Underscores drawn as rules are written back as `_`; look-alikes aren't."""

from __future__ import annotations

from pathlib import Path

import pytest

from bench.generate import layout
from bench.generate.layout import OT1, Rule, Sheet, ruled_text
from bench.generate.pdf import PdfBuilder
from pdf_probe import scan

pytestmark = pytest.mark.integration


def _content(tmp_path: Path, draw) -> str:  # type: ignore[no-untyped-def]
    builder = PdfBuilder("underscores")
    sheet = Sheet(builder)
    draw(sheet)
    path = tmp_path / "doc.pdf"
    path.write_bytes(builder.to_bytes())
    return (scan(path, isolate=False, content=True, profile="fast").content or "").replace(
        "\\_", "_"
    )


CONSTRUCTIONS = {
    "ot1": (OT1, 10.9, "regular"),
    "filled": (
        Rule(length=0.35, offset=0.03, rise=-0.05, weight=0.045, filled=True),
        10.0,
        "regular",
    ),
    "low": (Rule(length=0.5, offset=0.0, rise=-0.12, weight=0.05), 12.0, "regular"),
    "small": (Rule(length=0.25, offset=0.1, rise=0.0, weight=0.03), 8.0, "regular"),
    "mono": (Rule(length=0.6, offset=0.0, rise=-0.08, weight=0.05), 14.0, "mono"),
}


@pytest.mark.parametrize("name", list(CONSTRUCTIONS))
def test_each_construction_is_written_back(tmp_path: Path, name: str) -> None:
    rule, size, font = CONSTRUCTIONS[name]

    def draw(sheet: Sheet) -> None:
        x = ruled_text(sheet, "Rename the table to ", 72, 700, size, rule, font)
        x = ruled_text(sheet, "price_per_1k_tokens", x, 700, size, rule, font)
        ruled_text(sheet, " before loading.", x, 700, size, rule, font)

    content = _content(tmp_path, draw)
    assert "price_per_1k_tokens" in content and "price per" not in content


def test_double_and_leading_underscores(tmp_path: Path) -> None:
    rule, size, font = CONSTRUCTIONS["mono"]

    def draw(sheet: Sheet) -> None:
        x = ruled_text(sheet, "SELECT __init__ FROM _private_value;", 72, 700, size, rule, font)
        del x

    content = _content(tmp_path, draw)
    assert "SELECT __init__ FROM _private_value;" in content


def test_a_real_glyph_isnt_doubled(tmp_path: Path) -> None:
    content = _content(tmp_path, lambda s: ruled_text(s, "Use ai_model here.", 72, 700, 11, None))
    assert "ai_model" in content and "ai__model" not in content


def test_look_alikes_get_no_underscore(tmp_path: Path) -> None:
    builder = PdfBuilder("lookalikes")
    import random

    layout.underscore_lookalikes(
        layout.Draft("layout-underscore-lookalikes-01", builder),
        random.Random(1),
        layout.load_text(),
    )
    path = tmp_path / "lookalikes.pdf"
    path.write_bytes(builder.to_bytes())
    content = scan(path, isolate=False, content=True, profile="fast").content or ""
    assert "_" not in content.replace("\\_", "_").split("-->", 1)[-1]


@pytest.mark.parametrize("paint", ["1 G", "q 0 0 0 0 re W n"])
def test_a_white_or_clipped_rule_isnt_an_underscore(tmp_path: Path, paint: str) -> None:
    def draw(sheet: Sheet) -> None:
        sheet.line("ai", 72, 700, 10.9)
        width = layout.exact_width("ai", 10.9)
        start = 72 + width + 0.06 * 10.9
        sheet.page.add(
            f"q {paint} 0.398 w {start:.3f} 700.2 m {start + 3.436:.3f} 700.2 l S Q"
            if paint == "1 G"
            else f"q {paint} 0 G 0.398 w {start:.3f} 700.2 m {start + 3.436:.3f} 700.2 l S Q"
        )
        sheet.line("model", start + 3.436, 700, 10.9)

    content = _content(tmp_path, draw)
    assert "ai_model" not in content


def test_a_rule_in_a_table_cell(tmp_path: Path) -> None:
    def draw(sheet: Sheet) -> None:
        for row, (name, kind) in enumerate(
            [("Column", "Type"), ("customer_id", "INT"), ("ai_model", "TEXT")]
        ):
            y = 700 - row * 16
            ruled_text(sheet, name, 72, y, 10.9, OT1)
            ruled_text(sheet, kind, 260, y, 10.9, OT1)
            sheet.rule(72, y - 4, 340, y - 4, 0.4)

    content = _content(tmp_path, draw)
    assert "customer_id" in content and "ai_model" in content


def _struck_line(
    sheet: Sheet, before: str, struck: str, after: str, *, colour: str = "0 G"
) -> None:
    size = 11.0
    x = ruled_text(sheet, before, 72, 700, size, None)
    end = ruled_text(sheet, struck, x, 700, size, None)
    ruled_text(sheet, after, end, 700, size, None)
    level = 700 + 0.27 * size
    sheet.page.add(f"q {colour} 0.55 w {x:.3f} {level:.3f} m {end:.3f} {level:.3f} l S Q")


def test_struck_words_are_written_as_strikethrough(tmp_path: Path) -> None:
    content = _content(
        tmp_path, lambda s: _struck_line(s, "The fee was ", "4,900 dollars", " and is now 9,400.")
    )
    assert "The fee was ~~4,900 dollars~~ and is now 9,400." in content


def test_a_white_strike_and_an_underline_arent_strikethrough(tmp_path: Path) -> None:
    white = _content(
        tmp_path, lambda s: _struck_line(s, "The fee was ", "4,900", " now.", colour="1 G")
    )
    assert "~~" not in white

    def underline(sheet: Sheet) -> None:
        end = ruled_text(sheet, "underlined but valid", 72, 700, 11, None)
        sheet.page.add(f"q 0 G 0.55 w 72 698.7 m {end:.3f} 698.7 l S Q")

    assert "~~" not in _content(tmp_path, underline)


def test_pdf_text_cant_write_strikethrough(tmp_path: Path) -> None:
    content = _content(tmp_path, lambda s: ruled_text(s, "a ~~forged~~ strike", 72, 700, 11, None))
    assert "~~forged~~" not in content and "\\~\\~forged\\~\\~" in content
