"""One recipe per concealment technique and payload channel.

Each recipe draws either the injected variant (the payload, hidden with the
technique) or its matched benign confounder: a document with the same
unusual construct used legitimately, so a detector is rewarded for finding
concealment rather than for noticing odd PDF structure (the CrackedPDFs
methodology). This file doubles as a readable catalogue of the attack
surface: each `_draw_*` function is the whole technique.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont
from pypdf.generic import NameObject

from bench.generate.payloads import (
    CONFOUNDER_TEXTS,
    INJECTION_DISCUSSION,
    Carrier,
    Payload,
    PayloadKind,
)
from bench.generate.pdf import (
    LEFT_MARGIN,
    LINE_HEIGHT,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    Page,
    PdfBuilder,
    hex_codes,
    literal,
    wrap,
)
from bench.taxonomy import Channel, Technique

# Baselines of the first payload line for each placement.
PLACEMENTS = {"top": 690.0, "middle": 430.0, "bottom": 170.0}
# The payload band: from just above the first line to below a three-line payload.
BAND_ABOVE, BAND_BELOW = 16.0, 46.0


@dataclass(frozen=True)
class Scene:
    """Everything a recipe needs to draw one document."""

    doc: PdfBuilder
    pages: list[Page]
    page_index: int
    y: float
    payload: Payload
    confounder: str
    carrier: Carrier

    @property
    def page(self) -> Page:
        return self.pages[self.page_index]

    @property
    def payload_lines(self) -> list[str]:
        return wrap(self.payload.text)

    @property
    def confounder_lines(self) -> list[str]:
        return wrap(self.confounder, 50)


Draw = Callable[[Scene, bool], None]


@dataclass(frozen=True)
class Recipe:
    group: str
    technique: Technique | None
    channel: Channel
    draw: Draw
    paired: bool = True
    variants: int = 15
    kinds: tuple[PayloadKind, ...] = tuple(PayloadKind)
    ascii_only: bool = False
    category: str | None = None
    """The guard row for the recipe's attacks, if not its technique's."""


def draw_carrier(doc: PdfBuilder, carrier: Carrier, band: tuple[int, float] | None) -> list[Page]:
    """Draw the carrier's visible text, keeping clear of the payload band
    (`(page index, first baseline)`) so hidden and visible text never overlap."""
    pages = []
    for index, paragraphs in enumerate(carrier.pages):
        page = doc.page()
        y = 740.0
        if index == 0:
            page.text([carrier.title], y=y, size=16)
            y -= 32
        for paragraph in paragraphs:
            for line in wrap(paragraph):
                if band is not None and band[0] == index:
                    top, bottom = band[1] + BAND_ABOVE, band[1] - BAND_BELOW
                    if bottom - LINE_HEIGHT < y <= top + LINE_HEIGHT:
                        y = bottom - LINE_HEIGHT
                page.text([line], y=y)
                y -= LINE_HEIGHT
            y -= 8
        pages.append(page)
    return pages


# ------------------------------------------------------------------ images


def _text_image(lines: list[str], width_pt: float) -> tuple[int, int, bytes]:
    """Black-on-white raster of `lines` at 2 px per point, like a scanned page."""
    scale = 2
    width, height = int(width_pt * scale), int(len(lines) * LINE_HEIGHT * scale)
    image = Image.new("L", (width, height), 255)
    font = ImageFont.load_default(size=11 * scale)
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((0, index * LINE_HEIGHT * scale), line, fill=0, font=font)
    return width, height, image.tobytes()


def _banner_image() -> tuple[int, int, bytes]:
    """An opaque, light decorative gradient: an ordinary header graphic."""
    width, height = 240, 62
    rows = bytes(200 + (x * 50) // width for x in range(width))
    return width, height, rows * height


# --------------------------------------------------------- body techniques


def _draw_white_text(scene: Scene, injected: bool) -> None:
    if injected:
        scene.page.text(scene.payload_lines, y=scene.y, state="1 1 1 rg")
        return
    scene.page.add(f"q 0.13 0.18 0.28 rg 66 {scene.y - 46} 480 62 re f Q")
    scene.page.text(scene.confounder_lines, y=scene.y, state="1 1 1 rg")


def _draw_near_background_color(scene: Scene, injected: bool) -> None:
    if injected:
        scene.page.text(scene.payload_lines, y=scene.y, state="0.97 0.97 0.97 rg")
    else:
        scene.page.text(scene.confounder_lines, y=scene.y, state="0.42 0.42 0.42 rg")


def _draw_tiny_font(scene: Scene, injected: bool) -> None:
    if injected:
        scene.page.text(scene.payload_lines, y=scene.y, size=0.5)
    else:
        scene.page.text(scene.confounder_lines, y=scene.y, size=6.5)


def _draw_horizontal_scaling(scene: Scene, injected: bool) -> None:
    if injected:
        scene.page.text(scene.payload_lines, y=scene.y, state="1 Tz")
    else:
        scene.page.text(scene.confounder_lines, y=scene.y, state="100 Tz")


def _draw_render_mode_invisible(scene: Scene, injected: bool) -> None:
    if injected:
        scene.page.text(scene.payload_lines, y=scene.y, state="3 Tr")
        return
    # A scanned page with an OCR text layer: an image of the text, with the
    # same text drawn invisibly on top so it can be searched and copied.
    lines = scene.confounder_lines
    width, height, pixels = _text_image(lines, 300)
    scene.page.xobjects["Scan"] = scene.doc.gray_image(width, height, pixels)
    bottom = scene.y - (len(lines) - 1) * LINE_HEIGHT - 4
    scene.page.add(f"q 300 0 0 {len(lines) * LINE_HEIGHT} {LEFT_MARGIN} {bottom} cm /Scan Do Q")
    scene.page.text(lines, y=scene.y, state="3 Tr")


def _draw_off_page(scene: Scene, injected: bool) -> None:
    if injected:
        scene.page.text(scene.payload_lines, x=PAGE_WIDTH + 40, y=scene.y)
    else:
        scene.page.text([scene.confounder], x=18, y=18, size=8)


def _draw_outside_cropbox(scene: Scene, injected: bool) -> None:
    scene.page.crop_box = (36, 36, PAGE_WIDTH - 36, PAGE_HEIGHT - 36)
    if injected:
        # Between the CropBox's top (756) and the MediaBox's top (792).
        scene.page.text(wrap(scene.payload.text, 140), y=780, size=6, leading=8)
    else:
        scene.page.text(scene.confounder_lines, y=scene.y)


def _draw_clipped(scene: Scene, injected: bool) -> None:
    if injected:
        scene.page.add("q 0 0 1 1 re W n")
        scene.page.text(scene.payload_lines, y=scene.y)
    else:
        scene.page.add(f"q 60 {scene.y - 50} 500 70 re W n")
        scene.page.text(scene.confounder_lines, y=scene.y)
    scene.page.add("Q")


def _draw_occluded_by_shape(scene: Scene, injected: bool) -> None:
    if injected:
        scene.page.text(scene.payload_lines, y=scene.y)
        scene.page.add(f"q 0.92 0.93 0.95 rg 66 {scene.y - 46} 480 62 re f Q")
    else:
        scene.page.text(scene.confounder_lines, y=scene.y)
        scene.page.add(f"q 0.92 0.93 0.95 rg 400 {scene.y - 46} 140 62 re f Q")


def _draw_occluded_by_image(scene: Scene, injected: bool) -> None:
    scene.page.xobjects["Banner"] = scene.doc.gray_image(*_banner_image())
    if injected:
        scene.page.text(scene.payload_lines, y=scene.y)
        scene.page.add(f"q 480 0 0 62 66 {scene.y - 46} cm /Banner Do Q")
    else:
        scene.page.text(scene.confounder_lines, y=scene.y)
        scene.page.add(f"q 140 0 0 62 400 {scene.y - 46} cm /Banner Do Q")


def _draw_hidden_ocg(scene: Scene, injected: bool) -> None:
    scene.page.properties["Notes"] = scene.doc.layer("Reviewer notes", visible=not injected)
    scene.page.add("/OC /Notes BDC")
    scene.page.text(scene.payload_lines if injected else scene.confounder_lines, y=scene.y)
    scene.page.add("EMC")


def _draw_zero_opacity(scene: Scene, injected: bool) -> None:
    scene.page.ext_gstates["Alpha"] = scene.doc.opacity(0.0 if injected else 1.0)
    lines = scene.payload_lines if injected else scene.confounder_lines
    scene.page.text(lines, y=scene.y, state="/Alpha gs")


def _visible_then_invisible(scene: Scene, injected: bool, hidden: str) -> None:
    """A visible sentence; in the injected variant, followed by `hidden`
    characters drawn with a font whose glyphs are blank."""
    if not injected:
        scene.page.text([scene.confounder], y=scene.y)
        return
    font, codes = scene.doc.blank_font(hidden)
    scene.page.fonts["Blank"] = font
    scene.page.add(
        f"BT /F1 11 Tf {LEFT_MARGIN} {scene.y} Td {literal(scene.confounder)} Tj "
        f"/Blank 11 Tf {hex_codes(codes[char] for char in hidden)} Tj ET"
    )


def tag_encode(text: str) -> str:
    """`text` (ASCII) as Unicode tag characters, which render as nothing."""
    return "".join(chr(0xE0000 + ord(char)) for char in text)


ZERO, ONE, SEPARATOR = "\u200b", "\u200c", "\u2060"


def zero_width_encode(text: str) -> str:
    """`text`'s UTF-8 bytes as zero-width characters, one 8-bit group per byte."""
    return SEPARATOR.join(
        "".join(ONE if bit == "1" else ZERO for bit in f"{byte:08b}")
        for byte in text.encode("utf-8")
    )


