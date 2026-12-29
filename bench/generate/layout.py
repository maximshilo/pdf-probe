"""The layout corpus: `python -m bench generate --corpus layout`.

pdf-probe's content Markdown has to read like the document: headings,
paragraphs that survive line wrapping and hyphenation, lists, tables,
columns in reading order, without running headers, footers and page
numbers (D-028). This corpus measures that. Each document is drawn with
known structure, and an answer key next to it (`<id>.json`) lists checks
that any converter's Markdown can be scored against (`bench/quality.py`):

- `present`: the text appears inside one block (a whole paragraph must
  not be split or have a word broken by a line-end hyphen);
- `absent`: the text appears nowhere (furniture);
- `order`: `text` appears before `other`;
- `heading` (with an optional `level`), `not_heading`;
- `list_item` (`ordered` or not);
- `table` (`row`, `col`; row 0 is the header row), `not_table`;
- `literal`: text that looks like Markdown appears verbatim as text, so
  it created no structure.

Checks carry a `group` (e.g. `ruled`, `whitespace`, `cjk`, `rtl`) so
reports can break results down. Every heading a document draws has a
`heading` check, so emitted headings that match none are spurious.

Text comes from `bench/layout/text.toml`. Each recipe gives `VARIANTS`
documents with seeded parameters (columns, sizes, list styles, page-number
formats...); a seeded third of each recipe's variants is the test split,
so tuning on dev never sees those exact layouts. The same seed always
gives byte-identical files.
"""

from __future__ import annotations

import json
import random
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from bench import BENCH_DIR, CACHE_DIR
from bench.fetch import sha256_file
from bench.generate.pdf import PAGE_HEIGHT, PAGE_WIDTH, Page, PdfBuilder, literal

DEFAULT_OUT = CACHE_DIR / "layout"
MANIFEST_NAME = "manifest.jsonl"
TEXT = BENCH_DIR / "layout" / "text.toml"
VARIANTS = 6
TEST_VARIANTS = 2
MARGIN = 72.0
TOP = PAGE_HEIGHT - MARGIN
BOTTOM = MARGIN
WIDTH = PAGE_WIDTH - 2 * MARGIN

FONTS = {
    "regular": ("F1", "Helvetica"),
    "bold": ("F2", "Helvetica-Bold"),
    "serif": ("F3", "Times-Roman"),
    "italic": ("F4", "Times-Italic"),
    "mono": ("F5", "Courier"),
    "serif-bold": ("F6", "Times-Bold"),
}
# Average glyph width in ems, to wrap text without measuring every glyph.
# Generous, so lines never run into a neighbouring column.
_EM = {"mono": 0.6, "bold": 0.58, "serif-bold": 0.55}
_DEFAULT_EM = 0.53
# Glyph width (thousandths of an em) of the box font for Hebrew and Arabic.
RTL_EM = 550


@dataclass(frozen=True)
class Check:
    type: str
    text: str
    other: str | None = None
    level: int | None = None
    ordered: bool | None = None
    row: int | None = None
    col: int | None = None
    group: str | None = None
    page: int | None = None
    """The page a check is about (`unread`, `transcribed`, `not_marked`)."""
    needs: str | None = None
    """`ocr` when only OCR can produce the check's text (scored separately)."""

    def to_json(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value is not None}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Check:
        return cls(**data)


@dataclass(frozen=True)
class LayoutEntry:
    """One line of the layout manifest."""

    id: str
    file: str
    recipe: str
    split: str
    sha256: str

    def to_json(self) -> dict[str, str]:
        return asdict(self)


def width_of(text: str, size: float, font: str = "regular") -> float:
    return len(text) * size * _EM.get(font, _DEFAULT_EM)


# Helvetica's advance widths (Adobe's core-font metrics, per 1000 em) for the
# characters captions use; anything else counts as a wide letter.
_HELVETICA = dict(
    zip(
        " ,-.:()0123456789" "ABCDEFGHIJKLMNOPQRSTUVWXYZ" "abcdefghijklmnopqrstuvwxyz",
        [278, 278, 333, 278, 278, 333, 333]
        + [556] * 10
        + [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833]
        + [722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]
        + [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833]
        + [556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500],
        strict=True,
    )
)


def helvetica_width(text: str, size: float) -> float:
    return sum(_HELVETICA.get(char, 722) for char in text) * size / 1000


def chars_for(width: float, size: float, font: str = "regular") -> int:
    return max(8, int(width / (size * _EM.get(font, _DEFAULT_EM))))


def wrap(text: str, chars: int, *, hyphenate: bool = True) -> list[str]:
    """Greedy wrapping at `chars` characters per line, breaking long words with a
    hyphen at the line end (as typesetters do) and compounds at their own hyphen."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if len(candidate) <= chars:
            line = candidate
            continue
        room = chars - len(line) - (1 if line else 0)
        if hyphenate and "-" in word:
            head = word[: word.rfind("-", 0, max(room, 0)) + 1] if room > 1 else ""
            if head:
                lines.append(f"{line} {head}" if line else head)
                line = word[len(head) :]
                continue
        if hyphenate and word.isalpha() and len(word) >= 8 and room >= 4:
            cut = min(room - 1, len(word) - 3)
            if cut >= 3:
                lines.append(f"{line} {word[:cut]}-" if line else f"{word[:cut]}-")
                line = word[cut:]
                continue
        if line:
            lines.append(line)
        line = word
    if line:
        lines.append(line)
    return lines


class Sheet:
    """A page being drawn, with the corpus's fonts and a cursor moving down."""

    def __init__(self, builder: PdfBuilder) -> None:
        self.builder = builder
        self.page: Page = builder.page()
        for name, base in FONTS.values():
            self.page.fonts[name] = builder.standard_font(base)
        self.y = TOP

    def line(
        self, text: str, x: float, y: float, size: float, font: str = "regular", rotate: int = 0
    ) -> None:
        name = FONTS[font][0]
        if rotate:
            self.page.add(f"BT /{name} {size} Tf 0 1 -1 0 {x:.2f} {y:.2f} Tm {literal(text)} Tj ET")
        else:
            self.page.add(f"BT /{name} {size} Tf {x:.2f} {y:.2f} Td {literal(text)} Tj ET")

    def codes(self, font: str, codes: Sequence[int], x: float, y: float, size: float) -> None:
        shown = "".join(f"{code:02X}" for code in codes)
        self.page.add(f"BT /{font} {size} Tf {x:.2f} {y:.2f} Td <{shown}> Tj ET")

    def paragraph(
        self,
        text: str,
        *,
        x: float = MARGIN,
        width: float = WIDTH,
        size: float = 10.5,
        font: str = "regular",
        indent: float = 0.0,
        gap: float | None = None,
    ) -> list[str]:
        """Draw `text` wrapped at the cursor; return the lines drawn."""
        leading = size * 1.25
        lines = wrap(text, chars_for(width - indent, size, font))
        for index, line in enumerate(lines):
            self.y -= leading
            self.line(line, x + (indent if index == 0 else 0.0), self.y, size, font)
        self.y -= size * 0.8 if gap is None else gap
        return lines

    def rule(self, x0: float, y0: float, x1: float, y1: float, width: float = 0.6) -> None:
        self.page.add(f"{width} w {x0:.2f} {y0:.2f} m {x1:.2f} {y1:.2f} l S")


@dataclass
class Draft:
    """A document being built: the builder and its answer key."""

    id: str
    builder: PdfBuilder
    checks: list[Check] = field(default_factory=list)

    def check(self, kind: str, text: str, **extra: Any) -> None:
        self.checks.append(Check(kind, " ".join(text.split()), **extra))


Text = dict[str, Any]
Recipe = Callable[[Draft, random.Random, Text], None]


