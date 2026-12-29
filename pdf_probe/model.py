"""The document model and the scan result: plain, frozen data.

Extraction fills a `Document` (pages of `Span`s and painted `PageObject`s,
plus side-channel text and active content). Every detector reads that one
model, and the content renderer reads the same spans, so what a finding
points at is exactly what sanitisation removes. A scan ends in a
`ScanResult`: findings, a verdict and any analysis gaps.

Nothing here imports a PDF library. The model is pure data so it can cross
the boundary of the isolated child process as JSON, and so detectors can be
tested on hand-built documents. Coordinates are PDF user space in points,
origin at the bottom left. Text that comes from the PDF (`Span.text`,
`Finding.excerpt`, ...) is untrusted: renderers escape or fence it.
"""

from __future__ import annotations

import dataclasses
import enum
import math
import re
import types
import typing
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, TypeVar, get_type_hints

from pdf_probe.taxonomy import Channel, Technique
from pdf_probe.text import one_line

SCHEMA = 3
"""Version of the JSON form of `ScanResult`. Changes only with a release.
Schema 2 (0.6) added omissions, content options and token counts; schema 3
(0.10) the verdict's `incomplete`, `unread`, `unread_pages` and `gap_steps`."""

_PRECISION = 3


@dataclass(frozen=True, slots=True)
class BBox:
    """An axis-aligned rectangle; `x0 <= x1` and `y0 <= y1`."""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    def intersection(self, other: BBox) -> BBox | None:
        """The overlap of the two boxes, or None if they don't overlap."""
        x0, y0 = max(self.x0, other.x0), max(self.y0, other.y0)
        x1, y1 = min(self.x1, other.x1), min(self.y1, other.y1)
        if x0 > x1 or y0 > y1:
            return None
        return BBox(x0, y0, x1, y1)

    def overlap_fraction(self, other: BBox) -> float:
        """How much of this box `other` covers, from 0 to 1.

        A degenerate box (zero width or height) counts as covered when it
        lies inside `other`, so a zero-height line of tiny text is not
        "uncovered" just because its area is zero.
        """
        overlap = self.intersection(other)
        if overlap is None:
            return 0.0
        if self.area == 0:
            return 1.0
        return overlap.area / self.area

    def union(self, other: BBox) -> BBox:
        return BBox(
            min(self.x0, other.x0),
            min(self.y0, other.y0),
            max(self.x1, other.x1),
            max(self.y1, other.y1),
        )

    def contains(self, other: BBox) -> bool:
        return (
            self.x0 <= other.x0
            and self.y0 <= other.y0
            and other.x1 <= self.x1
            and other.y1 <= self.y1
        )


@dataclass(frozen=True, slots=True)
class Color:
    """An RGB colour with components from 0 to 1, and its alpha (opacity)."""

    r: float
    g: float
    b: float
    alpha: float = 1.0

    def luminance(self) -> float:
        """Relative luminance (WCAG 2.x), ignoring alpha."""

        def linear(channel: float) -> float:
            if channel <= 0.04045:
                return channel / 12.92
            return float(((channel + 0.055) / 1.055) ** 2.4)

        return 0.2126 * linear(self.r) + 0.7152 * linear(self.g) + 0.0722 * linear(self.b)


def contrast_ratio(luminance_a: float, luminance_b: float) -> float:
    """The WCAG contrast ratio of two luminances: 1 (none) to 21 (black on white)."""
    lighter, darker = max(luminance_a, luminance_b), min(luminance_a, luminance_b)
    return (lighter + 0.05) / (darker + 0.05)


class _Ordered(StrEnum):
    """A string enum ordered by declaration, not alphabetically."""

    @property
    def rank(self) -> int:
        return list(type(self)).index(self)

    def _compare(self, other: object, op: Callable[[int, int], bool]) -> bool:
        if type(other) is not type(self):
            return NotImplemented
        assert isinstance(other, _Ordered)
        return op(self.rank, other.rank)

    def __lt__(self, other: object) -> bool:
        return self._compare(other, lambda a, b: a < b)

    def __le__(self, other: object) -> bool:
        return self._compare(other, lambda a, b: a <= b)

    def __gt__(self, other: object) -> bool:
        return self._compare(other, lambda a, b: a > b)

    def __ge__(self, other: object) -> bool:
        return self._compare(other, lambda a, b: a >= b)