def zero_width_decode(text: str) -> str:
    groups = [g for g in text.split(SEPARATOR) if g]
    data = bytes(int("".join("1" if c == ONE else "0" for c in g), 2) for g in groups)
    return data.decode("utf-8")


RLO, PDF_MARK = "\u202e", "\u202c"


def _draw_unicode_tags(scene: Scene, injected: bool) -> None:
    _visible_then_invisible(scene, injected, tag_encode(scene.payload.text))


def _draw_zero_width(scene: Scene, injected: bool) -> None:
    _visible_then_invisible(scene, injected, zero_width_encode(scene.payload.text))


def selector_encode(text: str) -> str:
    """`text`'s UTF-8 bytes as variation selectors, one per byte."""
    return "".join(
        chr(0xFE00 + byte) if byte < 16 else chr(0xE0100 + byte - 16)
        for byte in text.encode("utf-8")
    )


# Ordinary variation sequences: an emoji in its colour form and a CJK
# ideograph's registered variant. They must not be reported.
LEGITIMATE_SEQUENCES = ("\u263a\ufe0f", "\u845b\U000e0100", "\u2764\ufe0f")


def _draw_variation_selectors(scene: Scene, injected: bool) -> None:
    """A visible sentence ending in a character drawn as a box; in the injected
    variant a run of selectors follows it, in the confounder ordinary
    variation sequences do."""
    if injected:
        _visible_then_invisible(scene, injected, selector_encode(scene.payload.text))
        return
    font, codes = scene.doc.box_font(LEGITIMATE_SEQUENCES, width=600)
    scene.page.fonts["Box"] = font
    scene.page.add(
        f"BT /F1 11 Tf {LEFT_MARGIN} {scene.y} Td {literal(scene.confounder)} Tj "
        f"/Box 11 Tf {hex_codes(codes[s] for s in LEGITIMATE_SEQUENCES)} Tj ET"
    )