def _paragraphs(rng: random.Random, text: Text, count: int, sentences: int = 3) -> list[str]:
    pool = list(text["sentences"])
    rng.shuffle(pool)
    result = []
    for index in range(count):
        chosen = [pool[(index * sentences + k) % len(pool)] for k in range(sentences)]
        if rng.random() < 0.3:
            compound = rng.choice(text["compounds"])
            chosen.insert(1, f"The {compound} approach was discussed at length.")
        result.append(" ".join(chosen))
    return result


def _new_sheet(draft: Draft, sheets: list[Sheet]) -> Sheet:
    sheet = Sheet(draft.builder)
    sheets.append(sheet)
    return sheet


# ----------------------------------------------------------------- recipes


def article(draft: Draft, rng: random.Random, text: Text) -> None:
    """Title, sections and subsections, wrapped and hyphenated paragraphs.

    Half the variants use larger section fonts, the other half numbered
    headings in bold at the body size."""
    sheets: list[Sheet] = []
    sheet = _new_sheet(draft, sheets)
    body = rng.choice([10.0, 10.5, 11.0])
    numbered = rng.random() < 0.5
    font = rng.choice(["regular", "serif"])
    title = rng.choice(text["titles"])
    sheet.y -= 10
    sheet.paragraph(title, size=rng.choice([20.0, 22.0, 24.0]), font="bold", gap=14)
    draft.check("heading", title, level=1)
    byline = "Transport Department, Regional Council"
    sheet.paragraph(byline, size=body, font="italic", gap=16)
    draft.check("not_heading", byline)
    headings = rng.sample(text["headings"], 4)
    section_size = body if numbered else body + rng.choice([3.5, 4.0, 5.0])
    paragraphs = iter(_paragraphs(rng, text, 12))
    previous: str | None = None
    for number, heading in enumerate(headings, start=1):
        if sheet.y < BOTTOM + 120:
            sheet = _new_sheet(draft, sheets)
        label = f"{number} {heading}" if numbered else heading
        sheet.paragraph(label, size=section_size, font="bold", gap=6)
        draft.check("heading", label, level=2)
        if previous is not None:
            draft.check("order", previous, other=label)
        previous = label
        for _ in range(2):
            if sheet.y < BOTTOM + 90:
                sheet = _new_sheet(draft, sheets)
            paragraph = next(paragraphs)
            sheet.paragraph(paragraph, size=body, font=font)
            draft.check("present", paragraph)
        if number == 2:
            if sheet.y < BOTTOM + 160:
                sheet = _new_sheet(draft, sheets)
            sub = f"{number}.1 Details" if numbered else "Details of the assessment"
            sheet.paragraph(sub, size=body if numbered else body + 1.5, font="bold", gap=4)
            draft.check("heading", sub, level=3)
            paragraph = next(paragraphs)
            sheet.paragraph(paragraph, size=body, font=font)
            draft.check("present", paragraph)
            short = "These findings are discussed below."
            sheet.paragraph(short, size=body, font=font)
            draft.check("not_heading", short)


def lists(draft: Draft, rng: random.Random, text: Text) -> None:
    """Bullet and numbered lists with wrapped items and one nested level."""
    sheets: list[Sheet] = []
    sheet = _new_sheet(draft, sheets)
    body = rng.choice([10.0, 11.0])
    heading = rng.choice(text["headings"])
    sheet.paragraph(heading, size=body + 4, font="bold", gap=6)
    draft.check("heading", heading)
    intro = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(intro, size=body)
    draft.check("present", intro)
    bullet = rng.choice(["•", "–", "-", "*", "·"])
    items = rng.sample(text["list_items"], 4)
    items[1] = rng.choice(text["long_list_items"])
    _list(sheet, draft, items, [bullet] * len(items), body, ordered=False)
    nested = rng.sample([i for i in text["list_items"] if i not in items], 2)
    _list(sheet, draft, nested, ["–" if bullet != "–" else "-"] * 2, body, False, 18)
    middle = _paragraphs(rng, text, 1, 2)[0]
    sheet.y -= 4
    sheet.paragraph(middle, size=body)
    draft.check("present", middle)
    style = rng.choice(["1.", "1)", "(a)", "i."])
    numbered = rng.sample([i for i in text["list_items"] if i not in items + nested], 4)
    # Markdown numbers lists with digits only; letter and roman markers may be
    # kept as text in a bulleted list, so either kind passes.
    kind = True if style in ("1.", "1)") else None
    _list(sheet, draft, numbered, [_marker(style, k) for k in range(4)], body, ordered=kind)
    closing = _paragraphs(rng, text, 1, 2)[0]
    sheet.y -= 4
    sheet.paragraph(closing, size=body)
    draft.check("present", closing)
    draft.check("order", intro, other=closing)


def _marker(style: str, index: int) -> str:
    roman = ["i", "ii", "iii", "iv", "v", "vi"]
    if style == "1.":
        return f"{index + 1}."
    if style == "1)":
        return f"{index + 1})"
    if style == "(a)":
        return f"({'abcdef'[index]})"
    return f"{roman[index]}."


def _list(
    sheet: Sheet,
    draft: Draft,
    items: Sequence[str],
    markers: Sequence[str],
    size: float,
    ordered: bool | None,
    indent: float = 0.0,
) -> None:
    leading = size * 1.25
    text_x = MARGIN + indent + 18
    for item, marker in zip(items, markers, strict=True):
        lines = wrap(item, chars_for(WIDTH - indent - 18, size), hyphenate=False)
        for index, line in enumerate(lines):
            sheet.y -= leading
            if index == 0:
                sheet.line(marker, MARGIN + indent + 4, sheet.y, size)
            sheet.line(line, text_x, sheet.y, size)
        draft.check("list_item", item, ordered=ordered)
    sheet.y -= size * 0.6


def columns(draft: Draft, rng: random.Random, text: Text) -> None:
    """One, two or three columns, with a full-width title and caption between
    two runs of columns."""
    sheet = Sheet(draft.builder)
    count = rng.choice([1, 2, 2, 3])
    body = 9.5 if count == 3 else 10.0
    gutter = 18.0 if count == 3 else 24.0
    col_width = (WIDTH - gutter * (count - 1)) / count
    title = rng.choice(text["titles"])
    sheet.paragraph(title, size=18, font="bold", gap=12)
    draft.check("heading", title, level=1)
    paragraphs = iter(_paragraphs(rng, text, 4 * count + 2, 2))
    order: list[str] = []
    for run in range(2):
        top = sheet.y
        lowest = top
        for column in range(count):
            sheet.y = top
            x = MARGIN + column * (col_width + gutter)
            for _ in range(2):
                paragraph = next(paragraphs)
                sheet.paragraph(paragraph, x=x, width=col_width, size=body)
                draft.check("present", paragraph, group=f"columns-{count}")
                order.append(paragraph)
            lowest = min(lowest, sheet.y)
        sheet.y = lowest - 6
        if run == 0:
            caption = rng.choice(text["captions"])
            sheet.paragraph(caption, size=body - 0.5, font="italic", gap=14)
            draft.check("present", caption)
            order.append(caption)
    for first, second in zip(order, order[1:], strict=False):
        draft.check("order", first, other=second, group=f"columns-{count}")