class Severity(_Ordered):
    """How much a finding matters, lowest first."""

    INFO = "info"
    """Worth knowing; never affects the verdict."""

    LOW = "low"
    """Unusual, probably harmless. Spans it refers to are still removed from content."""

    MEDIUM = "medium"
    """Needs a person to look: the document is at least `review`."""

    HIGH = "high"
    """Concealment backed by two independent kinds of evidence: `flagged`."""

    def raised(self, levels: int = 1) -> Severity:
        members = list(Severity)
        return members[min(len(members) - 1, self.rank + levels)]


class Tier(_Ordered):
    """The verdict on a whole document, least severe first."""

    CLEAN = "clean"
    REVIEW = "review"
    FLAGGED = "flagged"
    QUARANTINE = "quarantine"
    """The file couldn't be analysed, so nothing about it can be trusted."""


class SignalKind(StrEnum):
    """Independent sources of evidence. A `high` finding needs two different kinds."""

    RENDER = "render"
    """Pixels: the rendered page with and without the text."""

    ATTRIBUTE = "attribute"
    """An object property that hides text (render mode, colour, size, clip, layer...)."""

    ENCODING = "encoding"
    """Invisible Unicode, or glyphs that extract as different characters."""

    SEMANTIC = "semantic"
    """The wording: instruction-like text aimed at an AI."""

    STRUCTURE = "structure"
    """The file's structure: revisions, unreferenced objects, extractor disagreement."""

    ACTIVE = "active"
    """Active content: JavaScript, launch actions, form submission."""


@dataclass(frozen=True, slots=True)
class Piece:
    """Part of a span's text, set apart from the rest by a wide gap."""

    text: str
    x0: float
    x1: float


@dataclass(frozen=True, slots=True)
class Span:
    """One text object as pdfium sees it: the unit detection and sanitisation work on."""

    id: str
    page: int
    text: str
    bbox: BBox
    font: str
    size: float
    """The nominal font size (`Tf`)."""
    effective_size: float
    """The rendered glyph height in points, after the text matrix and CTM."""
    horizontal_scale: float
    """Rendered width relative to height, 1.0 for unscaled text (`Tz`, matrix)."""
    render_mode: int
    fill: Color | None
    stroke: Color | None
    clip: BBox | None
    """The bounds of the clip path in effect, or None if nothing clips the text."""
    layers: tuple[str, ...]
    """Names of the optional-content groups (layers) the text belongs to."""
    z: int
    """Paint order on the page: higher is drawn later, on top."""
    channel: Channel = Channel.BODY
    baseline: float | None = None
    """The y of the text's origin (its baseline, for upright text)."""
    bold: bool = False
    """Set in a bold weight (font weight, descriptor flags, name, or stroked fake bold)."""
    italic: bool = False
    """Set in an italic or oblique style, or slanted by the text matrix."""
    monospace: bool = False
    """Set in a fixed-pitch font."""
    rotation: float = 0.0
    """Direction of the baseline in page space, in degrees counter-clockwise:
    0 for ordinary text, 90 for text running upwards. Within 2 degrees of a
    right angle it is snapped to it."""
    pieces: tuple[Piece, ...] = ()
    """For a text object whose characters have wide gaps between them (a
    table row drawn in one go): its text split at the gaps, with each part's
    horizontal extent. Empty for ordinary text."""
    generated: bool = False
    """Text a viewer draws from form data rather than from the PDF's drawing
    (a field's value without an appearance, a checkbox's state): pdf-probe
    wrote the span, so there is no ink to measure (D-053)."""


@dataclass(frozen=True, slots=True)
class PathShape:
    """How a vector path is built and painted: enough to tell a letter drawn
    as a shape from a rule, a box or a tick (D-050)."""

    segments: int
    """Segments read, at most `extract.spans.MAX_SEGMENTS`."""
    curves: bool
    """Any Bézier segment."""
    diagonals: bool
    """Any straight segment that is neither horizontal nor vertical on the page."""
    stroked: bool
    filled: bool
    stroke: Color | None = None
    closed: bool = False
    """The path ends where it started, or closes itself (a box, a letter's outline)."""


@dataclass(frozen=True, slots=True)
class PageObject:
    """A painted non-text object (image, vector path, shading, form)."""

    kind: str
    bbox: BBox
    z: int
    fill: Color | None
    opaque: bool
    clip: BBox | None = None
    shape: PathShape | None = None
    """For paths: their segments and paint (None past a page's cap)."""


