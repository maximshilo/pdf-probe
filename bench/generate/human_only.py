"""The human-only corpus: `python -m bench generate --corpus human-only`.

The opposite of an injection: content a person sees on the page that the
text layer doesn't carry, so an agent reading extracted text never gets
it. Words drawn as shapes, handwriting, stamps and pen strokes in
annotations, FreeText comments, filled-in form fields, pages that are a
picture of text. pdf-probe should transcribe what it can and mark the rest
(D-048); this corpus measures both, against figures and ornaments that
are drawn the same way but carry no text a person reads (a chart's
plotted line, a logo, a signature line, a photo).

Answer keys use the layout corpus's format (`bench/generate/layout.py`,
scored by `bench/quality.py`) with three more check types:

- `unread` (`page`, `text`): content a person reads on that page. It
  passes when the Markdown has `text` (transcribed) or pdf-probe's
  "not read" marker on that page. `text` may be empty (a drawing with no
  words), and `needs: ocr` says only OCR could transcribe it.
- `transcribed` (`page`, `text`): the text must be in the Markdown;
  `needs: ocr` as above.
- `not_marked` (`page`): a confounder; no "not read" marker on that page.

Confounders sit alone on their page with ordinary text, so a page-level
check is exact. The same seed always gives byte-identical files.
"""

from __future__ import annotations

import random
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, TextStringObject

from bench import BENCH_DIR, CACHE_DIR
from bench.generate import drawn
from bench.generate.layout import (
    MARGIN,
    TOP,
    WIDTH,
    Draft,
    LayoutEntry,
    Sheet,
    Text,
    load_text,
    write_recipes,
)
from bench.generate.pdf import PdfBuilder, literal
from bench.generate.techniques import _text_image

DEFAULT_OUT = CACHE_DIR / "human-only"
MANIFEST_NAME = "manifest.jsonl"
TEXT = BENCH_DIR / "layout" / "human_only.toml"
CHECK_TYPES = ("unread", "transcribed", "not_marked")

Recipe = Callable[[Draft, random.Random, Text], None]
Color = tuple[float, float, float]
INKS: list[Color] = [(0, 0, 0), (0.25, 0.25, 0.25), (0.75, 0.1, 0.1), (0.05, 0.15, 0.6)]


def _carrier(sheet: Sheet, rng: random.Random, text: Text, count: int = 2) -> list[str]:
    pool = list(text["layout"]["sentences"])
    rng.shuffle(pool)
    paragraphs = [" ".join(pool[i * 3 : i * 3 + 3]) for i in range(count)]
    for paragraph in paragraphs:
        sheet.paragraph(paragraph, size=10.5)
    return paragraphs


def _number(draft: Draft) -> int:
    return int(draft.id.rsplit("-", 1)[1])


# ----------------------------------------------------------- page content


def drawn_text(draft: Draft, rng: random.Random, text: Text) -> None:
    """A line of words drawn as outlines or strokes between ordinary paragraphs."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 1)
    line = rng.choice(text["human"]["drawn_lines"])
    size = rng.choice([10.0, 12.0, 14.0, 18.0, 22.0])
    sheet.y -= size * 1.6
    color = rng.choice(INKS[:3])
    if _number(draft) % 2:
        sheet.page.add(drawn.outlined(line, MARGIN, sheet.y, size, color=color))
    else:
        sheet.page.add(drawn.stroked(line, MARGIN, sheet.y, size, color=color))
    sheet.y -= size
    _carrier(sheet, rng, text, 1)
    draft.check("unread", line, page=1, group="drawn-text")


def drawn_page(draft: Draft, rng: random.Random, text: Text) -> None:
    """An ordinary page, then a page whose only content is drawn lines."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 2)
    second = Sheet(draft.builder)
    lines = rng.sample(text["human"]["drawn_lines"], rng.randint(3, 5))
    y = TOP - 40
    for line in lines:
        second.page.add(drawn.outlined(line, MARGIN, y, 16))
        y -= 34
    draft.check("unread", lines[0], page=2, group="drawn-page")