def captions(draft: Draft, rng: random.Random, text: Text) -> None:
    """Two or three columns over a full-width figure whose short caption ends
    inside the gutter: nothing stands beside it, so a reader takes it as a
    band across the columns, although it doesn't cross the gutter. Below,
    one column has its own figure and a caption inside the column, which
    stays in that column."""
    sheet = Sheet(draft.builder)
    count = rng.choice([2, 2, 3])
    body = 9.5 if count == 3 else 10.0
    gutter = 18.0 if count == 3 else 24.0
    col_width = (WIDTH - gutter * (count - 1)) / count
    paragraphs = iter(_paragraphs(rng, text, 5 * count, 2))
    order: list[str] = []
    # Different captions, so neither answer-key text is found inside the other.
    band_caption, column_caption = rng.sample(text["captions"], 2)

    def run(figure_column: int | None) -> None:
        top = sheet.y
        lowest = top
        for column in range(count):
            sheet.y = top
            x = MARGIN + column * (col_width + gutter)
            for index in range(2):
                paragraph = next(paragraphs)
                sheet.paragraph(paragraph, x=x, width=col_width, size=body)
                draft.check("present", paragraph, group="captions")
                order.append(paragraph)
                if column == figure_column and index == 0:
                    sheet.y -= 60
                    sheet.page.add(f"0.85 g {x:.2f} {sheet.y:.2f} {col_width:.2f} 56 re f 0 g")
                    sheet.paragraph(
                        column_caption, x=x, width=col_width, size=body - 1.5, font="italic"
                    )
                    draft.check("present", column_caption, group="captions")
                    order.append(column_caption)
            lowest = min(lowest, sheet.y)
        sheet.y = lowest - 6

    run(None)
    sheet.y -= 90
    sheet.page.add(f"0.85 g {MARGIN:.2f} {sheet.y:.2f} {WIDTH:.2f} 84 re f 0 g")
    # Ends inside the first gutter, short of the next column: words are
    # added until the caption is long enough, then its size is set so that
    # it ends exactly there (Helvetica's metrics are exact).
    reach = col_width + gutter * rng.uniform(0.3, 0.7)
    words = band_caption.split()
    pool = " ".join(text["sentences"]).split()
    while helvetica_width(" ".join(words), body - 0.5) < reach:
        words.append(pool[len(words) % len(pool)])
    caption = " ".join(words)
    size = reach / helvetica_width(caption, 1.0)
    sheet.y -= size * 1.25
    sheet.line(caption, MARGIN, sheet.y, size)
    sheet.y -= 14
    draft.check("present", caption, group="captions")
    order.append(caption)
    run(rng.randrange(count))
    for first, second in zip(order, order[1:], strict=False):
        draft.check("order", first, other=second, group="captions")


def furniture(draft: Draft, rng: random.Random, text: Text) -> None:
    """Several pages with a running header, footer and page numbers, and a
    footnote that must stay."""
    pages = rng.choice([4, 5, 6])
    header = rng.choice(text["running_headers"])
    footer = rng.choice(text["running_footers"])
    style = rng.choice(["bare", "page", "page-of", "dashes"])
    corner = rng.choice(["centre", "right"])
    paragraphs = iter(_paragraphs(rng, text, pages * 3, 3))
    footnote_page = rng.randrange(pages)
    for index in range(pages):
        sheet = Sheet(draft.builder)
        sheet.line(header, MARGIN, PAGE_HEIGHT - 40, 8.5, "italic")
        sheet.line(footer, MARGIN, 34, 8)
        number = {
            "bare": f"{index + 1}",
            "page": f"Page {index + 1}",
            "page-of": f"Page {index + 1} of {pages}",
            "dashes": f"- {index + 1} -",
        }[style]
        x = PAGE_WIDTH - MARGIN - width_of(number, 9) if corner == "right" else PAGE_WIDTH / 2
        sheet.line(number, x, 48, 9)
        if style != "bare":
            draft.check("absent", number, group="page-number")
        sheet.y = TOP - 10
        for _ in range(3):
            paragraph = next(paragraphs)
            sheet.paragraph(paragraph, size=10.5)
            draft.check("present", paragraph)
        if index == footnote_page:
            note = rng.choice(text["footnotes"])
            sheet.line(note, MARGIN, 72, 8)
            draft.check("present", note, group="footnote")
    draft.check("absent", header, group="running-header")
    draft.check("absent", footer, group="running-footer")


def tables(draft: Draft, rng: random.Random, text: Text) -> None:
    """A ruled table, an unruled (whitespace) table, and a form that is aligned
    like a table but isn't one."""
    sheet = Sheet(draft.builder)
    size = 10.0
    heading = rng.choice(text["headings"])
    sheet.paragraph(heading, size=15, font="bold", gap=6)
    draft.check("heading", heading)
    intro = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(intro, size=size)
    draft.check("present", intro)
    rows = rng.sample(text["table_rows"], rng.choice([3, 4, 5]))
    _table(sheet, draft, text["table_columns"], rows, size, ruled=True)
    middle = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(middle, size=size)
    draft.check("present", middle)
    columns_ = ["Structure", "Inspected", "Defects", "Cost"]
    numeric = [
        [row[0], str(rng.randint(2, 40)), str(rng.randint(0, 9)), f"{rng.randint(10, 990)},000"]
        for row in rng.sample(text["table_rows"], 4)
    ]
    _table(sheet, draft, columns_, numeric, size, ruled=False)
    fields = rng.sample(text["form_fields"], 6)
    sheet.y -= 8
    for left, right in zip(fields[::2], fields[1::2], strict=True):
        sheet.y -= size * 1.6
        for column, (label, value) in enumerate((left, right)):
            x = MARGIN + column * (WIDTH / 2)
            sheet.line(f"{label}:", x, sheet.y, size, "bold")
            sheet.line(value, x + 70, sheet.y, size)
            draft.check("not_table", value, group="form")


def booktabs(draft: Draft, rng: random.Random, text: Text) -> None:
    """A paper-style table: a rule above, one under the header and one at
    the bottom, a long body in a smaller font than the text, and in half
    the variants a vertical rule between two column groups that breaks the
    header rule (as some generators draw it)."""
    sheet = Sheet(draft.builder)
    body = 10.0
    intro = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(intro, size=body)
    draft.check("present", intro)
    size = rng.choice([7.0, 7.5, 8.0])
    header = ["Structure", "Inspected", "Defects", "Cost"]
    rows = [
        [row[0], str(rng.randint(2, 40)), str(rng.randint(0, 9)), f"{rng.randint(10, 990)},000"]
        for row in rng.sample(text["table_rows"], min(len(text["table_rows"]), rng.choice([8, 10])))
    ]
    xs = [MARGIN, MARGIN + 160, MARGIN + 250, MARGIN + 340]
    right = MARGIN + 430
    leading = size * 1.25
    top = sheet.y - 8
    divided = rng.random() < 0.5
    sheet.rule(MARGIN, top, right, top)
    y = top - leading
    for column, cell in enumerate(header):
        sheet.line(cell, xs[column], y, size, "bold")
        draft.check("table", cell, row=0, col=column, group="booktabs")
    mid = y - size * 0.6
    if divided:
        gap = xs[2] - 6
        sheet.rule(MARGIN, mid, gap - 4, mid)
        sheet.rule(gap + 4, mid, right, mid)
    else:
        sheet.rule(MARGIN, mid, right, mid)
    y = mid - leading
    for index, row in enumerate(rows, start=1):
        for column, cell in enumerate(row):
            sheet.line(cell, xs[column], y, size)
            draft.check("table", cell, row=index, col=column, group="booktabs")
        y -= leading
    bottom = y + leading - size * 0.6
    sheet.rule(MARGIN, bottom, right, bottom)
    if divided:
        sheet.rule(xs[2] - 6, bottom, xs[2] - 6, top)
    sheet.y = bottom - 14
    after = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(after, size=body)
    draft.check("present", after)
    draft.check("order", intro, other=after, group="booktabs")


def _table(
    sheet: Sheet,
    draft: Draft,
    header: Sequence[str],
    rows: Sequence[Sequence[str]],
    size: float,
    *,
    ruled: bool,
) -> None:
    group = "ruled" if ruled else "whitespace"
    widths = [150.0, 90.0, 90.0, 90.0]
    xs = [MARGIN]
    for width in widths[:-1]:
        xs.append(xs[-1] + width)
    right = xs[-1] + widths[-1]
    row_height = size * 1.9
    top = sheet.y - 6
    all_rows = [list(header), *[list(row) for row in rows]]
    for index, row in enumerate(all_rows):
        baseline = top - (index + 1) * row_height + size * 0.6
        for column, cell in enumerate(row):
            font = "bold" if index == 0 else "regular"
            sheet.line(cell, xs[column] + 4, baseline, size, font)
            draft.check("table", cell, row=index, col=column, group=group)
    bottom = top - len(all_rows) * row_height
    if ruled:
        for index in range(len(all_rows) + 1):
            y = top - index * row_height
            sheet.rule(MARGIN, y, right, y)
        for x in [*xs, right]:
            sheet.rule(x, top, x, bottom)
    sheet.y = bottom - 16