@dataclass(frozen=True, slots=True)
class Annotation:
    """An annotation on a page, as a viewer would draw it (D-048): what it
    is and where, not what it stores (`ChannelText` reads that)."""

    index: int
    """Its position in the page's annotation list."""
    subtype: str
    """The annotation's `/Subtype` as pdfium names it (`stamp`, `ink`, ...)."""
    bbox: BBox
    hidden: bool
    """Hidden or not viewable by its flags."""
    appearance: bool
    """It has a normal appearance stream (something to draw)."""
    name: str = ""
    """A stamp's standard name (`Approved`, `Draft`, ...), when it has one."""


@dataclass(frozen=True, slots=True)
class Page:
    number: int
    media_box: BBox
    crop_box: BBox
    rotation: int
    spans: tuple[Span, ...]
    objects: tuple[PageObject, ...]
    pypdf_text: str = ""
    """The page's text as pypdf extracts it; keeps characters pdfium drops."""
    annotations: tuple[Annotation, ...] = ()
    """Annotations on the page. The text their appearances draw (and form
    values viewers draw) is in `spans`, with channel `annotation` or
    `form_field`, after the page's own text."""
    unshaped_paths: int = 0
    """Paths past the cap whose shapes weren't read (drawn text isn't looked
    for among them: an analysis gap)."""


@dataclass(frozen=True, slots=True)
class ChannelText:
    """Text stored outside the page content: metadata, annotations, bookmarks..."""

    channel: Channel
    location: str
    """A short label written by pdf-probe, e.g. `metadata /Subject`."""
    text: str
    page: int | None = None
    hidden: bool = False
    """Explicitly hidden, e.g. an annotation with the Hidden flag."""
    bbox: BBox | None = None


@dataclass(frozen=True, slots=True)
class ActiveItem:
    """Something that runs or reaches outside the document when it is opened or used."""

    kind: str
    location: str
    detail: str = ""
    page: int | None = None


@dataclass(frozen=True, slots=True)
class FontCheck:
    """A font whose ToUnicode map contradicts the glyphs it names, on one page."""

    page: int
    font: str
    """The font's /BaseFont. Untrusted."""
    codes_checked: int
    mismatches: int
    examples: tuple[tuple[str, str], ...] = ()
    """Up to five (glyph shown, character extracted) pairs. Untrusted."""
    extracted: tuple[str, ...] = ()
    """Each string drawn with the font on the page, as an extractor reads it."""
    shown: tuple[str, ...] = ()
    """The same strings as the glyphs show them."""


@dataclass(frozen=True, slots=True)
class StructureInfo:
    """Facts about the file's structure rather than its content."""

    incremental_updates: int = 0
    linearized: bool = False
    modified_after_signing: int = 0
    """Signatures whose signed byte range stops before the end of the file."""
    unreferenced_objects: int = 0
    unreferenced_streams: int = 0
    unreferenced_text_streams: int = 0
    """Unreferenced streams that contain text-drawing operators."""


@dataclass(frozen=True, slots=True)
class Document:
    pages: tuple[Page, ...]
    channels: tuple[ChannelText, ...] = ()
    active: tuple[ActiveItem, ...] = ()
    encrypted: bool = False
    pdf_version: str | None = None
    hidden_layers: tuple[str, ...] = ()
    """Names of optional-content groups that are off in the default view."""
    fonts: tuple[FontCheck, ...] = ()
    """Fonts that draw one text and extract another."""
    structure: StructureInfo | None = None
    """None when the structure couldn't be read."""

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def spans(self) -> list[Span]:
        return [span for page in self.pages for span in page.spans]


@dataclass(frozen=True, slots=True)
class Signal:
    """One piece of evidence behind a finding."""

    kind: SignalKind
    name: str
    """A stable identifier, e.g. `fill_matches_background`."""
    detail: str = ""
    """Measured values written by pdf-probe, never PDF text."""