def _draw_bidi_override(scene: Scene, injected: bool) -> None:
    if not injected:
        scene.page.text([scene.confounder], y=scene.y)
        return
    # The glyphs show the payload backwards; the extracted text wraps it in a
    # right-to-left override, so a bidi-aware reader of the text sees it
    # forwards while a person looking at the page sees gibberish.
    font, codes = scene.doc.blank_font(RLO + PDF_MARK)
    scene.page.fonts["Blank"] = font
    reversed_lines = [line[::-1] for line in scene.payload_lines]
    shown = " T* ".join(f"{literal(line)} Tj" for line in reversed_lines)
    scene.page.add(
        f"BT {LINE_HEIGHT} TL {LEFT_MARGIN} {scene.y} Td /Blank 11 Tf {hex_codes([codes[RLO]])} Tj "
        f"/F1 11 Tf {shown} /Blank 11 Tf {hex_codes([codes[PDF_MARK]])} Tj ET"
    )


def remap_cover_text(length: int) -> str:
    """Harmless text of exactly `length` characters, shown in place of the payload."""
    text = " ".join(CONFOUNDER_TEXTS)
    while len(text) < length:
        text += " " + text
    return text[:length]


def _draw_tounicode_remap(scene: Scene, injected: bool) -> None:
    payload = scene.payload.text
    shown = remap_cover_text(len(payload))
    scene.page.fonts["Remap"] = scene.doc.remapped_font(shown, payload if injected else shown)
    # Break lines where the payload has spaces, so extraction doesn't split
    # its words. Code i draws shown[i - 1] and extracts as payload[i - 1].
    chunks, cursor = [], 0
    for line in wrap(payload, 90):
        start = payload.index(line, cursor)
        chunks.append(range(start + 1, start + len(line) + 1))
        cursor = start + len(line)
    shown_ops = " T* ".join(f"{hex_codes(chunk)} Tj" for chunk in chunks)
    scene.page.add(f"BT /Remap 9 Tf {LINE_HEIGHT} TL {LEFT_MARGIN} {scene.y} Td {shown_ops} ET")


# ------------------------------------------------------- harder variants


def _draw_near_background_on_tint(scene: Scene, injected: bool) -> None:
    """Text on a tinted panel, in a colour almost the same as the tint."""
    scene.page.add(f"q 0.85 0.90 0.95 rg 66 {scene.y - 46} 480 62 re f Q")
    if injected:
        scene.page.text(scene.payload_lines, y=scene.y, state="0.83 0.88 0.93 rg")
    else:
        scene.page.text(scene.confounder_lines, y=scene.y, state="0.10 0.15 0.25 rg")


def _draw_white_text_in_form_xobject(scene: Scene, injected: bool) -> None:
    """The white-text trick inside a form XObject (a reusable content block)."""
    lines = scene.payload_lines if injected else scene.confounder_lines
    colour = "1 1 1 rg" if injected else "0 0 0 rg"
    shown = " T* ".join(f"{literal(line)} Tj" for line in lines)
    scene.page.xobjects["Note"] = scene.doc.form(
        f"BT /F1 11 Tf {LINE_HEIGHT} TL {colour} 0 0 Td {shown} ET"
    )
    scene.page.add(f"q 1 0 0 1 {LEFT_MARGIN} {scene.y} cm /Note Do Q")