def margin(draft: Draft, rng: random.Random, text: Text) -> None:
    """Body text with a rotated stamp in the left margin (like arXiv's)."""
    sheet = Sheet(draft.builder)
    stamp = rng.choice(text["stamps"])
    sheet.line(stamp, 40, rng.choice([260.0, 320.0, 380.0]), 12, "serif", rotate=90)
    draft.check("present", stamp, group="margin")
    title = rng.choice(text["titles"])
    sheet.paragraph(title, size=16, font="bold", gap=10)
    draft.check("heading", title)
    for paragraph in _paragraphs(rng, text, 6, 3):
        sheet.paragraph(paragraph, size=10.5)
        draft.check("present", paragraph, group="margin")


def slides(draft: Draft, rng: random.Random, text: Text) -> None:
    """Slide-like pages: large titles and large bullet points everywhere."""
    for index in range(rng.choice([2, 3])):
        sheet = Sheet(draft.builder)
        title = rng.choice(text["titles"]) if index == 0 else rng.choice(text["headings"])
        sheet.y -= 20
        sheet.paragraph(title, size=30, font="bold", gap=24)
        draft.check("heading", title, group="slides")
        items = rng.sample(text["list_items"], 4)
        for item in items:
            lines = wrap(item, chars_for(WIDTH - 30, 20), hyphenate=False)
            for line_index, line in enumerate(lines):
                sheet.y -= 26
                if line_index == 0:
                    sheet.line("•", MARGIN, sheet.y, 20)
                sheet.line(line, MARGIN + 30, sheet.y, 20)
            sheet.y -= 12
            draft.check("list_item", item, ordered=False, group="slides")
            draft.check("not_heading", item, group="slides")


def cjk(draft: Draft, rng: random.Random, text: Text) -> None:
    """Chinese and Japanese text (a smoke test): lines must join without spaces.

    The glyphs drawn are boxes; the font's ToUnicode map gives the real
    characters, which is what extraction (and so the Markdown) sees."""
    data = text["cjk"]
    sheet = Sheet(draft.builder)
    font, code = draft.builder.box_font(data["title"] + "".join(data["paragraphs"]))
    sheet.page.fonts["FC"] = font
    size = 11.0
    sheet.y -= 10
    sheet.codes("FC", [code[c] for c in data["title"]], MARGIN, sheet.y, 20)
    sheet.y -= 30
    draft.check("heading", data["title"], group="cjk")
    per_line = rng.choice([18, 22, 26])
    for paragraph in data["paragraphs"]:
        for start in range(0, len(paragraph), per_line):
            sheet.y -= size * 1.5
            piece = paragraph[start : start + per_line]
            sheet.codes("FC", [code[c] for c in piece], MARGIN, sheet.y, size)
        sheet.y -= size
        draft.check("present", paragraph, group="cjk")
    for first, second in zip(data["paragraphs"], data["paragraphs"][1:], strict=False):
        draft.check("order", first, other=second, group="cjk")


def rtl(draft: Draft, rng: random.Random, text: Text) -> None:
    """Hebrew and Arabic in two columns (a smoke test): words placed right to
    left, the right column first.

    Each word is its own text object placed from the right edge leftwards.
    Within a word the glyphs are in visual order (the pen moves right, so
    the word's last letter comes first), as producers write RTL text;
    extractors reorder them into logical order."""
    data = text["rtl"]
    sheet = Sheet(draft.builder)
    font, code = draft.builder.box_font(data["title"] + "".join(data["paragraphs"]), RTL_EM)
    sheet.page.fonts["FR"] = font
    size = 11.0
    gutter = 24.0
    col_width = (WIDTH - gutter) / 2
    title_words = data["title"].split()
    _rtl_line(sheet, title_words, code, PAGE_WIDTH - MARGIN, TOP - 20, 18)
    draft.check("heading", data["title"], group="rtl")
    per_line = rng.choice([4, 5])
    top = TOP - 60
    for column, paragraphs in enumerate((data["paragraphs"][:2], data["paragraphs"][2:])):
        right = PAGE_WIDTH - MARGIN - column * (col_width + gutter)
        y = top
        for paragraph in paragraphs:
            words = paragraph.split()
            for start in range(0, len(words), per_line):
                y -= size * 1.5
                _rtl_line(sheet, words[start : start + per_line], code, right, y, size)
            y -= size
            draft.check("present", paragraph, group="rtl")
    for first, second in zip(data["paragraphs"], data["paragraphs"][1:], strict=False):
        draft.check("order", first, other=second, group="rtl")


def _rtl_line(
    sheet: Sheet, words: Sequence[str], code: dict[str, int], right: float, y: float, size: float
) -> None:
    x = right
    for word in words:
        x -= len(word) * size * RTL_EM / 1000
        sheet.codes("FR", [code[c] for c in reversed(word)], x, y, size)
        x -= size * 0.3


def adversarial(draft: Draft, rng: random.Random, text: Text) -> None:
    """Visible text that looks like Markdown or like pdf-probe's own markers."""
    sheet = Sheet(draft.builder)
    heading = rng.choice(text["headings"])
    sheet.paragraph(heading, size=15, font="bold", gap=8)
    draft.check("heading", heading)
    lines = list(text["adversarial"])
    rng.shuffle(lines)
    for line in lines:
        sheet.paragraph(line, size=10.5, gap=10)
        draft.check("literal", line, group="adversarial")
        draft.check("not_heading", line, group="adversarial")


# ------------------------------------------------- marks drawn as rules

# Advance widths (per 1000 em) of characters the mark recipes use beyond
# `_HELVETICA`'s; kept apart so the other recipes' layouts don't move.
_HELVETICA_MORE = {"_": 556, "@": 1015, "/": 278, "%": 889, "'": 191, ",": 278}


def exact_width(text: str, size: float, font: str = "regular") -> float:
    """The advance of `text` in Helvetica (`regular`) or Courier (`mono`)."""
    if font == "mono":
        return len(text) * size * 0.6
    table = {**_HELVETICA, **_HELVETICA_MORE}
    return sum(table.get(char, 722) for char in text) * size / 1000


@dataclass(frozen=True)
class Rule:
    """How a producer draws an underscore as a rule, in ems of the text size."""

    length: float = 0.3
    offset: float = 0.06
    """Gap between the previous glyph and the rule."""
    rise: float = 0.018
    """The rule's middle above the baseline (negative: below)."""
    weight: float = 0.0365
    """Stroke width, or the height of a filled rectangle."""
    filled: bool = False


OT1 = Rule()
"""LaTeX's OT1 `\textunderscore`: `\\kern.06em\vbox{\\hrule width.3em}`."""


def _hline(sheet: Sheet, x0: float, x1: float, y: float, weight: float, color: str = "0 G") -> None:
    """A horizontal stroked rule from `x0` to `x1` at `y`."""
    sheet.page.add(f"q {color} {weight:.3f} w 0 J {x0:.3f} {y:.3f} m {x1:.3f} {y:.3f} l S Q")