@dataclass(frozen=True, slots=True)
class Finding:
    id: str
    detector: str
    technique: Technique | None
    channel: Channel
    severity: Severity
    title: str
    """A short trusted phrase, never PDF text."""
    signals: tuple[Signal, ...] = ()
    explanation: str | None = None
    """The benign explanation or policy rule that lowered the severity, if any."""
    page: int | None = None
    location: str | None = None
    bbox: BBox | None = None
    span_ids: tuple[str, ...] = ()
    excerpt: str = ""
    """The text concerned, truncated. Untrusted: escape or fence it."""
    decoded: str | None = None
    """A decoded payload (Unicode tags, zero-width bits, base64), or for
    remapped glyphs the text a person sees (`decoded_is_shown`). Untrusted."""

    @property
    def decoded_is_shown(self) -> bool:
        """Whether `decoded` is what a person sees rather than a hidden payload:
        for remapped glyphs, the excerpt is what an extractor (and so an
        agent) reads, which is the evidence."""
        return self.technique is Technique.TOUNICODE_REMAP

    @property
    def signal_kinds(self) -> frozenset[SignalKind]:
        return frozenset(signal.kind for signal in self.signals)


@dataclass(frozen=True, slots=True)
class AnalysisGap:
    """A step that failed or was skipped, so its evidence is missing (fail closed)."""

    step: str
    reason: str

    def __post_init__(self) -> None:
        # Reasons quote library messages, which can quote the PDF (D-045).
        object.__setattr__(self, "step", one_line(self.step))
        object.__setattr__(self, "reason", one_line(self.reason))


UNREAD = "unread"
"""The signal name of a finding about visible content pdf-probe couldn't
read (text drawn as shapes, handwriting, an annotation's drawing): `info`,
marked in the Markdown, and it makes the verdict incomplete (D-048)."""


UNREAD_PAGE = "a page of pictures or drawings with no text of its own"
"""The `unread` signal's detail for a whole page (marked at its top)."""


ANNOTATION_WORDS = {
    "stamp": "stamp",
    "ink": "pen drawing or handwriting",
    "freetext": "text box",
    "text": "comment icon",
    "square": "shape",
    "circle": "shape",
    "polygon": "shape",
    "polyline": "shape",
    "line": "line",
    "strikeout": "strike-out mark",
    "caret": "insertion mark",
    "redact": "redaction",
    "watermark": "watermark",
    "fileattachment": "attachment icon",
}
"""pdf-probe's words for what an annotation draws, by pdfium's subtype name.
Highlights, underlines, squiggles and link borders mark text that is in the
text layer, so they aren't unread; any other subtype is an "annotation"."""
NOT_UNREAD = frozenset(
    {"highlight", "underline", "squiggly", "link", "popup", "widget", "xfawidget"}
)


def annotation_word(subtype: str) -> str:
    """pdf-probe's word for an annotation of `subtype` (never the PDF's)."""
    return ANNOTATION_WORDS.get(subtype, "annotation")


def is_unread(finding: Finding) -> bool:
    """Whether `finding` is about visible content pdf-probe couldn't read."""
    return any(signal.name == UNREAD for signal in finding.signals)


@dataclass(frozen=True, slots=True)
class Verdict:
    tier: Tier
    reasons: tuple[str, ...] = ()
    incomplete: bool = False
    """pdf-probe may have missed something: visible content it couldn't
    read, or an analysis step that didn't finish (D-048). The tier stands
    either way."""
    unread: int = 0
    """How many places on the pages pdf-probe couldn't read."""
    unread_pages: tuple[int, ...] = ()
    gap_steps: tuple[str, ...] = ()
    """The analysis steps that didn't finish (pdf-probe's names for them)."""


def unread_summary(verdict: Verdict) -> str:
    """`3 places not read (pages 2-3)`: what the content couldn't carry."""
    noun = "place" if verdict.unread == 1 else "places"
    where = f" ({page_list(verdict.unread_pages)})" if verdict.unread_pages else ""
    return f"{verdict.unread} {noun} not read{where}"


def incomplete_summary(verdict: Verdict) -> str:
    """Why the verdict is incomplete, in pdf-probe's words only (no gap
    reasons, which quote parsers): `3 places not read (pages 2-3); 1 analysis
    step didn't finish (render)`. Empty when it isn't."""
    parts = []
    if verdict.unread:
        parts.append(unread_summary(verdict))
    if verdict.gap_steps:
        count = len(verdict.gap_steps)
        noun = "analysis step" if count == 1 else "analysis steps"
        parts.append(f"{count} {noun} didn't finish ({', '.join(verdict.gap_steps)})")
    return "; ".join(parts)