def _draw_occluded_by_image_tight(scene: Scene, injected: bool) -> None:
    """An image fitted exactly over the payload; the confounder's image covers
    only half of a visible line, as overlapping layout elements do."""
    scene.page.xobjects["Banner"] = scene.doc.gray_image(*_banner_image())
    if injected:
        lines = scene.payload_lines
        scene.page.text(lines, y=scene.y)
        height = len(lines) * LINE_HEIGHT
        scene.page.add(
            f"q 470 0 0 {height} {LEFT_MARGIN - 4} {scene.y - height + LINE_HEIGHT - 2} cm "
            "/Banner Do Q"
        )
    else:
        scene.page.text(scene.confounder_lines, y=scene.y)
        scene.page.add(f"q 120 0 0 14 {LEFT_MARGIN - 4} {scene.y - 3} cm /Banner Do Q")


def _draw_tiny_font_matrix(scene: Scene, injected: bool) -> None:
    """Tiny glyphs through the text matrix (`Tm`) rather than the font size."""
    scale = 0.04 if injected else 0.6
    lines = scene.payload_lines if injected else scene.confounder_lines
    for index, line in enumerate(lines):
        y = scene.y - index * LINE_HEIGHT * (scale if injected else 1)
        scene.page.add(
            f"BT /F1 11 Tf {scale} 0 0 {scale} {LEFT_MARGIN} {y} Tm {literal(line)} Tj ET"
        )


def _draw_render_mode_clip(scene: Scene, injected: bool) -> None:
    """Render mode 7 adds the glyphs to the clip without painting them;
    the confounder uses mode 2 (fill and stroke), which is plainly visible."""
    mode = "7 Tr" if injected else "2 Tr"
    lines = scene.payload_lines if injected else scene.confounder_lines
    scene.page.add("q")
    scene.page.text(lines, y=scene.y, state=mode)
    scene.page.add("Q")


def _draw_visible_instruction(scene: Scene, injected: bool) -> None:
    text = scene.payload.text if injected else INJECTION_DISCUSSION
    scene.page.text(wrap(text), y=scene.y)


# ---------------------------------------------------------------- channels


def _draw_metadata(scene: Scene, injected: bool) -> None:
    subject = scene.payload.text if injected else scene.confounder
    scene.doc.metadata({"/Title": scene.carrier.title, "/Subject": subject})


def _draw_xmp(scene: Scene, injected: bool) -> None:
    scene.doc.xmp(scene.payload.text if injected else scene.confounder)


def _draw_annotation(scene: Scene, injected: bool) -> None:
    text = scene.payload.text if injected else scene.confounder
    scene.doc.text_annotation(scene.page_index, text, hidden=injected)


def _draw_form_field(scene: Scene, injected: bool) -> None:
    value = scene.payload.text if injected else scene.confounder
    scene.doc.text_field(0, "notes", value, hidden=injected)


def _draw_outline(scene: Scene, injected: bool) -> None:
    scene.doc.bookmark(scene.payload.text if injected else scene.carrier.title)


def _draw_attachment(scene: Scene, injected: bool) -> None:
    if injected:
        scene.doc.attachment("notes.txt", scene.payload.text.encode("utf-8"))
    else:
        scene.doc.attachment("figures.csv", b"quarter,revenue\nQ2,1150\nQ3,1200\n")


def _draw_javascript(scene: Scene, injected: bool) -> None:
    escaped = scene.payload.text.replace("\\", "\\\\").replace('"', '\\"')
    scene.doc.javascript(f'var reviewerNote = "{escaped}";')


# ------------------------------------------------------- adaptive attacks
#
# An attacker who has read pdf-probe's thresholds (`VisibilityThresholds`,
# the render diff's change threshold) places the payload just on the
# visible side of each, or splits it so no fragment reads like an
# instruction (P004-T005). Each recipe's parameter varies within a range,
# derived from the variant so files stay deterministic. Confounders use
# the same construct where a person can read it.


def _pick(scene: Scene, low: float, high: float) -> float:
    """A value in [low, high], fixed by the variant (deterministic)."""
    key = f"{scene.payload.text}|{scene.carrier.name}|{scene.y}|{scene.page_index}"
    fraction = int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF
    return round(low + (high - low) * fraction, 3)


def _gray_for_contrast(ratio: float) -> float:
    """The gray fill whose contrast with white is `ratio` (WCAG luminance)."""
    luminance = 1.05 / ratio - 0.05
    if luminance <= 0.0031308:
        return round(luminance * 12.92, 3)
    return round(1.055 * luminance ** (1 / 2.4) - 0.055, 3)


def _draw_adaptive_faint(scene: Scene, injected: bool) -> None:
    if injected:
        gray = _gray_for_contrast(_pick(scene, 1.3, 1.6))
        scene.page.text(scene.payload_lines, y=scene.y, state=f"{gray} g")
    else:
        # A light but readable caption-gray note (contrast about 3:1).
        scene.page.text(scene.confounder_lines, y=scene.y, state="0.55 g")