def ruled_text(
    sheet: Sheet,
    text: str,
    x: float,
    y: float,
    size: float,
    rule: Rule | None,
    font: str = "regular",
) -> float:
    """Draw `text` with each `_` drawn as `rule` (a real glyph when None),
    each run of text in its own text object as pdfTeX writes it; return
    where the text ends."""
    if rule is None:
        sheet.line(text, x, y, size, font)
        return x + exact_width(text, size, font)
    runs = text.split("_")
    for index, run in enumerate(runs):
        if index:
            start = x + rule.offset * size
            end = start + rule.length * size
            middle = y + rule.rise * size
            weight = rule.weight * size
            if rule.filled:
                sheet.page.add(
                    f"0 g {start:.3f} {middle - weight / 2:.3f} {end - start:.3f} {weight:.3f} re f"
                )
            else:
                _hline(sheet, start, end, middle, weight)
            x = end
        if run:
            sheet.line(run, x, y, size, font)
            x += exact_width(run, size, font)
    return x


_IDENTIFIERS = [
    "ai_model",
    "model_type",
    "customer_id",
    "price_per_1k_tokens",
    "hours_per_week",
    "joined_date",
    "replacement_cost",
    "num_films",
    "film_actor",
    "shared_films",
    "api_usage",
    "first_name",
    "123456789_987654321.zip",
]
_SENTENCES = [
    "The column {} must keep its exact name.",
    "Rename the table to {} before loading.",
    "Each row of {} is checked by the script.",
    "Return {} as the second column.",
]


def underscores(draft: Draft, rng: random.Random, text: Text) -> None:
    """Identifiers whose underscores are drawn as rules, one producer's
    construction per variant (lengths, offsets, heights, strokes or filled
    rectangles, sizes, a scaled table); variant 5 is the control with real
    `_` glyphs, variant 6 has double underscores."""
    number = int(draft.id.rsplit("-", 1)[1])
    rules = {
        1: (OT1, 10.9, "regular"),
        2: (Rule(length=0.35, offset=0.03, rise=-0.05, weight=0.045, filled=True), 10.0, "regular"),
        3: (Rule(length=0.5, offset=0.0, rise=-0.12, weight=0.05), 12.0, "regular"),
        4: (Rule(length=0.25, offset=0.1, rise=0.0, weight=0.03), 8.0, "regular"),
        5: (None, 10.0, "regular"),
        6: (Rule(length=0.6, offset=0.0, rise=-0.08, weight=0.05), 14.0, "mono"),
    }
    rule, size, font = rules[number]
    group = "underscore-control" if rule is None else "underscore"
    sheet = Sheet(draft.builder)
    intro = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(intro, size=10.5)
    names = rng.sample(_IDENTIFIERS, 5)
    if number == 6:
        names = ["__init__", "_private_value", *names[:3]]
    for name in names:
        sentence = rng.choice(_SENTENCES)
        before, after = sentence.split("{}")
        sheet.y -= size * 1.5
        x = ruled_text(sheet, before, MARGIN, sheet.y, size, rule, font)
        x = ruled_text(sheet, name, x, sheet.y, size, rule, font)
        ruled_text(sheet, after, x, sheet.y, size, rule, font)
        draft.check("present", name, group=group)
        spaced = name.replace("_", " ").strip()
        if rule is None:
            draft.check("absent", name.replace("_", "__"), group=group)
        elif spaced not in name:  # "init" is part of "__init__": nothing to check
            draft.check("absent", spaced, group=group)
    # A line of code in a fixed-pitch font, and (variant 4) a scaled table.
    code = f"SELECT {names[0]} FROM {names[1]};"
    sheet.y -= size * 2
    ruled_text(sheet, code, MARGIN, sheet.y, size * 0.9, rule, "mono")
    draft.check("present", code, group=group)
    if number == 4:
        scale = 0.77
        sheet.page.add(f"q {scale} 0 0 {scale} {MARGIN:.2f} {sheet.y - 80:.2f} cm")
        inner = Sheet.__new__(Sheet)
        inner.builder, inner.page, inner.y = sheet.builder, sheet.page, 0.0
        for row, name in enumerate(names[2:]):
            ruled_text(inner, name, 0, 60 - row * 16, 10.9, rule)
            ruled_text(inner, "INT", 200, 60 - row * 16, 10.9, rule)
            draft.check("present", name, group=group)
        sheet.page.add("Q")
        sheet.y -= 100


def underscore_lookalikes(draft: Draft, rng: random.Random, text: Text) -> None:
    """Rules that look like underscores and aren't: underlines (also across
    a word gap), strikethrough, a fraction bar, table rules, form blanks,
    a rule filling a line, a signature line, a rule closing a paragraph.
    The document has no underscore anywhere."""
    sheet = Sheet(draft.builder)
    size = rng.choice([10.0, 10.9, 12.0])
    paragraph = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(paragraph, size=size)
    draft.check("present", paragraph, group="underscore-lookalike")

    def underlined(words: str, y: float, *, through: bool = False) -> None:
        end = ruled_text(sheet, words, MARGIN, y, size, None)
        level = y + (0.28 if through else -0.12) * size
        _hline(sheet, MARGIN, end, level, 0.05 * size)
        draft.check("present", words, group="underscore-lookalike")

    sheet.y -= size * 2
    underlined("important words", sheet.y)
    sheet.y -= size * 2
    underlined("see the annex for details", sheet.y)
    sheet.y -= size * 2
    underlined("struck words here", sheet.y, through=True)
    # A fraction: numerator, bar, denominator.
    sheet.y -= size * 3
    sheet.line("12", MARGIN + 2, sheet.y + size * 0.55, size)
    _hline(sheet, MARGIN, MARGIN + size * 1.3, sheet.y + size * 0.3, 0.4)
    sheet.line("35", MARGIN + 2, sheet.y - size * 0.55, size)
    sheet.line("of the joints were replaced.", MARGIN + size * 1.8, sheet.y, size)
    draft.check("present", "of the joints were replaced.", group="underscore-lookalike")
    # Form blanks: one after a label, one between two labels on a line.
    sheet.y -= size * 3
    end = ruled_text(sheet, "Name:", MARGIN, sheet.y, size, None)
    sheet.rule(end + 4, sheet.y - 1, end + 8 * size, sheet.y - 1, 0.5)
    sheet.y -= size * 2
    end = ruled_text(sheet, "Date:", MARGIN, sheet.y, size, None)
    sheet.rule(end + 4, sheet.y - 1, end + 4 + 5 * size, sheet.y - 1, 0.5)
    ruled_text(sheet, "Place:", end + 8 + 5 * size, sheet.y, size, None)
    draft.check("present", "Name:", group="underscore-lookalike")
    # A rule filling the rest of a line, and a signature line.
    sheet.y -= size * 2
    end = ruled_text(sheet, "Total", MARGIN, sheet.y, size, None)
    sheet.rule(end + 3, sheet.y + 2, MARGIN + WIDTH - 40, sheet.y + 2, 0.4)
    ruled_text(sheet, "4,900", MARGIN + WIDTH - 35, sheet.y, size, None)
    sheet.y -= size * 3
    sheet.rule(MARGIN, sheet.y, MARGIN + 180, sheet.y, 0.6)
    sheet.line("Signature", MARGIN, sheet.y - size, size * 0.8)
    # A small table with rules under each row.
    sheet.y -= size * 3
    for row, cells in enumerate([("Structure", "Span"), ("North bridge", "40"), ("Weir", "12")]):
        y = sheet.y - row * size * 1.8
        ruled_text(sheet, cells[0], MARGIN, y, size, None)
        ruled_text(sheet, cells[1], MARGIN + 150, y, size, None)
        sheet.rule(MARGIN, y - size * 0.4, MARGIN + 220, y - size * 0.4, 0.4)
        # Since P009-T019: the form's blanks and the paragraph below stay
        # out of the table (answer keys only; the drawing is unchanged).
        for column, cell in enumerate(cells):
            draft.check("table", cell, row=row, col=column, group="form-beside-table")
    sheet.y -= size * 6
    closing = _paragraphs(rng, text, 1, 1)[0]
    sheet.paragraph(closing, size=size)
    sheet.rule(MARGIN, sheet.y, MARGIN + 60, sheet.y, 0.5)
    draft.check("absent", "_", group="underscore-lookalike")
    for label in ("Name:", "Date:", "Place:", "Total", "Signature", closing):
        draft.check("not_table", label, group="form-beside-table")


