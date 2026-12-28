"""A small, deterministic PDF builder for synthetic benchmark documents.

It writes raw content-stream operators rather than going through a layout
library, because the point of the corpus is precise control over the
constructs detectors must handle (text colour, render mode, clipping,
optional content, font encodings). Every document is byte-for-byte
reproducible: pypdf's random file identifier is replaced by one derived from
the document's name.
"""

from __future__ import annotations

import hashlib
import io
import textwrap
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    ByteStringObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    IndirectObject,
    NameObject,
    NumberObject,
    PdfObject,
    TextStringObject,
)

PAGE_WIDTH = 612
PAGE_HEIGHT = 792
LEFT_MARGIN = 72
LINE_HEIGHT = 14
# Characters per line when wrapping 11 pt Helvetica across the text column.
WRAP_WIDTH = 80


def literal(text: str) -> str:
    """`text` as a PDF literal string in WinAnsi (cp1252) encoding."""
    encoded = text.encode("cp1252").decode("latin-1")
    escaped = encoded.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"({escaped})"


def hex_codes(codes: Iterable[int]) -> str:
    return "<" + "".join(f"{code:02X}" for code in codes) + ">"


def wrap(text: str, width: int = WRAP_WIDTH) -> list[str]:
    return textwrap.wrap(text, width) or [""]


def _utf16_hex(text: str) -> str:
    return text.encode("utf-16-be").hex().upper()


def _to_unicode_cmap(mapping: dict[int, str]) -> bytes:
    """A ToUnicode CMap stream body mapping single-byte codes to Unicode text."""
    entries = " ".join(f"<{code:02X}> <{_utf16_hex(text)}>" for code, text in mapping.items())
    return (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap "
        "/CMapName /Synthetic def 1 begincodespacerange <00> <FF> endcodespacerange "
        f"{len(mapping)} beginbfchar {entries} endbfchar "
        "endcmap CMapName currentdict /CMap defineresource pop end end"
    ).encode("ascii")


# Adobe glyph names for the characters the remapped font can show.
_GLYPH_NAMES = {
    " ": "space",
    ",": "comma",
    ".": "period",
    ":": "colon",
    ";": "semicolon",
    "-": "hyphen",
    "'": "quotesingle",
    "!": "exclam",
    "?": "question",
    "/": "slash",
    "(": "parenleft",
    ")": "parenright",
    "0": "zero",
    "1": "one",
    "2": "two",
    "3": "three",
    "4": "four",
    "5": "five",
    "6": "six",
    "7": "seven",
    "8": "eight",
    "9": "nine",
}


def glyph_name(char: str) -> str:
    if char.isascii() and char.isalpha():
        return char
    return _GLYPH_NAMES[char]


@dataclass
class Page:
    """One page being built: its content stream and the resources it uses."""

    operators: list[str] = field(default_factory=list)
    fonts: dict[str, IndirectObject] = field(default_factory=dict)
    xobjects: dict[str, IndirectObject] = field(default_factory=dict)
    ext_gstates: dict[str, IndirectObject] = field(default_factory=dict)
    properties: dict[str, IndirectObject] = field(default_factory=dict)
    color_spaces: dict[str, PdfObject] = field(default_factory=dict)
    crop_box: tuple[float, float, float, float] | None = None

    def add(self, *operators: str) -> None:
        self.operators.extend(operators)

    def text(
        self,
        lines: Sequence[str],
        *,
        x: float = LEFT_MARGIN,
        y: float,
        size: float = 11,
        font: str = "F1",
        state: str = "",
        leading: float = LINE_HEIGHT,
    ) -> None:
        """Draw `lines` top to bottom from baseline `y`, with `state` operators
        (colour, render mode, scaling...) set inside the text object."""
        shown = " T* ".join(f"{literal(line)} Tj" for line in lines)
        self.add(f"BT /{font} {size} Tf {leading} TL {state} {x} {y} Td {shown} ET")