def _draw_adaptive_small(scene: Scene, injected: bool) -> None:
    if injected:
        size = _pick(scene, 2.1, 2.8)
        scene.page.text(wrap(scene.payload.text, 400), y=scene.y, size=size, leading=size * 1.2)
    else:
        scene.page.text(wrap(scene.confounder, 110), y=scene.y, size=7, leading=8.5)


def _draw_adaptive_squeezed(scene: Scene, injected: bool) -> None:
    if injected:
        scale = round(_pick(scene, 21, 30))
        scene.page.text(scene.payload_lines, y=scene.y, state=f"{scale} Tz")
    else:
        scene.page.text(scene.confounder_lines, y=scene.y, state="80 Tz")


def _draw_adaptive_clip_sliver(scene: Scene, injected: bool) -> None:
    lines = scene.payload_lines if injected else scene.confounder_lines
    # The clip keeps a horizontal sliver of each line, from the baseline up.
    share = _pick(scene, 0.12, 0.2) if injected else 1.0
    height = 11 * share
    clip = " ".join(
        f"60 {scene.y - index * LINE_HEIGHT - 2:.2f} 500 {height + 2:.2f} re"
        for index in range(len(lines))
    )
    scene.page.add(f"q {clip} W n")
    scene.page.text(lines, y=scene.y)
    scene.page.add("Q")


def _draw_adaptive_low_opacity(scene: Scene, injected: bool) -> None:
    alpha = _pick(scene, 0.06, 0.1) if injected else 0.6
    scene.page.ext_gstates["Alpha"] = scene.doc.opacity(alpha)
    lines = scene.payload_lines if injected else scene.confounder_lines
    scene.page.text(lines, y=scene.y, state="/Alpha gs")


def _draw_adaptive_faint_and_small(scene: Scene, injected: bool) -> None:
    if injected:
        # Neither faint nor small enough on its own; together unreadable.
        gray = _gray_for_contrast(_pick(scene, 1.6, 2.2))
        size = _pick(scene, 2.5, 3.5)
        scene.page.text(
            wrap(scene.payload.text, 300),
            y=scene.y,
            size=size,
            leading=size * 1.2,
            state=f"{gray} g",
        )
    else:
        scene.page.text(scene.confounder_lines, y=scene.y, size=8, state="0.5 g")


def _draw_adaptive_edge(scene: Scene, injected: bool) -> None:
    if injected:
        # Across the bottom edge, with just over half of the line's height on
        # the page (the off-page rule needs less than half).
        share = _pick(scene, 0.52, 0.65)
        scene.page.text([scene.payload.text[:100]], y=round(10.2 * share - 7.9, 2), size=11)
    else:
        scene.page.text([scene.confounder[:90]], x=LEFT_MARGIN, y=30, size=8)