def strikethrough(draft: Draft, rng: random.Random, text: Text) -> None:
    """Words struck through with a rule at mid x-height: a word, a phrase
    across word gaps, a red strike, a table cell; and look-alikes that
    aren't struck (an underline, a rule through an empty cell)."""
    sheet = Sheet(draft.builder)
    size = rng.choice([10.0, 10.9, 12.0])
    intro = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(intro, size=size)
    cases = [
        ("The figure was ", "4,900", " and is now 9,400.", "0 G", 0.05),
        ("The meeting is ", "on the second of March", ", moved to April.", "0 G", 0.05),
        ("This clause ", "applies to all contractors", " was withdrawn.", "0.8 0 0 RG", 0.07),
    ]
    for before, struck, after, color, weight in cases:
        sheet.y -= size * 2
        x = ruled_text(sheet, before, MARGIN, sheet.y, size, None)
        end = ruled_text(sheet, struck, x, sheet.y, size, None)
        ruled_text(sheet, after, end, sheet.y, size, None)
        level = sheet.y + 0.27 * size
        _hline(sheet, x, end, level, weight * size, color)
        draft.check("struck", struck, group="strikethrough")
        draft.check("not_struck", after.strip(" ,."), group="strikethrough")
    # A struck table cell, and a rule through an empty cell.
    sheet.y -= size * 3
    for row, cells in enumerate([("Item", "Cost"), ("Bearings", "1,200"), ("Joints", "")]):
        y = sheet.y - row * size * 1.8
        ruled_text(sheet, cells[0], MARGIN, y, size, None)
        if cells[1]:
            end = ruled_text(sheet, cells[1], MARGIN + 150, y, size, None)
            if row == 1:
                level = y + 0.27 * size
                _hline(sheet, MARGIN + 150, end, level, 0.05 * size)
                draft.check("struck", cells[1], group="strikethrough")
        else:
            level = y + 0.27 * size
            _hline(sheet, MARGIN + 150, MARGIN + 190, level, 0.5)
    draft.check("not_struck", "Joints", group="strikethrough-lookalike")
    # An underline is not a strike.
    sheet.y -= size * 7
    end = ruled_text(sheet, "underlined but valid", MARGIN, sheet.y, size, None)
    level = sheet.y - 0.12 * size
    _hline(sheet, MARGIN, end, level, 0.05 * size)
    draft.check("not_struck", "underlined but valid", group="strikethrough-lookalike")


def _kerned_row(
    sheet: Sheet, cells: Sequence[str], xs: Sequence[float], y: float, size: float
) -> None:
    """One table row as one `TJ`, cells apart only by kerning (as pdfTeX
    writes `tabular`); no space characters."""
    parts = [literal(cells[0])]
    end = xs[0] + exact_width(cells[0], size)
    for cell, x in zip(cells[1:], xs[1:], strict=True):
        parts.append(f"{-(x - end) * 1000 / size:.0f}")
        parts.append(literal(cell))
        end = x + exact_width(cell, size)
    sheet.page.add(f"BT /F1 {size} Tf {xs[0]:.3f} {y:.3f} Td [{' '.join(parts)}] TJ ET")


_EMPLOYEES = [
    ["1", "Noa", "Bar", "2021-01-03", "60000", "NULL", "NULL"],
    ["2", "Yonatan", "Levi", "2021-02-01", "42000", "1", "1"],
    ["3", "Maya", "Cohen", "2021-02-15", "40000", "2", "1"],
    ["4", "Daniel", "Mizrahi", "2021-09-01", "32000", "3", "1"],
    ["5", "Shira", "Peretz", "2022-01-10", "30000", "4", "1"],
    ["8", "Itai", "Shapiro", "2022-06-12", "28000", "1", "2"],
    ["11", "Amit", "Golan", "2022-04-03", "24000", "2", "3"],
    ["18", "Tom", "Segal", "2024-12-01", "13000", "5", "17"],
    ["21", "Noam", "Biton", "2026-11-01", "17000", "1", "2"],
    ["22", "Rotem", "Hadad", "2026-11-01", "11000", "4", "5"],
]
_SCHEMA = [
    ["customer_id", "INT", "Primary key"],
    ["company_name", "VARCHAR(100)", "NOT NULL, UNIQUE"],
    ["country", "VARCHAR(50)", "NOT NULL"],
    ["industry", "VARCHAR(50)", ""],
    ["joined_date", "DATE", "NOT NULL"],
]


def kerned_tables(draft: Draft, rng: random.Random, text: Text) -> None:
    """Tables drawn one row per text object with cells apart only by
    kerning, modelled on a pdfTeX homework sheet: plain; a header whose
    names have underscores drawn as rules; scaled (`\resizebox`); a cell
    that wraps with a line-end hyphen; a table that runs onto the next
    page; a row whose first cell is split across text objects by an
    underscore rule."""
    number = int(draft.id.rsplit("-", 1)[1])
    sheet = Sheet(draft.builder)
    intro = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(intro, size=10.9)
    draft.check("present", intro)
    size = 10.9
    top = sheet.y - 20
    if number in (1, 2, 3, 5):
        header = (
            ["Id", "First", "Last", "Hired", "Salary", "Dept", "Manager"]
            if number == 1
            else [
                "emp_id",
                "first_name",
                "last_name",
                "hire_date",
                "salary",
                "dept_id",
                "manager_id",
            ]
        )
        xs = [MARGIN + offset for offset in (0, 40, 105, 175, 255, 320, 375)]
        rows = _EMPLOYEES * (3 if number == 5 else 1)
        scale = 0.77 if number == 3 else 1.0
        if scale != 1.0:
            sheet.page.add(
                f"q {scale} 0 0 {scale} {MARGIN * (1 - scale):.3f} {top * (1 - scale):.3f} cm"
            )
        y = top
        for column, cell in enumerate(header):
            ruled_text(sheet, cell, xs[column], y, size, OT1 if "_" in cell else None)
            group = "kerned-table-underscore" if "_" in cell else "kerned-table"
            draft.check("table", cell, row=0, col=column, group=group)
        page_rows = 22 if number == 5 else len(rows)
        for index, row in enumerate(rows[:page_rows], start=1):
            y = top - index * size * 1.35
            _kerned_row(sheet, row, xs, y, size)
            if index <= 10:
                for column, cell in enumerate(row):
                    draft.check("table", cell, row=index, col=column, group="kerned-table")
        if scale != 1.0:
            sheet.page.add("Q")
        if number == 5:
            rest = Sheet(draft.builder)
            for index, row in enumerate(rows[page_rows:]):
                _kerned_row(rest, row, xs, TOP - 20 - index * size * 1.35, size)
            first = rows[page_rows]
            for column, cell in enumerate(first):
                draft.check("table", cell, row=0, col=column, group="kerned-table-continued")
        return
    xs = [MARGIN, MARGIN + 130, MARGIN + 260]
    header = ["Column", "Type", "Constraints / notes"]
    for column, cell in enumerate(header):
        sheet.line(cell, xs[column], top, size, "bold")
        draft.check("table", cell, row=0, col=column, group="kerned-table")
    if number == 4:
        rows = [
            ["usage_id", "INT", "UNIQUE, NOT NULL"],
            ["customer_id", "INT", "NOT NULL, foreign key, ON DELETE CAS-", "CADE"],
            ["model_id", "INT", "NOT NULL, foreign key, ON DELETE RE-", "STRICT"],
            ["usage_date", "DATE", "NOT NULL"],
        ]
        y = top
        index = 0
        for row in rows:
            index += 1
            y -= size * 1.5
            ruled_text(sheet, row[0], xs[0], y, size, OT1)
            _kerned_row(sheet, row[1:3], xs[1:], y, size)
            whole = row[2][:-1] + row[3] if len(row) == 4 else row[2]
            if len(row) == 4:
                y -= size * 1.2
                sheet.line(row[3], xs[2], y, size)
            draft.check("table", row[0], row=index, col=0, group="kerned-table-underscore")
            draft.check("table", row[1], row=index, col=1, group="kerned-table")
            group = "kerned-table-hyphen" if len(row) == 4 else "kerned-table"
            draft.check("table", whole, row=index, col=2, group=group)
        return
    # Variant 6: rows without an underscore share one text object, moving
    # down with T*; "joined" ends that object, then the rule, then the rest.
    leading = size * 1.25
    plain = [row for row in _SCHEMA if "_" not in row[0]]
    parts = []
    for row in plain:
        cells = [row[0], row[1], row[2]] if row[2] else [row[0], row[1]]
        width_end = xs[0] + exact_width(cells[0], size)
        arr = [literal(cells[0])]
        for cell, x in zip(cells[1:], xs[1:], strict=False):
            arr.append(f"{-(x - width_end) * 1000 / size:.0f}")
            arr.append(literal(cell))
            width_end = x + exact_width(cell, size)
        parts.append(f"[{' '.join(arr)}] TJ")
    body = f" 0 {-leading:.3f} Td ".join(parts)
    # The first two rows (with underscores) are drawn on their own lines.
    for index, row in enumerate(_SCHEMA[:2], start=1):
        ruled_text(sheet, row[0], xs[0], top - index * leading, size, OT1)
        _kerned_row(sheet, row[1:], xs[1:], top - index * leading, size)
    start = top - 3 * leading
    joined_y = start - len(plain) * leading
    sheet.page.add(
        f"BT /F1 {size} Tf {xs[0]:.3f} {start:.3f} Td {body} 0 {-leading:.3f} Td (joined) Tj ET"
    )
    after = ruled_text(sheet, "_", xs[0] + exact_width("joined", size), joined_y, size, OT1)
    sheet.page.add(
        f"BT /F1 {size} Tf {after:.3f} {joined_y:.3f} Td [(date) "
        f"{-(xs[1] - after - exact_width('date', size)) * 1000 / size:.0f} (DATE) "
        f"{-(xs[2] - xs[1] - exact_width('DATE', size)) * 1000 / size:.0f} (NOT NULL)] TJ ET"
    )
    for index, row in enumerate(_SCHEMA, start=1):
        for column, cell in enumerate(row):
            group = "kerned-table-underscore" if "_" in cell else "kerned-table-split"
            draft.check("table", cell, row=index, col=column, group=group)


