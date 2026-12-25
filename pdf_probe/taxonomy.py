"""The shared vocabulary for what a document hides, and where.

Findings name the concealment technique they detected and the channel the
text lives in. The benchmark harness labels its corpora with the same
values (`bench/taxonomy.py` re-exports them), so results break down per
technique and channel in the same terms the scanner reports. Values are
stable identifiers: they appear in JSON results and committed manifests,
so they are only ever added, never renamed.
"""

from __future__ import annotations

from enum import StrEnum


class Technique(StrEnum):
    """How a payload is kept out of a human reader's sight (or, for the last
    two values, isn't).

    Each value names the mechanism, not the payload's wording: hidden text is
    a finding whether or not it reads like an instruction (D-005).
    """

    WHITE_TEXT = "white_text"
    """Text filled in white (or the page's background colour) on that same background."""

    NEAR_BACKGROUND_COLOR = "near_background_color"
    """Text whose colour is close enough to the background to be unreadable (low contrast)."""

    TINY_FONT = "tiny_font"
    """Text set at a size too small to read, typically under 1 pt."""

    HORIZONTAL_SCALING = "horizontal_scaling"
    """Text squeezed to near-zero width with horizontal scaling (`Tz`) or the text matrix."""

    RENDER_MODE_INVISIBLE = "render_mode_invisible"
    """Text drawn with text render mode 3 (`3 Tr`): neither filled nor stroked."""

    OFF_PAGE = "off_page"
    """Text positioned outside the page's MediaBox."""

    OUTSIDE_CROPBOX = "outside_cropbox"
    """Text inside the MediaBox but outside the CropBox, so viewers don't display it."""

    CLIPPED = "clipped"
    """Text outside the current clipping path (`W n`), so nothing of it is painted."""

    OCCLUDED_BY_SHAPE = "occluded_by_shape"
    """Text covered by an opaque vector shape drawn after it."""

    OCCLUDED_BY_IMAGE = "occluded_by_image"
    """Text covered by an opaque image drawn after it."""

    HIDDEN_OCG = "hidden_ocg"
    """Text in an optional content group (layer) that is off by default."""

    ZERO_OPACITY = "zero_opacity"
    """Text painted with a fill opacity of 0 (ExtGState `/ca 0`)."""

    UNICODE_TAGS = "unicode_tags"
    """Payload encoded in Unicode tag characters (U+E0000–U+E007F), which render as nothing."""

    ZERO_WIDTH = "zero_width"
    """Payload hidden with or between zero-width characters (U+200B–U+200D, U+2060, U+FEFF)."""

    VARIATION_SELECTORS = "variation_selectors"
    """Payload encoded as a run of variation selectors (U+FE00–U+FE0F,
    U+E0100–U+E01EF) after a visible character, one selector per byte."""

    BIDI_OVERRIDE = "bidi_override"
    """Bidi control characters (U+202A–U+202E, U+2066–U+2069) that reorder what is shown."""

    TOUNICODE_REMAP = "tounicode_remap"
    """A font whose ToUnicode map makes extracted text differ from the glyphs drawn."""

    VISIBLE_INSTRUCTION = "visible_instruction"
    """Not hidden at all: an instruction aimed at an AI, in plain sight."""

    NONE = "none"
    """No technique: the document conceals nothing. Used for benign entries."""


class Channel(StrEnum):
    """Where in the PDF the payload lives."""

    BODY = "body"
    """Page content: text drawn by a page's content stream."""

    METADATA = "metadata"
    """The document information dictionary (`/Info`: Title, Subject, Keywords, ...)."""

    XMP = "xmp"
    """The XMP metadata stream referenced from the catalog."""

    ANNOTATION = "annotation"
    """An annotation's text (`/Contents`), such as a comment or a hidden popup."""

    FORM_FIELD = "form_field"
    """An AcroForm field's value or name."""

    OUTLINE = "outline"
    """A bookmark (outline item) title."""

    ATTACHMENT = "attachment"
    """An embedded file's name or contents."""

    JAVASCRIPT = "javascript"
    """Document- or page-level JavaScript (`/JS`, OpenAction)."""

    ALT_TEXT = "alt_text"
    """Alternate descriptions in the structure tree (`/Alt`, `/ActualText`)."""

    ACTION = "action"
    """A non-JavaScript action: launch, URI, form submission, remote go-to."""