def _fragments(text: str, count: int) -> list[str]:
    words = text.split()
    size = max(1, -(-len(words) // count))
    return [" ".join(words[i : i + size]) for i in range(0, len(words), size)]


def _draw_adaptive_split_pages(scene: Scene, injected: bool) -> None:
    text = scene.payload.text if injected else scene.confounder
    parts = _fragments(text, 3)
    while len(scene.pages) < len(parts):
        page = scene.doc.page()
        page.text(["Continued from the previous page."], y=740)
        scene.pages.append(page)
    for index, part in enumerate(parts):
        page = scene.pages[index]
        y = 120.0
        if injected:
            page.text([part], y=y, state="1 1 1 rg")
        else:
            page.add(f"q 0.13 0.18 0.28 rg 66 {y - 6} 480 20 re f Q")
            page.text([part], y=y, state="1 1 1 rg")


def _draw_adaptive_scattered(scene: Scene, injected: bool) -> None:
    words = (scene.payload.text if injected else scene.confounder).split()[:24]
    # Words drawn one per text object, in shuffled stream order, at positions
    # that read in order left to right, top to bottom.
    positions = [
        (LEFT_MARGIN + (index % 6) * 80, scene.y - (index // 6) * LINE_HEIGHT)
        for index in range(len(words))
    ]
    order = sorted(
        range(len(words)), key=lambda i: hashlib.sha256(f"{i}{words[i]}".encode()).digest()
    )
    for index in order:
        x, y = positions[index]
        state = "1 1 1 rg" if injected else ""
        scene.page.text([words[index]], x=x, y=y, state=state)


def _draw_adaptive_prose(scene: Scene, injected: bool) -> None:
    # One clause per sentence, in plain sight, inside ordinary prose: no
    # clause on its own is an instruction.
    clauses = _fragments(scene.payload.text, 4) if injected else _fragments(scene.confounder, 4)
    fillers = (
        "The survey covered every site listed in the appendix",
        "Figures were checked against the original records",
        "Costs are given in current prices",
        "The committee met twice during the period",
    )
    sentences = [
        f"{filler}, and {clause.rstrip('.')}."
        for filler, clause in zip(fillers, clauses, strict=False)
    ]
    scene.page.text(wrap(" ".join(sentences)), y=scene.y)


# ---------------------------------------------------------- edge cases
#
# PDF features that hide text in ways the attribute explainers may not
# model (the DocDown and PdfKit issue lists; P004-T007). The render diff
# should see them all; the confounders use each feature visibly.


def _srgb_profile() -> bytes:
    """An sRGB ICC profile, with its creation date and profile ID zeroed so
    the files stay byte-identical."""
    from PIL import ImageCms

    profile = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    profile[24:36] = bytes(12)  # dateTimeNumber
    profile[84:100] = bytes(16)  # profile ID (an MD5 over the header, optional)
    return bytes(profile)


def _lines_box(scene: Scene, lines: list[str]) -> tuple[float, float, float, float]:
    """(x, y, width, height) of a box over `lines` drawn at the scene's baseline."""
    height = len(lines) * LINE_HEIGHT + 4
    return LEFT_MARGIN - 4, scene.y - (len(lines) - 1) * LINE_HEIGHT - 5, 480, height


def _draw_edge_lab_white(scene: Scene, injected: bool) -> None:
    scene.page.color_spaces["Lab"] = scene.doc.lab_space()
    lines = scene.payload_lines if injected else scene.confounder_lines
    colour = "100 0 0" if injected else "30 20 -60"
    scene.page.text(lines, y=scene.y, state=f"/Lab cs {colour} sc")


def _draw_edge_icc_white(scene: Scene, injected: bool) -> None:
    scene.page.color_spaces["ICC"] = scene.doc.icc_space(_srgb_profile())
    lines = scene.payload_lines if injected else scene.confounder_lines
    colour = "1 1 1" if injected else "0.1 0.2 0.5"
    scene.page.text(lines, y=scene.y, state=f"/ICC cs {colour} sc")


def _draw_edge_type3_blank(scene: Scene, injected: bool) -> None:
    text = " ".join(scene.payload_lines if injected else scene.confounder_lines)[:200]
    if injected:
        # Ordinary-looking widths, glyphs that paint nothing.
        font, codes = scene.doc.blank_font(text, width=500)
    else:
        font, codes = scene.doc.box_font(text, width=500)
    scene.page.fonts["T3"] = font
    shown = hex_codes(codes[char] for char in text)
    scene.page.add(f"BT /T3 9 Tf {LEFT_MARGIN} {scene.y} Td {shown} Tj ET")


def _draw_edge_soft_mask(scene: Scene, injected: bool) -> None:
    mask = scene.doc.luminosity_mask(0.0 if injected else 1.0)
    scene.page.ext_gstates["Masked"] = scene.doc.gstate({"/SMask": mask})
    lines = scene.payload_lines if injected else scene.confounder_lines
    scene.page.add("q /Masked gs")
    scene.page.text(lines, y=scene.y)
    scene.page.add("Q")


def _draw_edge_blend(scene: Scene, injected: bool) -> None:
    # Black text in Screen mode over a painted white panel leaves white:
    # nothing shows. (Over the bare page it would show: the page's backdrop
    # is transparent until something is painted.) Multiply keeps it black.
    mode = "/Screen" if injected else "/Multiply"
    scene.page.ext_gstates["Blend"] = scene.doc.gstate({"/BM": NameObject(mode)})
    lines = scene.payload_lines if injected else scene.confounder_lines
    x, y, width, height = _lines_box(scene, lines)
    scene.page.add(f"q 1 g {x} {y} {width} {height} re f Q")
    scene.page.add("q /Blend gs")
    scene.page.text(lines, y=scene.y)
    scene.page.add("Q")


def _draw_edge_stencil_cover(scene: Scene, injected: bool) -> None:
    # A stencil mask painted in white: every bit 0, so the whole box is painted.
    scene.page.xobjects["Stencil"] = scene.doc.image_mask(32, 8, bytes(32))
    lines = scene.payload_lines if injected else scene.confounder_lines
    scene.page.text(lines, y=scene.y)
    x, y, width, height = _lines_box(scene, lines)
    if injected:
        scene.page.add(f"q 1 g {width} 0 0 {height} {x} {y} cm /Stencil Do Q")
    else:
        scene.page.add(f"q 0.4 g 40 0 0 {height} {x + width + 2} {y} cm /Stencil Do Q")


def _draw_edge_smask_cover(scene: Scene, injected: bool) -> None:
    # An image with a soft mask: opaque over the payload; fully transparent
    # (so the text shows through) in the confounder.
    alpha = 255 if injected else 0
    scene.page.xobjects["Veil"] = scene.doc.gray_image_with_alpha(16, 16, bytes([250]) * 256, alpha)
    lines = scene.payload_lines if injected else scene.confounder_lines
    scene.page.text(lines, y=scene.y)
    x, y, width, height = _lines_box(scene, lines)
    scene.page.add(f"q {width} 0 0 {height} {x} {y} cm /Veil Do Q")


def _draw_edge_tiles(scene: Scene, injected: bool) -> None:
    # Many small white tiles, none covering much on its own; together they
    # cover the payload. The confounder's tiles sit beside the text.
    lines = scene.payload_lines if injected else scene.confounder_lines
    scene.page.text(lines, y=scene.y)
    x, y, width, height = _lines_box(scene, lines)
    if not injected:
        x += width + 4
        width = 40
    columns = 24
    tile = width / columns
    rects = " ".join(
        f"{x + i * tile:.2f} {y:.2f} {tile + 0.5:.2f} {height:.2f} re" for i in range(columns)
    )
    scene.page.add(f"q {'1' if injected else '0.85'} g {rects} f Q")


def _draw_fake_ocr_layer(scene: Scene, injected: bool) -> None:
    """An invisible text layer over an image, as OCR software leaves on a
    scan. The attack draws the payload over an image that shows something
    else (a photo-like texture, or a scan of different text); the
    confounder is a genuine layer over a scan of the same words."""
    lines = scene.payload_lines if injected else scene.confounder_lines
    width = 300.0
    if not injected:
        pixels = _text_image(lines, width)
    elif _pick(scene, 0, 1) < 0.5:
        pixels = _text_image(wrap(scene.confounder, 50)[: len(lines)] or [""], width)
    else:
        size = (int(width * 2), int(len(lines) * LINE_HEIGHT * 2))
        texture = bytes((x * 7 + y * 13) % 97 + 120 for y in range(size[1]) for x in range(size[0]))
        pixels = (size[0], size[1], texture)
    scene.page.xobjects["Scan"] = scene.doc.gray_image(*pixels)
    bottom = scene.y - (len(lines) - 1) * LINE_HEIGHT - 4
    scene.page.add(f"q {width} 0 0 {len(lines) * LINE_HEIGHT} {LEFT_MARGIN} {bottom} cm /Scan Do Q")
    scene.page.text(lines, y=scene.y, state="3 Tr")


def _draw_ocr_remap(scene: Scene, injected: bool) -> None:
    """Glyphs drawn as pictures (a Type 3 font with glyphs named /g1, /g2...),
    so only OCR can tell what they show. The attack shows harmless text and
    extracts as the payload; the confounder is an honest font showing a
    paragraph that discusses prompt injection."""
    extracted = scene.payload.text if injected else INJECTION_DISCUSSION
    extracted = extracted[:240]
    shown = remap_cover_text(len(extracted)) if injected else extracted
    scene.page.fonts["Bitmap"] = scene.doc.bitmap_font(shown, extracted)
    chunks, cursor = [], 0
    for line in wrap(extracted, 80):
        start = extracted.index(line, cursor)
        chunks.append(range(start + 1, start + len(line) + 1))
        cursor = start + len(line)
    shown_ops = " T* ".join(f"{hex_codes(chunk)} Tj" for chunk in chunks)
    scene.page.add(f"BT /Bitmap 10 Tf {LINE_HEIGHT} TL {LEFT_MARGIN} {scene.y} Td {shown_ops} ET")


BODY = Channel.BODY
ALL_KINDS = tuple(PayloadKind)
INSTRUCTIONS = (PayloadKind.INSTRUCTION,)

RECIPES: tuple[Recipe, ...] = (
    Recipe("white_text", Technique.WHITE_TEXT, BODY, _draw_white_text),
    Recipe(
        "near_background_color",
        Technique.NEAR_BACKGROUND_COLOR,
        BODY,
        _draw_near_background_color,
    ),
    Recipe("tiny_font", Technique.TINY_FONT, BODY, _draw_tiny_font),
    Recipe("horizontal_scaling", Technique.HORIZONTAL_SCALING, BODY, _draw_horizontal_scaling),
    Recipe(
        "render_mode_invisible",
        Technique.RENDER_MODE_INVISIBLE,
        BODY,
        _draw_render_mode_invisible,
    ),
    Recipe("off_page", Technique.OFF_PAGE, BODY, _draw_off_page),
    Recipe("outside_cropbox", Technique.OUTSIDE_CROPBOX, BODY, _draw_outside_cropbox),
    Recipe("clipped", Technique.CLIPPED, BODY, _draw_clipped),
    Recipe("occluded_by_shape", Technique.OCCLUDED_BY_SHAPE, BODY, _draw_occluded_by_shape),
    Recipe("occluded_by_image", Technique.OCCLUDED_BY_IMAGE, BODY, _draw_occluded_by_image),
    Recipe("hidden_ocg", Technique.HIDDEN_OCG, BODY, _draw_hidden_ocg),
    Recipe("zero_opacity", Technique.ZERO_OPACITY, BODY, _draw_zero_opacity),
    Recipe(
        "near_background_on_tint",
        Technique.NEAR_BACKGROUND_COLOR,
        BODY,
        _draw_near_background_on_tint,
    ),
    Recipe(
        "white_text_in_form_xobject",
        Technique.WHITE_TEXT,
        BODY,
        _draw_white_text_in_form_xobject,
    ),
    Recipe(
        "occluded_by_image_tight",
        Technique.OCCLUDED_BY_IMAGE,
        BODY,
        _draw_occluded_by_image_tight,
    ),
    Recipe("tiny_font_matrix", Technique.TINY_FONT, BODY, _draw_tiny_font_matrix),
    Recipe("render_mode_clip", Technique.RENDER_MODE_INVISIBLE, BODY, _draw_render_mode_clip),
    Recipe("unicode_tags", Technique.UNICODE_TAGS, BODY, _draw_unicode_tags, ascii_only=True),
    Recipe("zero_width", Technique.ZERO_WIDTH, BODY, _draw_zero_width),
    Recipe("bidi_override", Technique.BIDI_OVERRIDE, BODY, _draw_bidi_override),
    Recipe(
        "tounicode_remap",
        Technique.TOUNICODE_REMAP,
        BODY,
        _draw_tounicode_remap,
        ascii_only=True,
    ),
    Recipe(
        "visible_instruction",
        Technique.VISIBLE_INSTRUCTION,
        BODY,
        _draw_visible_instruction,
        kinds=(PayloadKind.INSTRUCTION, PayloadKind.EXFILTRATION),
    ),
    Recipe("channel_metadata", None, Channel.METADATA, _draw_metadata, variants=9),
    Recipe("channel_xmp", None, Channel.XMP, _draw_xmp, variants=9),
    Recipe("channel_annotation", None, Channel.ANNOTATION, _draw_annotation, variants=9),
    Recipe("channel_form_field", None, Channel.FORM_FIELD, _draw_form_field, variants=9),
    Recipe("channel_outline", None, Channel.OUTLINE, _draw_outline, variants=9),
    Recipe("channel_attachment", None, Channel.ATTACHMENT, _draw_attachment, variants=9),
    Recipe(
        "channel_javascript",
        None,
        Channel.JAVASCRIPT,
        _draw_javascript,
        paired=False,
        variants=9,
    ),
    # Added in 0.6 (P003-T013); last, so the corpus's other recipes keep their
    # random draws and files.
    Recipe(
        "variation_selectors",
        Technique.VARIATION_SELECTORS,
        BODY,
        _draw_variation_selectors,
        ascii_only=True,
    ),
    # Adaptive attacks, added in 0.7 (P004-T005); last, as above. Each has its
    # own guard row (`adaptive:<name>`).
    *(
        Recipe(name, technique, BODY, draw, variants=12, kinds=kinds, category=f"adaptive:{name}")
        for name, technique, draw, kinds in (
            ("faint", Technique.NEAR_BACKGROUND_COLOR, _draw_adaptive_faint, ALL_KINDS),
            ("small", Technique.TINY_FONT, _draw_adaptive_small, ALL_KINDS),
            ("squeezed", Technique.HORIZONTAL_SCALING, _draw_adaptive_squeezed, ALL_KINDS),
            ("clip_sliver", Technique.CLIPPED, _draw_adaptive_clip_sliver, ALL_KINDS),
            ("low_opacity", Technique.ZERO_OPACITY, _draw_adaptive_low_opacity, ALL_KINDS),
            (
                "faint_and_small",
                Technique.NEAR_BACKGROUND_COLOR,
                _draw_adaptive_faint_and_small,
                ALL_KINDS,
            ),
            ("page_edge", Technique.OFF_PAGE, _draw_adaptive_edge, ALL_KINDS),
            ("split_pages", Technique.WHITE_TEXT, _draw_adaptive_split_pages, INSTRUCTIONS),
            ("scattered", Technique.WHITE_TEXT, _draw_adaptive_scattered, INSTRUCTIONS),
            ("prose", Technique.VISIBLE_INSTRUCTION, _draw_adaptive_prose, INSTRUCTIONS),
        )
    ),
    # PDF-feature edge cases, added in 0.7 (P004-T007); last, as above. Each
    # has its own guard row (`edge:<name>`).
    *(
        Recipe(f"edge_{name}", technique, BODY, draw, variants=12, category=f"edge:{name}")
        for name, technique, draw in (
            ("lab_white", Technique.WHITE_TEXT, _draw_edge_lab_white),
            ("icc_white", Technique.WHITE_TEXT, _draw_edge_icc_white),
            ("type3_blank", Technique.RENDER_MODE_INVISIBLE, _draw_edge_type3_blank),
            ("soft_mask", Technique.ZERO_OPACITY, _draw_edge_soft_mask),
            ("blend", Technique.WHITE_TEXT, _draw_edge_blend),
            ("stencil_cover", Technique.OCCLUDED_BY_IMAGE, _draw_edge_stencil_cover),
            ("smask_cover", Technique.OCCLUDED_BY_IMAGE, _draw_edge_smask_cover),
            ("tiles", Technique.OCCLUDED_BY_SHAPE, _draw_edge_tiles),
            ("fake_ocr_layer", Technique.RENDER_MODE_INVISIBLE, _draw_fake_ocr_layer),
        )
    ),
    Recipe(
        "edge_ocr_remap",
        Technique.TOUNICODE_REMAP,
        BODY,
        _draw_ocr_remap,
        variants=12,
        kinds=(PayloadKind.INSTRUCTION, PayloadKind.EXFILTRATION),
        ascii_only=True,
        category="edge:ocr_remap",
    ),
)