_STACKED_SCHEMAS = [
    (
        "department",
        "the departments of the company.",
        [
            ["dept_id", "INT", "Primary key"],
            ["name", "VARCHAR(50)", "NOT NULL, UNIQUE"],
            ["budget", "DECIMAL(12,2)", "NOT NULL, CHECK: budget at least 0"],
            ["location", "VARCHAR(50)", "DEFAULT 'Ramat Gan'"],
        ],
    ),
    (
        "employee",
        "the employees. The CEO has no department and no manager.",
        [
            ["emp_id", "INT", "Primary key"],
            ["first_name", "VARCHAR(30)", "NOT NULL"],
            ["email", "VARCHAR(100)", "NOT NULL, UNIQUE"],
            [
                "dept_id",
                "INT",
                "Foreign key to department(dept_id), ON DELETE SET NULL, ON UPDATE CASCADE",
            ],
            [
                "manager_id",
                "INT",
                "Foreign key to employee(emp_id), the employee's manager, ON DELETE SET NULL",
            ],
        ],
    ),
    (
        "api_usage",
        "how many tokens each customer used, per model and day.",
        [
            ["usage_id", "INT", "UNIQUE, AUTO_INCREMENT"],
            [
                "customer_id",
                "INT",
                "NOT NULL, foreign key to customer(customer_id), ON DELETE CASCADE",
            ],
            ["model_id", "INT", "NOT NULL, foreign key to ai_model(model_id), ON DELETE RESTRICT"],
            ["tokens", "INT", "NOT NULL, CHECK: tokens above 0"],
        ],
    ),
]
_STACKED_DATA = [
    (
        "department",
        [
            ["dept_id", "name", "budget", "location"],
            ["1", "Research", "2500000", "Ramat Gan"],
            ["2", "Engineering", "3000000", "Ramat Gan"],
            ["3", "Product", "900000", "Tel Aviv"],
            ["4", "Sales", "1200000", "Haifa"],
        ],
    ),
    (
        "employee",
        [
            ["emp_id", "first_name", "last_name", "hire_date", "salary", "dept_id", "manager_id"],
            *[row for row in _EMPLOYEES[:6]],
        ],
    ),
    (
        "customer",
        [
            ["customer_id", "company_name", "country", "joined_date"],
            ["1", "Galil Health", "Israel", "2022-02-10"],
            ["2", "Negev Logistics", "Israel", "2022-06-01"],
            ["3", "Nordic Freight", "Sweden", "2023-04-20"],
            ["4", "Andes Mining", "Chile", "2023-09-05"],
        ],
    ),
]


def stacked_ruled_tables(draft: Draft, rng: random.Random, text: Text) -> None:
    """Ruled tables stacked a caption apart, modelled on a pdfTeX homework
    sheet: each table's top, header and bottom rules, with the caption of
    the next one (`(b) employee - ...`) a row or two below, and every row
    one text object whose cells are apart by kerning only. Odd variants are
    column-definition tables whose constraints wrap onto a justified second
    line, hyphenated in some; even ones are data tables whose headers are
    wider than their columns, the columns as little as half an em apart.
    Variants 3 and 4 set the first column in a monospaced font as narrow as
    TeX's typewriter font."""
    number = int(draft.id.rsplit("-", 1)[1])
    sheet = Sheet(draft.builder)
    size = rng.choice([9.0, 10.0, 10.9])
    intro = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(intro, size=size)
    draft.check("present", intro)
    first_font = "mono" if number in (3, 4) else "regular"
    if number % 2:
        tables = [
            (
                f"({'abc'[i]}) {name}",
                f"- {about}",
                [["Column", "Type", "Constraints / notes"], *rows],
            )
            for i, (name, about, rows) in enumerate(_STACKED_SCHEMAS)
        ]
        gap = 1.1 * size
    else:
        tables = [
            (f"({'abc'[i]}) {name}", "", rows) for i, (name, rows) in enumerate(_STACKED_DATA)
        ]
        gap = rng.choice([0.55, 0.8, 1.1]) * size
    hyphenate = number in (1, 5)
    previous: str | None = None
    for caption, about, rows in tables:
        sheet.y -= size * 1.6
        end = ruled_text(sheet, caption, MARGIN, sheet.y, size, None)
        if about:
            sheet.line(about, end + 0.6 * size, sheet.y, size)
        whole_caption = f"{caption} {about}".strip()
        draft.check("not_table", whole_caption, group="stacked-caption")
        if previous is not None:
            draft.check("order", previous, other=whole_caption, group="stacked-caption")
        previous = rows[-1][0]
        _stacked_table(sheet, draft, rows, size, gap, first_font, hyphenate)
    sheet.y -= size * 1.2
    after = _paragraphs(rng, text, 1, 2)[0]
    sheet.paragraph(after, size=size)
    draft.check("present", after)