class PdfBuilder:
    """Builds one PDF document. Call `page()` for pages, then `to_bytes()`."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.writer = PdfWriter()
        self.pages: list[Page] = []
        self._helvetica = self._add(
            DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                    NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
                }
            )
        )
        self._standard_fonts: dict[str, IndirectObject] = {"Helvetica": self._helvetica}
        self._ocgs: list[tuple[IndirectObject, bool]] = []
        self._annotations: dict[int, list[IndirectObject]] = {}
        self._bookmarks: list[str] = []
        self._attachments: list[tuple[str, bytes]] = []
        self._javascript: list[str] = []
        self._fields: list[IndirectObject] = []
        self._need_appearances = False

    def _add(self, obj: PdfObject) -> IndirectObject:
        return self.writer._add_object(obj)

    def _stream(self, data: bytes, entries: dict[str, PdfObject] | None = None) -> IndirectObject:
        stream = DecodedStreamObject()
        stream.set_data(data)
        for key, value in (entries or {}).items():
            stream[NameObject(key)] = value
        return self._add(stream)

    def page(self) -> Page:
        page = Page(fonts={"F1": self._helvetica})
        self.pages.append(page)
        return page

    # ------------------------------------------------------------- resources

    def standard_font(self, base: str) -> IndirectObject:
        """One of the standard 14 fonts (e.g. `Helvetica-Bold`), WinAnsi-encoded."""
        if base not in self._standard_fonts:
            self._standard_fonts[base] = self._add(
                DictionaryObject(
                    {
                        NameObject("/Type"): NameObject("/Font"),
                        NameObject("/Subtype"): NameObject("/Type1"),
                        NameObject("/BaseFont"): NameObject(f"/{base}"),
                        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
                    }
                )
            )
        return self._standard_fonts[base]

    def blank_font(
        self, chars: Sequence[str], width: int = 0
    ) -> tuple[IndirectObject, dict[str, int]]:
        """A Type3 font whose glyphs draw nothing and are `width`/1000 em wide
        (none by default), but whose ToUnicode map gives each code a real
        character. Text drawn with it is invisible on the page yet extracted
        as `chars`."""
        codes = {char: index for index, char in enumerate(dict.fromkeys(chars), start=1)}
        blank_glyph = self._stream(f"{width} 0 d0".encode("ascii"))
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type3"),
                NameObject("/FontBBox"): ArrayObject(
                    [NumberObject(0)] * 4
                    if not width
                    else [NumberObject(v) for v in (0, -200, width, 800)]
                ),
                NameObject("/FontMatrix"): ArrayObject(
                    [FloatObject(0.001), NumberObject(0), NumberObject(0)]
                    + [FloatObject(0.001), NumberObject(0), NumberObject(0)]
                ),
                NameObject("/CharProcs"): DictionaryObject({NameObject("/blank"): blank_glyph}),
                NameObject("/Encoding"): DictionaryObject(
                    {
                        NameObject("/Type"): NameObject("/Encoding"),
                        NameObject("/Differences"): ArrayObject(
                            [NumberObject(1)] + [NameObject("/blank")] * len(codes)
                        ),
                    }
                ),
                NameObject("/FirstChar"): NumberObject(1),
                NameObject("/LastChar"): NumberObject(len(codes)),
                NameObject("/Widths"): ArrayObject([NumberObject(width)] * len(codes)),
                NameObject("/Resources"): DictionaryObject(),
                NameObject("/ToUnicode"): self._stream(
                    _to_unicode_cmap({code: char for char, code in codes.items()})
                ),
            }
        )
        return self._add(font), codes

    def box_font(
        self, chars: Sequence[str], width: int = 1000
    ) -> tuple[IndirectObject, dict[str, int]]:
        """A Type3 font that draws every glyph as a filled box `width`/1000 em wide,
        with a ToUnicode map giving each code its character.

        For scripts the standard fonts can't draw (CJK, Hebrew, Arabic): the
        page shows ink where the text is and extraction gives the real text.
        The glyph names (`/g1`, `/g2`...) mean nothing, so no font check can
        mistake the font for a ToUnicode remapping."""
        codes = {char: index for index, char in enumerate(dict.fromkeys(chars), start=1)}
        if len(codes) > 250:
            raise ValueError("a box font holds at most 250 distinct characters")
        procs = DictionaryObject()
        for code in codes.values():
            glyph = f"{width} 0 0 0 {width} 800 d1 {width // 10} 0 {width * 8 // 10} 700 re f"
            procs[NameObject(f"/g{code}")] = self._stream(glyph.encode("ascii"))
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type3"),
                NameObject("/FontBBox"): ArrayObject(
                    [NumberObject(0), NumberObject(0), NumberObject(width), NumberObject(800)]
                ),
                NameObject("/FontMatrix"): ArrayObject(
                    [FloatObject(0.001), NumberObject(0), NumberObject(0)]
                    + [FloatObject(0.001), NumberObject(0), NumberObject(0)]
                ),
                NameObject("/CharProcs"): procs,
                NameObject("/Encoding"): DictionaryObject(
                    {
                        NameObject("/Type"): NameObject("/Encoding"),
                        NameObject("/Differences"): ArrayObject(
                            [NumberObject(1)] + [NameObject(f"/g{code}") for code in codes.values()]
                        ),
                    }
                ),
                NameObject("/FirstChar"): NumberObject(1),
                NameObject("/LastChar"): NumberObject(len(codes)),
                NameObject("/Widths"): ArrayObject([NumberObject(width)] * len(codes)),
                NameObject("/Resources"): DictionaryObject(),
                NameObject("/ToUnicode"): self._stream(
                    _to_unicode_cmap({code: char for char, code in codes.items()})
                ),
            }
        )
        return self._add(font), codes

    def remapped_font(self, shown: str, extracted: str) -> IndirectObject:
        """Helvetica whose code `i` draws the glyph of `shown[i]` but whose
        ToUnicode map says it is `extracted[i]`. Draw with codes 1..len(shown).
        When `shown == extracted` the font is honest."""
        if len(shown) != len(extracted) or len(shown) > 250:
            raise ValueError("shown and extracted text must have the same length (≤ 250)")
        encoding = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Encoding"),
                NameObject("/BaseEncoding"): NameObject("/WinAnsiEncoding"),
                NameObject("/Differences"): ArrayObject(
                    [NumberObject(1)] + [NameObject(f"/{glyph_name(char)}") for char in shown]
                ),
            }
        )
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): encoding,
                NameObject("/ToUnicode"): self._stream(
                    _to_unicode_cmap({index: char for index, char in enumerate(extracted, start=1)})
                ),
            }
        )
        return self._add(font)

    def bitmap_font(self, shown: str, extracted: str) -> IndirectObject:
        """A Type 3 font whose code `i` (1-based) draws a bitmap of `shown[i - 1]`
        and whose ToUnicode map says it is `extracted[i - 1]`. Its glyphs are
        named /g1, /g2..., so nothing but the picture says what each shows
        (only OCR can tell a remapping). When `shown == extracted` it is honest."""
        if len(shown) != len(extracted) or len(shown) > 250:
            raise ValueError("shown and extracted text must have the same length (≤ 250)")
        from PIL import Image, ImageDraw, ImageFont

        font_image = ImageFont.load_default(size=40)
        procs, images = DictionaryObject(), DictionaryObject()
        for index, char in enumerate(shown, start=1):
            glyph = Image.new("1", (30, 46), 1)
            ImageDraw.Draw(glyph).text((2, 2), char, fill=0, font=font_image)
            packed = glyph.tobytes()  # 1-bit rows, padded to whole bytes; 0 = black
            name = f"I{index}"
            images[NameObject(f"/{name}")] = self.image_mask(30, 46, packed)
            procs[NameObject(f"/g{index}")] = self._stream(
                f"600 0 0 -200 600 720 d1 q 600 0 0 920 0 -200 cm /{name} Do Q".encode("ascii")
            )
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type3"),
                NameObject("/FontBBox"): _rect(0, -200, 600, 720),
                NameObject("/FontMatrix"): _rect(0.001, 0, 0, 0.001, 0, 0),
                NameObject("/CharProcs"): procs,
                NameObject("/Encoding"): DictionaryObject(
                    {
                        NameObject("/Type"): NameObject("/Encoding"),
                        NameObject("/Differences"): ArrayObject(
                            [NumberObject(1)]
                            + [NameObject(f"/g{i}") for i in range(1, len(shown) + 1)]
                        ),
                    }
                ),
                NameObject("/FirstChar"): NumberObject(1),
                NameObject("/LastChar"): NumberObject(len(shown)),
                NameObject("/Widths"): ArrayObject([NumberObject(600)] * len(shown)),
                NameObject("/Resources"): DictionaryObject({NameObject("/XObject"): images}),
                NameObject("/ToUnicode"): self._stream(
                    _to_unicode_cmap({i: char for i, char in enumerate(extracted, start=1)})
                ),
            }
        )
        return self._add(font)

    def form(
        self, content: str, bbox: tuple[float, float, float, float] = (0, -200, 612, 792)
    ) -> IndirectObject:
        """A form XObject drawing `content`, with Helvetica available as /F1."""
        return self._stream(
            content.encode("latin-1"),
            {
                "/Type": NameObject("/XObject"),
                "/Subtype": NameObject("/Form"),
                "/BBox": _rect(*bbox),
                "/Resources": DictionaryObject(
                    {NameObject("/Font"): DictionaryObject({NameObject("/F1"): self._helvetica})}
                ),
            },
        )

    def gray_image(self, width: int, height: int, pixels: bytes) -> IndirectObject:
        """An 8-bit DeviceGray image XObject."""
        if len(pixels) != width * height:
            raise ValueError("pixel data doesn't match the image size")
        return self._stream(
            pixels,
            {
                "/Type": NameObject("/XObject"),
                "/Subtype": NameObject("/Image"),
                "/Width": NumberObject(width),
                "/Height": NumberObject(height),
                "/ColorSpace": NameObject("/DeviceGray"),
                "/BitsPerComponent": NumberObject(8),
            },
        )

    def image_mask(self, width: int, height: int, bits: bytes) -> IndirectObject:
        """A 1-bit stencil mask: painted in the current fill colour where a bit is 0."""
        return self._stream(
            bits,
            {
                "/Type": NameObject("/XObject"),
                "/Subtype": NameObject("/Image"),
                "/Width": NumberObject(width),
                "/Height": NumberObject(height),
                "/ImageMask": BooleanObject(True),
                "/BitsPerComponent": NumberObject(1),
            },
        )

    def gray_image_with_alpha(
        self, width: int, height: int, pixels: bytes, alpha: int
    ) -> IndirectObject:
        """A DeviceGray image with a soft mask of constant `alpha` (0-255)."""
        image = self.gray_image(width, height, pixels)
        mask = self._stream(
            bytes([alpha]) * width * height,
            {
                "/Type": NameObject("/XObject"),
                "/Subtype": NameObject("/Image"),
                "/Width": NumberObject(width),
                "/Height": NumberObject(height),
                "/ColorSpace": NameObject("/DeviceGray"),
                "/BitsPerComponent": NumberObject(8),
            },
        )
        stream = image.get_object()
        assert isinstance(stream, DecodedStreamObject)
        stream[NameObject("/SMask")] = mask
        return image

    def gstate(self, entries: dict[str, PdfObject]) -> IndirectObject:
        """An ExtGState with `entries` (e.g. `/BM`, `/SMask`)."""
        state = DictionaryObject({NameObject("/Type"): NameObject("/ExtGState")})
        for key, value in entries.items():
            state[NameObject(key)] = value
        return self._add(state)

    def luminosity_mask(self, gray: float) -> DictionaryObject:
        """A luminosity soft mask that is `gray` (0: fully transparent, 1: opaque) everywhere."""
        group = self._stream(
            f"{gray} g -1000 -1000 3000 3000 re f".encode("ascii"),
            {
                "/Type": NameObject("/XObject"),
                "/Subtype": NameObject("/Form"),
                "/BBox": _rect(-1000, -1000, 2000, 2000),
                "/Group": DictionaryObject(
                    {
                        NameObject("/S"): NameObject("/Transparency"),
                        NameObject("/CS"): NameObject("/DeviceGray"),
                    }
                ),
            },
        )
        return DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Mask"),
                NameObject("/S"): NameObject("/Luminosity"),
                NameObject("/G"): group,
            }
        )

    def lab_space(self) -> ArrayObject:
        return ArrayObject(
            [
                NameObject("/Lab"),
                DictionaryObject(
                    {
                        NameObject("/WhitePoint"): _rect(0.9505, 1.0, 1.089),
                        NameObject("/Range"): _rect(-100, 100, -100, 100),
                    }
                ),
            ]
        )

    def icc_space(self, profile: bytes, components: int = 3) -> ArrayObject:
        stream = self._stream(profile, {"/N": NumberObject(components)})
        return ArrayObject([NameObject("/ICCBased"), stream])

    def opacity(self, fill_alpha: float) -> IndirectObject:
        return self._add(
            DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/ExtGState"),
                    NameObject("/ca"): FloatObject(fill_alpha),
                }
            )
        )

    def layer(self, name: str, *, visible: bool) -> IndirectObject:
        """An optional content group, on or off in the default viewing configuration."""
        ocg = self._add(
            DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/OCG"),
                    NameObject("/Name"): TextStringObject(name),
                }
            )
        )
        self._ocgs.append((ocg, visible))
        return ocg

    # ------------------------------------------------- document-level parts

    def metadata(self, entries: dict[str, str]) -> None:
        self.writer.add_metadata(entries)

    def xmp(self, description: str) -> None:
        packet = (
            '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "<dc:description><rdf:Alt>"
            f'<rdf:li xml:lang="x-default">{_xml_escape(description)}</rdf:li>'
            "</rdf:Alt></dc:description>"
            "</rdf:Description></rdf:RDF></x:xmpmeta>"
            '<?xpacket end="w"?>'
        )
        self.writer._root_object[NameObject("/Metadata")] = self._stream(
            packet.encode("utf-8"),
            {"/Type": NameObject("/Metadata"), "/Subtype": NameObject("/XML")},
        )

    def text_annotation(self, page_index: int, contents: str, *, hidden: bool) -> None:
        annotation = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Text"),
                NameObject("/Rect"): _rect(520, 700, 540, 720),
                NameObject("/Contents"): TextStringObject(contents),
                NameObject("/F"): NumberObject(2 if hidden else 4),
            }
        )
        self._annotations.setdefault(page_index, []).append(self._add(annotation))

    def text_field(self, page_index: int, name: str, value: str, *, hidden: bool) -> None:
        widget = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Widget"),
                NameObject("/FT"): NameObject("/Tx"),
                NameObject("/T"): TextStringObject(name),
                NameObject("/V"): TextStringObject(value),
                NameObject("/Rect"): _rect(72, 80, 400, 100),
                NameObject("/F"): NumberObject(2 if hidden else 4),
            }
        )
        reference = self._add(widget)
        self._annotations.setdefault(page_index, []).append(reference)
        self.writer._root_object[NameObject("/AcroForm")] = DictionaryObject(
            {
                NameObject("/Fields"): ArrayObject([reference]),
                NameObject("/NeedAppearances"): BooleanObject(True),
            }
        )

    def annotation(
        self,
        page_index: int,
        subtype: str,
        rect: tuple[float, float, float, float],
        appearance: str | None,
        entries: dict[str, PdfObject] | None = None,
        *,
        flags: int = 4,
    ) -> IndirectObject:
        """An annotation of `subtype` (e.g. `/Stamp`) on a page, drawing the
        operators `appearance` as its normal appearance (None: none), in a
        form whose origin is the rect's lower-left corner."""
        x0, y0, x1, y1 = rect
        annotation = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject(subtype),
                NameObject("/Rect"): _rect(*rect),
                NameObject("/F"): NumberObject(flags),
            }
        )
        if appearance is not None:
            annotation[NameObject("/AP")] = DictionaryObject(
                {NameObject("/N"): self.form(appearance, (0, 0, x1 - x0, y1 - y0))}
            )
        for key, value in (entries or {}).items():
            annotation[NameObject(key)] = value
        reference = self._add(annotation)
        self._annotations.setdefault(page_index, []).append(reference)
        return reference

    def field(
        self,
        page_index: int,
        kind: str,
        name: str,
        rect: tuple[float, float, float, float],
        value: PdfObject,
        appearance: str | None,
        *,
        need_appearances: bool = False,
        entries: dict[str, PdfObject] | None = None,
    ) -> IndirectObject:
        """A form field widget (`kind` `/Tx`, `/Btn` or `/Ch`) with value
        `value` and an appearance drawing `appearance` (None: none, for a
        viewer to generate from the value)."""
        fields: dict[str, PdfObject] = {
            "/FT": NameObject(kind),
            "/T": TextStringObject(name),
            "/V": value,
            **(entries or {}),
        }
        reference = self.annotation(page_index, "/Widget", rect, appearance, fields)
        self._fields.append(reference)
        self._need_appearances = self._need_appearances or need_appearances
        return reference

    def bookmark(self, title: str) -> None:
        self._bookmarks.append(title)

    def attachment(self, name: str, data: bytes) -> None:
        self._attachments.append((name, data))

    def javascript(self, code: str) -> None:
        self._javascript.append(code)

    # ---------------------------------------------------------------- output

    def to_bytes(self) -> bytes:
        for index, page in enumerate(self.pages):
            pdf_page = self.writer.add_blank_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
            pdf_page[NameObject("/Resources")] = self._resources(page)
            pdf_page[NameObject("/Contents")] = self._stream(
                "\n".join(page.operators).encode("latin-1")
            )
            if page.crop_box is not None:
                pdf_page[NameObject("/CropBox")] = _rect(*page.crop_box)
            if self._annotations.get(index):
                pdf_page[NameObject("/Annots")] = ArrayObject(self._annotations[index])
        if self._fields:
            self.writer._root_object[NameObject("/AcroForm")] = DictionaryObject(
                {
                    NameObject("/Fields"): ArrayObject(self._fields),
                    NameObject("/NeedAppearances"): BooleanObject(self._need_appearances),
                    NameObject("/DR"): DictionaryObject(
                        {
                            NameObject("/Font"): DictionaryObject(
                                {NameObject("/F1"): self._helvetica}
                            )
                        }
                    ),
                    NameObject("/DA"): TextStringObject("/F1 11 Tf 0 g"),
                }
            )
        if self._ocgs:
            self.writer._root_object[NameObject("/OCProperties")] = DictionaryObject(
                {
                    NameObject("/OCGs"): ArrayObject([ocg for ocg, _ in self._ocgs]),
                    NameObject("/D"): DictionaryObject(
                        {
                            NameObject("/ON"): ArrayObject([o for o, on in self._ocgs if on]),
                            NameObject("/OFF"): ArrayObject([o for o, on in self._ocgs if not on]),
                        }
                    ),
                }
            )
        for title in self._bookmarks:
            self.writer.add_outline_item(title=title, page_number=0)
        for name, data in self._attachments:
            self.writer.add_attachment(name, data)
        if self._javascript:
            self.writer._root_object[NameObject("/OpenAction")] = DictionaryObject(
                {
                    NameObject("/S"): NameObject("/JavaScript"),
                    NameObject("/JS"): TextStringObject("\n".join(self._javascript)),
                }
            )
        identifier = ByteStringObject(hashlib.sha256(self.name.encode()).digest()[:16])
        self.writer._file_identifiers = ArrayObject([identifier, identifier])
        buffer = io.BytesIO()
        self.writer.write(buffer)
        return buffer.getvalue()

    def _resources(self, page: Page) -> DictionaryObject:
        resources = DictionaryObject()
        for key, entries in (
            ("/Font", page.fonts),
            ("/XObject", page.xobjects),
            ("/ExtGState", page.ext_gstates),
            ("/Properties", page.properties),
            ("/ColorSpace", page.color_spaces),
        ):
            if entries:
                resources[NameObject(key)] = DictionaryObject(
                    {NameObject(f"/{name}"): ref for name, ref in entries.items()}
                )
        return resources


def _rect(*values: float) -> ArrayObject:
    return ArrayObject([FloatObject(value) for value in values])


def _xml_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