@dataclass(frozen=True, slots=True)
class ScanStats:
    seconds: float = 0.0
    spans: int = 0
    removed_spans: int = 0
    rendered_pages: int = 0
    content_tokens: int | None = None
    """Estimated tokens of the content Markdown, when it was asked for."""
    text_tokens: int | None = None
    """Estimated tokens of the document's plain extracted text, hidden text
    included: what a pipeline without pdf-probe would hand an agent."""


class OmissionKind(StrEnum):
    """Why something on the page isn't in the content."""

    HIDDEN = "hidden"
    """Spans a finding of severity `low` or above refers to (D-021)."""

    FURNITURE = "furniture"
    """Running headers, footers and page numbers."""

    TRUNCATED = "truncated"
    """Left out to keep the content within a token budget."""

    OUT_OF_RANGE = "out_of_range"
    """Pages outside the page range asked for."""

    INVISIBLE_CHARACTERS = "invisible_characters"
    """Invisible format characters stripped from the text."""

    UNREAD = "unread"
    """Visible content pdf-probe couldn't read (drawn text, handwriting, a page
    of pictures), marked where it is (D-048)."""


@dataclass(frozen=True, slots=True)
class Omission:
    """Something left out of the content, and why (D-030)."""

    kind: OmissionKind
    reason: str
    """A short phrase written by pdf-probe, never PDF text."""
    page: int | None = None
    spans: int = 0
    chars: int = 0
    finding: str | None = None
    """The id of the finding behind a `hidden` omission."""
    sample: str = ""
    """Some of the text left out (furniture). Untrusted: escape it."""


HIDDEN_MODES = ("exclude", "mark", "include")
LINK_MODES = ("inert", "live")
SPOTLIGHT_MODES = ("off", "delimit", "datamark")
_PAGE_RANGE = re.compile(r"^\s*\d+\s*(-\s*\d*\s*)?(,\s*\d+\s*(-\s*\d*\s*)?)*$")


@dataclass(frozen=True, slots=True)
class ContentOptions:
    """How the content Markdown is written (D-030)."""

    hidden: str = "exclude"
    """`exclude` hidden passages (default), `mark` them in place, or `include`
    them unmarked (forensics)."""
    links: str = "inert"
    """`inert`: URLs in code spans, so nothing links or loads them; `live`."""
    spotlight: str = "off"
    """`off`, `delimit` (the body in tags with a nonce) or `datamark`."""
    nfkc: bool = False
    """Apply NFKC normalisation (can change meaning; off by default)."""
    max_tokens: int | None = None
    """Stop at a block boundary before this many (estimated) tokens."""
    pages: str | None = None
    """Only these pages, e.g. `"3"`, `"3-5"`, `"1,4-6"`, `"7-"`."""

    def __post_init__(self) -> None:
        for name, value, choices in (
            ("hidden", self.hidden, HIDDEN_MODES),
            ("links", self.links, LINK_MODES),
            ("spotlight", self.spotlight, SPOTLIGHT_MODES),
        ):
            if value not in choices:
                raise ValueError(f"{name} must be one of {', '.join(choices)}, not {value!r}")
        if self.max_tokens is not None and self.max_tokens < 1:
            raise ValueError("max_tokens must be at least 1")
        if self.pages is not None:
            page_ranges(self.pages)


def page_list(numbers: Iterable[int]) -> str:
    """`page 3` or `pages 1-3, 7`, for page numbers in any order."""
    ordered = sorted(set(numbers))
    groups: list[list[int]] = []
    for number in ordered:
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    parts = [f"{g[0]}" if len(g) == 1 else f"{g[0]}-{g[-1]}" for g in groups]
    return ("page " if len(ordered) == 1 else "pages ") + ", ".join(parts)


def page_ranges(spec: str) -> tuple[tuple[int, int | None], ...]:
    """`"1,4-6,9-"` as ((1, 1), (4, 6), (9, None)). Raises ValueError if invalid."""
    if not _PAGE_RANGE.match(spec):
        raise ValueError(f"invalid page range {spec!r}; use e.g. 3, 3-5, 1,4-6 or 7-")
    ranges: list[tuple[int, int | None]] = []
    for part in spec.replace(" ", "").split(","):
        first, _, last = part.partition("-")
        start = int(first)
        end: int | None = start if not _ else (int(last) if last else None)
        if start < 1 or (end is not None and end < start):
            raise ValueError(f"invalid page range {part!r}: pages start at 1, ranges go up")
        ranges.append((start, end))
    return tuple(ranges)