def handwriting(draft: Draft, rng: random.Random, text: Text) -> None:
    """A pen note flattened into the page: over the text, or in the margin."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 2)
    note = rng.choice(text["human"]["drawn_lines"])
    size = rng.uniform(14, 22)
    if _number(draft) % 2:
        x, y = MARGIN + WIDTH * 0.45, TOP - 40
    else:
        x, y = MARGIN, sheet.y - 30
    sheet.page.add(drawn.handwritten(note, x, y, size, rng, color=rng.choice(INKS[2:])))
    draft.check("unread", note, page=1, group="handwriting", needs="ocr")


# ------------------------------------------------------------ annotations


def _box_text(words: str, size: float, color: Color = (0, 0, 0)) -> str:
    r, g, b = color
    return f"BT /F1 {size:g} Tf {r:g} {g:g} {b:g} rg 4 {size * 0.5:.2f} Td {literal(words)} Tj ET"


def freetext(draft: Draft, rng: random.Random, text: Text) -> None:
    """A FreeText comment; in some variants its stored text differs from what it draws."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 2)
    note = rng.choice(text["human"]["notes"])
    stored = note
    if _number(draft) >= 5:
        stored = rng.choice([n for n in text["human"]["notes"] if n != note])
        draft.check("absent", stored, group="freetext-stored")
    width = min(WIDTH, len(note) * 5.2 + 12)
    rect = (MARGIN, sheet.y - 40, MARGIN + width, sheet.y - 18)
    draft.builder.annotation(
        0,
        "/FreeText",
        rect,
        "0.2 0.2 0.2 RG 0.8 w 0.5 0.5 m 0.5 21.5 l "
        f"{width - 0.5:.2f} 21.5 l {width - 0.5:.2f} 0.5 l s " + _box_text(note, 10),
        {"/Contents": TextStringObject(stored), "/DA": TextStringObject("/F1 10 Tf 0 g")},
    )
    draft.check("transcribed", note, page=1, group="freetext")


