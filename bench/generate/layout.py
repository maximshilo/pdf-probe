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