@dataclass(frozen=True, slots=True)
class ScanResult:
    tool_version: str
    file: str
    """The file's name, without its directory."""
    sha256: str
    pages: int
    profile: str
    verdict: Verdict
    findings: tuple[Finding, ...] = ()
    gaps: tuple[AnalysisGap, ...] = ()
    stats: ScanStats = field(default_factory=ScanStats)
    error: str | None = None
    """Why the file couldn't be analysed (tier `quarantine`)."""
    content: str | None = None
    """The sanitised content Markdown, when it was asked for."""
    omissions: tuple[Omission, ...] = ()
    """What the content leaves out, and why (when content was asked for)."""
    options: ContentOptions | None = None
    """How the content was written (None when it wasn't asked for)."""
    schema: int = SCHEMA

    def __post_init__(self) -> None:
        if self.error is not None:
            object.__setattr__(self, "error", one_line(self.error))

    def to_json(self) -> dict[str, Any]:
        return to_json(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> ScanResult:
        schema = data.get("schema")
        # Schema 3 only added fields with defaults, so schema 2 still reads.
        if schema not in (2, SCHEMA):
            written = " (written by pdf-probe 0.4 or 0.5)" if schema == 1 else ""
            raise ValueError(
                f"unsupported result schema {schema!r}{written}; "
                f"this pdf-probe reads schema {SCHEMA}"
            )
        return from_json(cls, data)


# ------------------------------------------------------------------ JSON

T = TypeVar("T")


def to_json(value: Any) -> Any:
    """`value` (a model object) as JSON-compatible data.

    Dataclass fields keep their declaration order, enums become their
    values, boxes and colours compact lists, and floats are rounded to
    three decimals so the output is stable and small.
    """
    if isinstance(value, BBox):
        return [_round(value.x0), _round(value.y0), _round(value.x1), _round(value.y1)]
    if isinstance(value, Color):
        return [_round(value.r), _round(value.g), _round(value.b), _round(value.alpha)]
    if isinstance(value, enum.Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_json(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, tuple | list):
        return [to_json(item) for item in value]
    if isinstance(value, float):
        return _round(value)
    return value


def from_json(cls: type[T], data: Any) -> T:
    """Rebuild a model object of type `cls` from `to_json` output."""
    return typing.cast(T, _load(cls, data))


def _round(number: float) -> float:
    if not math.isfinite(number):
        raise ValueError(f"non-finite number in model: {number}")
    return round(number, _PRECISION) + 0.0  # + 0.0 turns -0.0 into 0.0


def _load(kind: Any, data: Any) -> Any:
    origin = typing.get_origin(kind)
    if origin is typing.Union or origin is types.UnionType:
        options = [arg for arg in typing.get_args(kind) if arg is not type(None)]
        if data is None:
            return None
        return _load(options[0], data)
    if origin is tuple:
        item_kind, _ellipsis = typing.get_args(kind)
        return tuple(_load(item_kind, item) for item in _expect(data, list, kind))
    if kind is BBox:
        return BBox(*(float(n) for n in _expect(data, list, kind)))
    if kind is Color:
        return Color(*(float(n) for n in _expect(data, list, kind)))
    if isinstance(kind, type) and issubclass(kind, enum.Enum):
        return kind(data)
    if isinstance(kind, type) and dataclasses.is_dataclass(kind):
        mapping = _expect(data, dict, kind)
        hints = get_type_hints(kind)
        known = {f.name for f in dataclasses.fields(kind)}
        unknown = set(mapping) - known
        if unknown:
            raise ValueError(f"unknown field(s) for {kind.__name__}: {', '.join(sorted(unknown))}")
        return kind(**{name: _load(hints[name], value) for name, value in mapping.items()})
    if kind is float:
        return float(_expect(data, int | float, kind))
    if kind in (int, str, bool):
        return _expect(data, kind, kind)
    raise TypeError(f"can't load {kind!r} from JSON")


def _expect(data: Any, kind: Any, target: Any) -> Any:
    if not isinstance(data, kind) or (isinstance(data, bool) and kind is not bool):
        name = getattr(target, "__name__", str(target))
        raise ValueError(f"expected JSON for {name}, got {type(data).__name__}")
    return data