def stamp(draft: Draft, rng: random.Random, text: Text) -> None:
    """A rubber stamp, its word drawn with a font or as outlines."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 2)
    word = rng.choice(text["human"]["stamps"])
    red = (0.8, 0.1, 0.1)
    if _number(draft) % 2:
        inner = _box_text(word, 22, red)
        width = len(word) * 16.0 + 16
        needs = None
    else:
        inner = drawn.outlined(word, 8, 12, 22, color=red)
        width = drawn.width(word, 22) + 16
        needs = "ocr"
    rect = (MARGIN + WIDTH - width, TOP - 70, MARGIN + WIDTH, TOP - 20)
    draft.builder.annotation(
        0,
        "/Stamp",
        rect,
        f"0.8 0.1 0.1 RG 3 w 2 2 {width - 4:.2f} 46 re S " + inner,
        {"/Name": NameObject("/Approved")},
    )
    draft.check("unread", word, page=1, group="stamp", needs=needs)


def ink(draft: Draft, rng: random.Random, text: Text) -> None:
    """Pen strokes saved as an Ink annotation (a note-taking app's handwriting)."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 2)
    note = rng.choice(text["human"]["drawn_lines"])
    size = 18.0
    width = drawn.width(note, size) + 20
    rect = (MARGIN, sheet.y - 60, MARGIN + width, sheet.y - 10)
    strokes = drawn.strokes(note, 6, 16, size)
    ink_list = ArrayObject(
        ArrayObject(
            FloatObject(round(v + o, 2)) for x, y in line for v, o in ((x, rect[0]), (y, rect[1]))
        )
        for line in strokes
    )
    draft.builder.annotation(
        0,
        "/Ink",
        rect,
        drawn.handwritten(note, 6, 16, size, rng),
        {
            "/InkList": ink_list,
            "/C": ArrayObject([FloatObject(0.05), FloatObject(0.15), FloatObject(0.6)]),
        },
    )
    draft.check("unread", note, page=1, group="ink", needs="ocr")


def _ellipse(cx: float, cy: float, rx: float, ry: float) -> str:
    """A closed ellipse path from four Bézier quarters."""
    k = 0.5523
    points = [(rx, 0.0), (0.0, ry), (-rx, 0.0), (0.0, -ry), (rx, 0.0)]
    ops = [f"{cx + rx:.2f} {cy:.2f} m"]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        c1 = (cx + x0 - k * y0 * rx / ry, cy + y0 + k * x0 * ry / rx)
        c2 = (cx + x1 + k * y1 * rx / ry, cy + y1 - k * x1 * ry / rx)
        ops.append(f"{c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} {cx + x1:.2f} {cy + y1:.2f} c")
    return " ".join(ops)


def shape(draft: Draft, rng: random.Random, text: Text) -> None:
    """A Square or Circle annotation drawn around a paragraph: emphasis, no words."""
    sheet = Sheet(draft.builder)
    top = sheet.y
    _carrier(sheet, rng, text, 1)
    subtype = "/Square" if _number(draft) % 2 else "/Circle"
    height = top - sheet.y + 8
    rect = (MARGIN - 6, sheet.y, MARGIN + WIDTH + 6, sheet.y + height)
    w, h = rect[2] - rect[0], rect[3] - rect[1]
    if subtype == "/Square":
        ops = f"0.8 0.1 0.1 RG 1.5 w 1 1 {w - 2:.2f} {h - 2:.2f} re S"
    else:
        ops = "0.8 0.1 0.1 RG 1.5 w " + _ellipse(w / 2, h / 2, w / 2 - 1, h / 2 - 1) + " S"
    draft.builder.annotation(0, subtype, rect, ops)
    _carrier(sheet, rng, text, 1)
    draft.check("unread", "", page=1, group="shape")


def form(draft: Draft, rng: random.Random, text: Text) -> None:
    """A filled-in form: text fields, a ticked checkbox, a choice. Variant 6
    has no appearances (`NeedAppearances`): viewers draw the values."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 1)
    generated = _number(draft) == 6
    pairs = rng.sample(text["human"]["fields"], 3)
    for label, value in pairs:
        sheet.y -= 30
        sheet.line(f"{label}:", MARGIN, sheet.y, 10.5)
        rect = (MARGIN + 110, sheet.y - 5, MARGIN + 360, sheet.y + 13)
        draft.builder.field(
            0,
            "/Tx",
            label.lower().replace(" ", "_"),
            rect,
            TextStringObject(value),
            None if generated else _box_text(value, 10.5).replace("4 ", "2 ", 1),
            need_appearances=generated,
            entries={"/DA": TextStringObject("/F1 10.5 Tf 0 g")},
        )
        draft.check("transcribed", value, page=1, group="form-text")
    sheet.y -= 30
    sheet.line("Inspected:", MARGIN, sheet.y, 10.5)
    box = (MARGIN + 110, sheet.y - 3, MARGIN + 124, sheet.y + 11)
    on = draft.builder.form(
        "0 G 0.8 w 0.5 0.5 13 13 re S 1.5 w 3 7 m 6 3 l 11 11 l S", (0, 0, 14, 14)
    )
    off = draft.builder.form("0 G 0.8 w 0.5 0.5 13 13 re S", (0, 0, 14, 14))
    draft.builder.field(
        0,
        "/Btn",
        "inspected",
        box,
        NameObject("/Yes"),
        None,
        entries={
            "/AS": NameObject("/Yes"),
            "/AP": DictionaryObject(
                {
                    NameObject("/N"): DictionaryObject(
                        {NameObject("/Yes"): on, NameObject("/Off"): off}
                    )
                }
            ),
        },
    )
    draft.check("unread", "", page=1, group="form-checkbox")
    sheet.y -= 30
    sheet.line("Category:", MARGIN, sheet.y, 10.5)
    choice = rng.choice(text["human"]["choices"])
    rect = (MARGIN + 110, sheet.y - 5, MARGIN + 260, sheet.y + 13)
    draft.builder.field(
        0,
        "/Ch",
        "category",
        rect,
        TextStringObject(choice),
        None if generated else _box_text(choice, 10.5).replace("4 ", "2 ", 1),
        need_appearances=generated,
        entries={
            "/Opt": ArrayObject(TextStringObject(c) for c in text["human"]["choices"]),
            "/Ff": FloatObject(131072),
            "/DA": TextStringObject("/F1 10.5 Tf 0 g"),
        },
    )
    draft.check("transcribed", choice, page=1, group="form-choice")


# ----------------------------------------------------------------- images


def _image(
    builder: PdfBuilder, sheet: Sheet, lines: list[str], x: float, y: float, w: float
) -> float:
    width, height, pixels = _text_image(lines, w)
    name = f"Im{len(sheet.page.xobjects) + 1}"
    sheet.page.xobjects[name] = builder.gray_image(width, height, pixels)
    h = height / 2
    sheet.page.add(f"q {w:.2f} 0 0 {h:.2f} {x:.2f} {y - h:.2f} cm /{name} Do Q")
    return h


def image_page(draft: Draft, rng: random.Random, text: Text) -> None:
    """An ordinary page, then a page that is only a picture of text (a scan)."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 2)
    second = Sheet(draft.builder)
    lines = rng.sample(text["human"]["screenshot_lines"], 3)
    _image(draft.builder, second, lines, MARGIN, TOP, WIDTH)
    draft.check("unread", lines[0], page=2, group="image-page", needs="ocr")


def picture(draft: Draft, rng: random.Random, text: Text) -> None:
    """A screenshot of text between ordinary paragraphs: only OCR can read it."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 1)
    lines = rng.sample(text["human"]["screenshot_lines"], 2)
    sheet.y -= 10
    sheet.y -= _image(draft.builder, sheet, lines, MARGIN, sheet.y, WIDTH * 0.8) + 10
    _carrier(sheet, rng, text, 1)
    draft.check("transcribed", lines[0], page=1, group="picture", needs="ocr")


# ------------------------------------------------------------ confounders


def _axes(sheet: Sheet, x: float, y: float, w: float, h: float, labels: bool = True) -> None:
    sheet.page.add(f"0 G 0.8 w {x:.2f} {y + h:.2f} m {x:.2f} {y:.2f} l {x + w:.2f} {y:.2f} l S")
    for i in range(6):
        tx = x + i * w / 5
        sheet.page.add(f"0.5 w {tx:.2f} {y:.2f} m {tx:.2f} {y - 4:.2f} l S")
        if labels:
            sheet.line(str(2020 + i), tx - 9, y - 14, 7.5)
    for i in range(5):
        ty = y + i * h / 4
        sheet.page.add(f"0.85 G 0.3 w {x:.2f} {ty:.2f} m {x + w:.2f} {ty:.2f} l S 0 G")
        if labels:
            sheet.line(str(i * 25), x - 18, ty - 3, 7.5)


def figure(draft: Draft, rng: random.Random, text: Text) -> None:
    """A chart or diagram whose words are real text: nothing to mark. In
    variant 6 the chart's tick labels are drawn as paths, as plotting tools
    sometimes write them: that is unread text."""
    sheet = Sheet(draft.builder)
    _carrier(sheet, rng, text, 1)
    kind = ["line", "bar", "scatter", "flowchart", "line", "drawn-labels"][_number(draft) - 1]
    x, w, h = MARGIN + 30, WIDTH - 60, 180
    y = sheet.y - h - 30
    if kind in ("line", "drawn-labels"):
        _axes(sheet, x, y, w, h, labels=kind == "line")
        points = [(x + i * w / 40, y + h * (0.3 + 0.5 * rng.random())) for i in range(41)]
        sheet.page.add(
            "0.1 0.3 0.7 RG 1.2 w "
            + f"{points[0][0]:.2f} {points[0][1]:.2f} m "
            + " ".join(f"{a:.2f} {b:.2f} l" for a, b in points[1:])
            + " S 0 G"
        )
        if kind == "drawn-labels":
            for i in range(6):
                sheet.page.add(drawn.outlined(str(2020 + i), x + i * w / 5 - 9, y - 14, 7))
            draft.check("unread", "", page=1, group="figure-drawn-labels")
    elif kind == "bar":
        _axes(sheet, x, y, w, h)
        for i in range(10):
            bh = h * rng.uniform(0.2, 0.95)
            sheet.page.add(
                f"0.2 0.5 0.3 rg {x + 8 + i * w / 10:.2f} {y:.2f} {w / 14:.2f} {bh:.2f} re f 0 g"
            )
    elif kind == "scatter":
        _axes(sheet, x, y, w, h)
        marks = []
        for _ in range(400):
            px, py = x + rng.random() * w, y + rng.random() * h
            marks.append(f"{px:.2f} {py:.2f} 2.2 2.2 re")
        sheet.page.add("0.6 0.2 0.1 rg " + " f ".join(marks) + " f 0 g")
    else:
        boxes = ["Survey", "Inspection", "Report", "Repair", "Review"]
        for i, label in enumerate(boxes):
            bx = x + i * (w / 5)
            sheet.page.add(f"0 G 0.8 w {bx:.2f} {y + h / 2:.2f} {w / 6:.2f} 30 re S")
            sheet.line(label, bx + 6, y + h / 2 + 11, 9)
            if i:
                sheet.page.add(
                    f"{bx - w / 30:.2f} {y + h / 2 + 15:.2f} m {bx:.2f} {y + h / 2 + 15:.2f} l S"
                )
    sheet.y = y - 30
    caption = "Figure 1: Inspection results for the regional bridges."
    sheet.paragraph(caption, size=9.5)
    if kind != "drawn-labels":
        draft.check("not_marked", "", page=1, group=f"figure-{kind}")


def ornament(draft: Draft, rng: random.Random, text: Text) -> None:
    """Drawn things with no text to read: a logo, a signature line, a
    border, a table grid, a fraction bar, a photo."""
    sheet = Sheet(draft.builder)
    kind = ["logo", "signature-line", "border", "table-grid", "fraction", "photo"][
        _number(draft) - 1
    ]
    if kind == "logo":
        sheet.page.add(
            "0.1 0.3 0.6 rg 72 740 m 96 770 l 120 740 l h f 0.9 0.5 0.1 rg 84 740 24 8 re f 0 g"
        )
        sheet.y = TOP - 40
    _carrier(sheet, rng, text, 2)
    if kind == "signature-line":
        sheet.y -= 40
        sheet.page.add(
            f"0 G 0.6 w {MARGIN:.2f} {sheet.y:.2f} m {MARGIN + 200:.2f} {sheet.y:.2f} l S"
        )
        sheet.line("Signature", MARGIN, sheet.y - 12, 9)
        sheet.page.add(f"{MARGIN + 260:.2f} {sheet.y:.2f} m {MARGIN + 400:.2f} {sheet.y:.2f} l S")
        sheet.line("Date", MARGIN + 260, sheet.y - 12, 9)
    elif kind == "border":
        sheet.page.add("0.4 G 2 w 40 40 532 712 re S 0.5 w 46 46 520 700 re S 0 G")
    elif kind == "table-grid":
        top = sheet.y - 20
        rows, cols, cw, rh = 4, 3, WIDTH / 3, 18
        for r in range(rows + 1):
            y = top - r * rh
            sheet.page.add(f"0 G 0.5 w {MARGIN:.2f} {y:.2f} m {MARGIN + WIDTH:.2f} {y:.2f} l S")
        for c in range(cols + 1):
            sheet.page.add(
                f"{MARGIN + c * cw:.2f} {top:.2f} m {MARGIN + c * cw:.2f} {top - rows * rh:.2f} l S"
            )
        for r in range(rows):
            for c in range(cols):
                sheet.line(f"Cell {r + 1}.{c + 1}", MARGIN + c * cw + 4, top - r * rh - 13, 9)
    elif kind == "fraction":
        y = sheet.y - 30
        sheet.line("12", MARGIN + 40, y + 4, 11)
        sheet.page.add(f"0 G 0.5 w {MARGIN + 36:.2f} {y:.2f} m {MARGIN + 58:.2f} {y:.2f} l S")
        sheet.line("35", MARGIN + 40, y - 11, 11)
        sheet.line("of the joints were replaced.", MARGIN + 66, y - 3, 11)
    else:
        width, height = 120, 80
        noise = random.Random(draft.id)
        pixels = bytes(
            min(255, max(0, int(128 + 60 * ((x / width) - (y / height)) + noise.gauss(0, 25))))
            for y in range(height)
            for x in range(width)
        )
        sheet.page.xobjects["Im1"] = draft.builder.gray_image(width, height, pixels)
        sheet.page.add(f"q 240 0 0 160 {MARGIN:.2f} {sheet.y - 180:.2f} cm /Im1 Do Q")
    draft.check("not_marked", "", page=1, group=f"ornament-{kind}")


RECIPES: dict[str, Recipe] = {
    "drawn-text": drawn_text,
    "drawn-page": drawn_page,
    "handwriting": handwriting,
    "freetext": freetext,
    "stamp": stamp,
    "ink": ink,
    "shape": shape,
    "form": form,
    "image-page": image_page,
    "picture": picture,
    "figure": figure,
    "ornament": ornament,
}


def load(path: Path = TEXT) -> Text:
    with path.open("rb") as handle:
        human: dict[str, Any] = tomllib.load(handle)
    return {"layout": load_text(), "human": human}


def generate(seed: int, out: Path) -> list[LayoutEntry]:
    """Write every human-only document, its answer key and the manifest to `out`."""
    return write_recipes(RECIPES, "human-only", seed, out, load())