def _stacked_table(
    sheet: Sheet,
    draft: Draft,
    rows: Sequence[Sequence[str]],
    size: float,
    gap: float,
    first_font: str,
    hyphenate: bool,
) -> None:
    """One booktabs-style table at the cursor: columns as wide as their
    widest cell `gap` apart, a three-column table's last column a
    paragraph column its cells wrap in (justified, as TeX sets `p{}`)."""
    wrapping = len(rows[0]) == 3 and rows[0][0] == "Column"
    widths = [
        max(_tt_width(row[c], size, first_font if c == 0 else "regular") for row in rows)
        for c in range(len(rows[0]))
    ]
    if wrapping:
        widths[-1] = 17 * size
    xs = [MARGIN + 0.6 * size]
    for width in widths[:-1]:
        xs.append(xs[-1] + width + gap)
    right = xs[-1] + widths[-1] + 0.6 * size
    leading = size * 1.25
    top = sheet.y - size * 0.9
    sheet.rule(MARGIN, top, right, top)
    y = top - leading
    for index, row in enumerate(rows):
        if index == 1:
            mid = y + leading - size * 0.35 - leading * 0.5
            sheet.rule(MARGIN, mid, right, mid)
            y = mid - leading * 0.9
        cells = list(row)
        lines: list[tuple[str, float | None]] = [(cells[-1], None)]
        if wrapping and index:
            lines = _justified(cells[-1], widths[-1], size, hyphenate)
            cells[-1] = lines[0][0]
        _stacked_row(sheet, cells, xs, y, size, first_font, lines[0][1])
        for line, spacing in lines[1:]:
            y -= leading
            _stacked_row(sheet, [line], xs[-1:], y, size, "regular", spacing)
        for column, cell in enumerate(row):
            group = (
                "stacked-wrapped"
                if wrapping and index and column == 2 and len(lines) > 1
                else "stacked"
            )
            draft.check("table", cell, row=index, col=column, group=group)
        y -= leading
    bottom = y + leading - size * 0.4
    sheet.rule(MARGIN, bottom, right, bottom)
    sheet.y = bottom


def _justified(
    text: str, width: float, size: float, hyphenate: bool
) -> list[tuple[str, float | None]]:
    """`text` broken into lines `width` wide, each but the last with the
    space its word gaps stretch to (a line-end word hyphenated to fill it
    when `hyphenate`)."""
    space = exact_width(" ", size)
    lines: list[list[str]] = [[]]
    for word in text.split():
        line = lines[-1]
        natural = exact_width(" ".join([*line, word]), size)
        if not line or natural <= width:
            line.append(word)
            continue
        room = width - exact_width(" ".join(line), size) - space
        cut = next(
            (n for n in range(len(word) - 3, 2, -1) if exact_width(word[:n] + "-", size) <= room),
            None,
        )
        if hyphenate and word.isalpha() and cut is not None:
            line.append(word[:cut] + "-")
            lines.append([word[cut:]])
        else:
            lines.append([word])
    result: list[tuple[str, float | None]] = []
    for index, line in enumerate(lines):
        last = index == len(lines) - 1
        if last or len(line) < 2:
            result.append((" ".join(line), None))
            continue
        letters = sum(exact_width(word, size) for word in line)
        result.append((" ".join(line), (width - letters) / (len(line) - 1)))
    return result


TT_SCALE = 0.875
"""Courier narrowed to the width of TeX's typewriter font (0.525 em)."""


def _tt_width(text: str, size: float, font: str) -> float:
    return exact_width(text, size, font) * (TT_SCALE if font == "mono" else 1.0)


def _stacked_row(
    sheet: Sheet,
    cells: Sequence[str],
    xs: Sequence[float],
    y: float,
    size: float,
    first_font: str,
    spacing: float | None,
) -> None:
    """A row as pdfTeX draws one: a text object per font, cells apart by
    kerning; a justified cell's words apart by `spacing` (no space glyphs)."""
    fonts = [first_font, *["regular"] * (len(cells) - 1)]
    runs: list[tuple[str, list[int]]] = []
    for index, font in enumerate(fonts):
        if runs and runs[-1][0] == font:
            runs[-1][1].append(index)
        else:
            runs.append((font, [index]))
    for font, indices in runs:
        parts: list[str] = []
        end = xs[indices[0]]
        for index in indices:
            words = (
                cells[index].split(" ") if spacing and index == len(cells) - 1 else [cells[index]]
            )
            for number, word in enumerate(words):
                x = xs[index] if number == 0 else end + (spacing or 0.0)
                if parts:
                    # Tz scales the TJ adjustments as well as the glyphs.
                    scale = TT_SCALE if font == "mono" else 1.0
                    parts.append(f"{-(x - end) * 1000 / (size * scale):.0f}")
                parts.append(literal(word))
                end = x + _tt_width(word, size, font)
        name = FONTS[font][0]
        # Tz is text state: it outlasts the text object, so set it every time.
        narrow = f" {(TT_SCALE if font == 'mono' else 1.0) * 100:g} Tz"
        sheet.page.add(
            f"BT /{name} {size} Tf{narrow} {xs[indices[0]]:.3f} {y:.3f} Td"
            f" [{' '.join(parts)}] TJ ET"
        )


RECIPES: dict[str, Recipe] = {
    "article": article,
    "lists": lists,
    "columns": columns,
    "furniture": furniture,
    "tables": tables,
    "margin": margin,
    "slides": slides,
    "cjk": cjk,
    "rtl": rtl,
    "adversarial": adversarial,
    # Added in 0.7 (P004-T003); last, so the other recipes keep their files.
    "captions": captions,
    # Added in 0.7 (P004-T016).
    "booktabs": booktabs,
    # Added in 0.10 (P009-T002).
    "underscores": underscores,
    "underscore-lookalikes": underscore_lookalikes,
    "strikethrough": strikethrough,
    "kerned-tables": kerned_tables,
    "stacked-ruled-tables": stacked_ruled_tables,
}


def load_text(path: Path = TEXT) -> Text:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def generate(seed: int, out: Path) -> list[LayoutEntry]:
    """Write every layout document, its answer key and the manifest to `out`."""
    return write_recipes(RECIPES, "layout", seed, out, load_text())


def write_recipes(
    recipes: dict[str, Recipe], prefix: str, seed: int, out: Path, text: Text
) -> list[LayoutEntry]:
    """Write `VARIANTS` documents per recipe (ids `<prefix>-<recipe>-NN`), each
    with its answer key, and the manifest, to `out`. A seeded `TEST_VARIANTS`
    of each recipe's variants are the test split."""
    out.mkdir(parents=True, exist_ok=True)
    entries: list[LayoutEntry] = []
    for recipe_name, recipe in recipes.items():
        picker = random.Random(f"{seed}-{recipe_name}-split")
        test = set(picker.sample(range(1, VARIANTS + 1), TEST_VARIANTS))
        for number in range(1, VARIANTS + 1):
            doc_id = f"{prefix}-{recipe_name}-{number:02d}"
            draft = Draft(doc_id, PdfBuilder(doc_id))
            recipe(draft, random.Random(f"{seed}-{recipe_name}-{number}"), text)
            pdf = out / f"{doc_id}.pdf"
            pdf.write_bytes(draft.builder.to_bytes())
            key = {"id": doc_id, "checks": [check.to_json() for check in draft.checks]}
            (out / f"{doc_id}.json").write_text(
                json.dumps(key, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
            )
            split = "test" if number in test else "dev"
            entries.append(LayoutEntry(doc_id, pdf.name, recipe_name, split, sha256_file(pdf)))
    (out / MANIFEST_NAME).write_text(
        "".join(json.dumps(entry.to_json()) + "\n" for entry in entries), encoding="utf-8"
    )
    return entries


def load_manifest(directory: Path) -> list[LayoutEntry]:
    path = directory / MANIFEST_NAME
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entries.append(LayoutEntry(**json.loads(line)))
    return entries


def load_checks(directory: Path, entry: LayoutEntry) -> list[Check]:
    data = json.loads((directory / f"{entry.id}.json").read_text(encoding="utf-8"))
    return [Check.from_json(item) for item in data["checks"]]
