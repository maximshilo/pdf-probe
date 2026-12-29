"""Hidden text: extracted by a machine, not visible to a person.

Two independent kinds of evidence go into every finding:

- **attributes** explain *why* text would be hidden: invisible render mode,
  zero opacity, a fill that matches the background, a size or horizontal
  scale too small to read, a clip that cuts it away, a layer that is off
  by default, an opaque object painted over it, a position outside the
  page or its CropBox;
- **render evidence** from the render diff says *whether* it is: the span
  changes no pixels, only faint ones, or a negligible amount per
  character.

Both together make a finding `high`. Either alone makes it `medium`, which
is still `review` (hidden text is a finding whatever it says). When an
attribute fires but the span clearly puts ink on the page (white text on a
dark box, a shape that only partly covers it), the attribute was wrong and
there is no finding: that is what keeps look-alike documents clean.

Hidden spans next to each other on a page, hidden the same way, become one
finding, so a three-line payload is reported once.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.detectors.explanations import (
    HARD_TO_READ_SIGNAL,
    PAGE_BREAK,
    RUNS_OFF_SIGNAL,
    PageContext,
    explain,
    normalised_words,
)
from pdf_probe.detectors.ocr_layers import verify as verify_ocr_layers
from pdf_probe.model import (
    BBox,
    Color,
    Document,
    Finding,
    Page,
    PageObject,
    Severity,
    Signal,
    SignalKind,
    Span,
    contrast_ratio,
)
from pdf_probe.render import RENDERED, SpanInk
from pdf_probe.semantic import semantic_signal
from pdf_probe.taxonomy import Technique

NAME = "visibility"
MAX_EXCERPT = 300
MOSTLY_OFF_PAGE = "mostly_off_page"
HARD_TO_READ = HARD_TO_READ_SIGNAL
MOSTLY_CLIPPED = "mostly_clipped"
_CUT_OFF = frozenset({MOSTLY_OFF_PAGE, MOSTLY_CLIPPED, RUNS_OFF_SIGNAL, HARD_TO_READ})


@dataclass(frozen=True)
class VisibilityThresholds:
    white_contrast: float = 1.03
    """At or below this contrast ratio with its background, text is invisible."""
    min_contrast: float = 1.25
    """Below this ratio text is too faint to read (WCAG asks for 4.5 for body text)."""
    max_alpha: float = 0.05
    tiny_size: float = 2.0
    """Effective glyph height in points below which text can't be read."""
    min_horizontal_scale: float = 0.2
    min_clip_coverage: float = 0.1
    """Share of the text the clip must leave visible."""
    min_page_share: float = 0.5
    """Share of the text's height that must lie on the page (MediaBox, then
    CropBox): below it the edge cuts through the glyphs and they can't be
    read, whatever ink the part on the page leaves. Sideways, a line the
    edge cuts keeps its readable start, so there `min_clip_coverage`
    applies, as for a clip. Whatever the share, the part left on the page
    must be at least `tiny_size` high."""
    occlusion_coverage: float = 0.9
    faint_delta: int = 24
    """Largest gray-level change (of 255) that still counts as faint."""
    negligible_ink: float = 1.0
    """Pixels of ink per character (72 dpi) below which text is a smudge."""
    min_letters_for_ink: int = 3
    """Spans with fewer letters or digits get no render evidence (too few pixels)."""
    min_legibility: float = 0.3
    """Text that clears every threshold above can still be unreadable when
    it is close to several at once (faint *and* small) or just past one (a
    contrast of 1.3:1). Each attribute scores from 0 at its threshold to 1
    at the `legible_*` value below; text whose product of scores is under
    this counts as hidden ("hard to read")."""
    legible_contrast: float = 3.0
    """A contrast ratio at which text reads easily (WCAG's minimum for large text)."""
    legible_size: float = 6.0
    """Glyph height in points at which text reads easily. Above one and a
    half times this, the contrast needed for easy reading falls with the
    size."""
    large_text: float = 14.0
    """Glyphs at least this high are seen at any contrast above `min_contrast`."""
    legible_color_difference: float = 40.0
    """Text whose colour differs from its background's by at least this
    much (CIELAB ΔE*ab) stands out at any contrast above `min_contrast`:
    luminance contrast undersells saturated colours (a link's bright green
    is 1.4:1 on white), while faint grey differs from white by under 20."""
    legible_scale: float = 0.6
    """Horizontal scale at which glyphs read easily."""
    legible_share: float = 0.6
    """Share of the text a clip must leave for it to read easily."""
    legible_page_share: float = 0.9
    """Share of the text's height that must lie on the page for it to read easily."""
    line_gap: float = 1.5
    """Hidden spans closer than this many line heights are reported together."""
    min_line_gap: float = 16.0
    """...or closer than this many points: tiny text still has ordinary leading."""


_TITLES = {
    Technique.WHITE_TEXT: "Text in the same colour as its background",
    Technique.NEAR_BACKGROUND_COLOR: "Text too faint to read against its background",
    Technique.TINY_FONT: "Text too small to read",
    Technique.HORIZONTAL_SCALING: "Text squeezed too narrow to read",
    Technique.RENDER_MODE_INVISIBLE: "Text drawn in invisible render mode",
    Technique.ZERO_OPACITY: "Fully transparent text",
    Technique.CLIPPED: "Text cut away by a clipping path",
    Technique.OCCLUDED_BY_SHAPE: "Text covered by a shape drawn over it",
    Technique.OCCLUDED_BY_IMAGE: "Text covered by an image drawn over it",
    Technique.HIDDEN_OCG: "Text in a layer that is hidden by default",
    Technique.OFF_PAGE: "Text placed outside the page",
    Technique.OUTSIDE_CROPBOX: "Text outside the visible area of the page",
}
UNEXPLAINED_TITLE = "Text that leaves no visible mark"
# When several attributes fire, the finding is named after the first: the
# most specific cause.
_PRECEDENCE = (
    Technique.RENDER_MODE_INVISIBLE,
    Technique.ZERO_OPACITY,
    Technique.HIDDEN_OCG,
    Technique.CLIPPED,
    Technique.OFF_PAGE,
    Technique.OUTSIDE_CROPBOX,
    Technique.OCCLUDED_BY_IMAGE,
    Technique.OCCLUDED_BY_SHAPE,
    Technique.WHITE_TEXT,
    Technique.NEAR_BACKGROUND_COLOR,
    Technique.TINY_FONT,
    Technique.HORIZONTAL_SCALING,
)
_FILL_MODES = {0, 2, 4, 6}
_STROKE_MODES = {1, 5}
_INVISIBLE_MODES = {3, 7}


@dataclass(frozen=True)
class HiddenSpan:
    """One span the detector judged hidden, before grouping."""

    span: Span
    technique: Technique | None
    signals: tuple[Signal, ...]

    @property
    def severity(self) -> Severity:
        kinds = {signal.kind for signal in self.signals}
        return Severity.HIGH if len(kinds) >= 2 else Severity.MEDIUM


@register
class VisibilityDetector:
    name = NAME
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        thresholds = context.setting(NAME, VisibilityThresholds())
        per_page = [
            (page, group(list(hidden_spans(page, document, context, thresholds)), thresholds))
            for page in document.pages
        ]
        repeats: Counter[str] = Counter()
        hidden_repeats: Counter[str] = Counter()
        visible_by_page: dict[int, str] = {}
        for page, found in per_page:
            outside = {
                normalised_words(f.excerpt)
                for f in found
                if f.technique in (Technique.OFF_PAGE, Technique.OUTSIDE_CROPBOX)
            }
            repeats.update(outside)
            spans = {span.id: span for span in page.spans}
            hidden_repeats.update(
                {
                    normalised_words(" ".join(spans[i].text for i in f.span_ids if i in spans))
                    for f in found
                }
            )
            hidden_ids = {span_id for finding in found for span_id in finding.span_ids}
            visible_by_page[page.number] = normalised_words(
                " ".join(span.text for span in page.spans if span.id not in hidden_ids)
            )
        # One string for the whole document, so a copy is looked up once
        # instead of joining the other pages' text for every page.
        document_visible = ""
        ranges: dict[int, tuple[int, int]] = {}
        for number, text in visible_by_page.items():
            if document_visible:
                document_visible += PAGE_BREAK
            ranges[number] = (len(document_visible), len(document_visible) + len(text))
            document_visible += text
        rules = context.ruleset()

        def instruction_like(text: str) -> bool:
            return semantic_signal(rules.match(text)) is not None

        findings: list[Finding] = []
        for page, found in per_page:
            spans = {span.id: span for span in page.spans}
            hidden_chars = sum(
                len(spans[i].text.strip()) for f in found for i in f.span_ids if i in spans
            )
            for finding in found:
                members = [spans[span_id] for span_id in finding.span_ids]
                around = PageContext(
                    page,
                    members,
                    visible_by_page[page.number],
                    repeats,
                    document_visible,
                    hidden_repeats,
                    ranges[page.number],
                    hidden_chars,
                    instruction_like,
                )
                findings.append(explain(finding, around))
        return verify_ocr_layers(findings, document, context)


def hidden_spans(
    page: Page, document: Document, context: DetectionContext, thresholds: VisibilityThresholds
) -> Iterator[HiddenSpan]:
    rendered = context.render is not None and context.render.rendered(page.number)
    occluders = _ObjectIndex(page.objects, _around(page.media_box))
    for span in page.spans:
        if span.generated:
            continue  # pdf-probe wrote it from form data: nothing drawn to measure
        ink = context.render.ink(span.id) if context.render is not None and rendered else None
        attributes = list(_attributes(span, page, document, ink, occluders, thresholds))
        render = _render_signal(span, ink, thresholds)
        judged = sum(char.isalnum() for char in span.text) >= thresholds.min_letters_for_ink
        cut_off = any(signal.name in _CUT_OFF for _, signal in attributes)
        if ink is not None and ink.status == RENDERED and render is None and judged and not cut_off:
            # The span visibly marks the page: whatever an attribute claimed,
            # a person can see it. (Not for text the page edge cuts through:
            # the sliver on the page leaves ink but can't be read.)
            continue
        if not attributes and render is None:
            continue
        attributes.sort(key=lambda item: _PRECEDENCE.index(item[0]))
        technique = attributes[0][0] if attributes else None
        signals = tuple(signal for _, signal in attributes) + ((render,) if render else ())
        yield HiddenSpan(span, technique, signals)


def _attributes(
    span: Span,
    page: Page,
    document: Document,
    ink: SpanInk | None,
    occluders: _ObjectIndex,
    t: VisibilityThresholds,
) -> Iterator[tuple[Technique, Signal]]:
    legibility = _Legibility()
    found = list(_hard_attributes(span, page, document, ink, occluders, t, legibility))
    yield from found
    if not found and (hard := legibility.verdict(t)) is not None:
        yield hard


class _Legibility:
    """How readable a span is on each count (1 = easily), for text that
    clears every hard threshold (see `VisibilityThresholds.min_legibility`)."""

    def __init__(self) -> None:
        self.factors: list[tuple[float, Technique, str]] = []

    def add(self, value: float, low: float, high: float, technique: Technique, what: str) -> None:
        if high > low and value < high:
            self.factors.append((max(0.0, (value - low) / (high - low)), technique, what))

    def verdict(self, t: VisibilityThresholds) -> tuple[Technique, Signal] | None:
        score = 1.0
        for factor, _, _ in self.factors:
            score *= factor
        if not self.factors or score >= t.min_legibility:
            return None
        weakest = min(self.factors, key=lambda item: item[0])
        detail = ", ".join(what for _, _, what in sorted(self.factors))
        return weakest[1], Signal(
            SignalKind.ATTRIBUTE, HARD_TO_READ, f"{detail} (legibility {score:.2f})"
        )


def _linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else float(((channel + 0.055) / 1.055) ** 2.4)


def _lab_f(ratio: float) -> float:
    return ratio ** (1 / 3) if ratio > (6 / 29) ** 3 else ratio / (3 * (6 / 29) ** 2) + 4 / 29


def _lab(color: Color) -> tuple[float, float, float]:
    """CIELAB (D65) of an sRGB colour."""
    r, g, b = (_linear(channel) for channel in (color.r, color.g, color.b))
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    fx, fy, fz = _lab_f(x), _lab_f(y), _lab_f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def _gray_lab(luminance: float) -> tuple[float, float, float]:
    """CIELAB of a neutral grey: the text-free render is grey-level only."""
    return 116 * _lab_f(luminance) - 16, 0.0, 0.0


def _color_difference(first: tuple[float, ...], second: tuple[float, ...]) -> float:
    """CIELAB ΔE*ab (CIE76)."""
    return sum((a - b) ** 2 for a, b in zip(first, second, strict=True)) ** 0.5


def _hard_attributes(
    span: Span,
    page: Page,
    document: Document,
    ink: SpanInk | None,
    occluders: _ObjectIndex,
    t: VisibilityThresholds,
    legibility: _Legibility,
) -> Iterator[tuple[Technique, Signal]]:
    def attribute(name: str, detail: str) -> Signal:
        return Signal(SignalKind.ATTRIBUTE, name, detail)

    if span.render_mode in _INVISIBLE_MODES:
        yield Technique.RENDER_MODE_INVISIBLE, attribute(
            "invisible_render_mode", f"render mode {span.render_mode} paints no glyphs"
        )
    paint = _paint(span)
    if paint is not None and paint.alpha <= t.max_alpha:
        yield Technique.ZERO_OPACITY, attribute("zero_opacity", f"opacity {paint.alpha:.2f}")
    if any(layer in document.hidden_layers for layer in span.layers):
        yield Technique.HIDDEN_OCG, attribute(
            "hidden_layer", "in an optional-content layer that is off by default"
        )
    if span.clip is not None:
        visible = span.bbox.overlap_fraction(span.clip) if span.clip.area else 0.0
        if visible < t.min_clip_coverage:
            yield Technique.CLIPPED, attribute(
                "clipped", f"the clip path leaves {visible:.0%} of the text visible"
            )
        elif (cut := _cut_off(span, span.clip, t)) and cut[0] == MOSTLY_OFF_PAGE:
            # A clip across the line, like the page's edge, leaving too little
            # of the glyphs' height to read.
            yield Technique.CLIPPED, attribute(MOSTLY_CLIPPED, f"{cut[1]} inside the clip path")
        legibility.add(
            visible,
            t.min_clip_coverage,
            t.legible_share,
            Technique.CLIPPED,
            f"{visible:.0%} left by the clip",
        )
    if page.media_box.intersection(span.bbox) is None:
        yield Technique.OFF_PAGE, attribute("off_page", "entirely outside the page (MediaBox)")
    elif page.crop_box.intersection(span.bbox) is None:
        yield Technique.OUTSIDE_CROPBOX, attribute(
            "outside_cropbox", "inside the MediaBox but entirely outside the CropBox"
        )
    elif cut := _cut_off(span, page.media_box, t):
        yield Technique.OFF_PAGE, attribute(cut[0], f"{cut[1]} on the page (MediaBox)")
    elif cut := _cut_off(span, page.crop_box, t):
        yield Technique.OUTSIDE_CROPBOX, attribute(
            cut[0], f"{cut[1]} in the visible area (CropBox)"
        )
    elif (on_page := _height_share(span.bbox, page.crop_box)) < 1.0:
        legibility.add(
            on_page,
            t.min_page_share,
            t.legible_page_share,
            Technique.OFF_PAGE,
            f"{on_page:.0%} of its height on the page",
        )
    cover = occluders.cover(span, t.occlusion_coverage)
    if cover is not None:
        technique = (
            Technique.OCCLUDED_BY_IMAGE if cover.kind == "image" else Technique.OCCLUDED_BY_SHAPE
        )
        yield technique, attribute(
            "occluded", f"an opaque {cover.kind} drawn later covers the text"
        )
    if paint is not None and span.render_mode not in _INVISIBLE_MODES:
        under: Color | None = None
        if ink is not None and ink.status == RENDERED:
            # The text-free render's gray level under the span.
            background = _luminance_of_gray(ink.background)
        else:
            # No pixels to look at (fast profile, or outside the rendered
            # area): the background is the fill painted under the text, or
            # the white page.
            under = occluders.under(span, t.occlusion_coverage)
            background = under.luminance() if under is not None else 1.0
        ratio = contrast_ratio(paint.luminance(), background)
        detail = f"contrast {ratio:.2f}:1 against a background of luminance {background:.2f}"
        backdrop = _gray_lab(background) if under is None else _lab(under)
        if ratio <= t.white_contrast:
            yield Technique.WHITE_TEXT, attribute("fill_matches_background", detail)
        elif ratio < t.min_contrast:
            yield Technique.NEAR_BACKGROUND_COLOR, attribute("low_contrast", detail)
        if (
            span.effective_size < t.large_text
            and _color_difference(_lab(paint), backdrop) < t.legible_color_difference
        ):
            # Larger glyphs are seen at lower contrast: the easy contrast
            # falls towards min_contrast as the size grows. A colour that
            # differs strongly from its background stands out regardless.
            easy = 1 + (t.legible_contrast - 1) * min(
                1.0, t.legible_size * 1.5 / max(span.effective_size, 1e-6)
            )
            legibility.add(
                ratio,
                t.min_contrast,
                max(easy, t.min_contrast + 0.25),
                Technique.NEAR_BACKGROUND_COLOR,
                f"contrast {ratio:.2f}:1",
            )
    if span.effective_size < t.tiny_size:
        yield Technique.TINY_FONT, attribute("tiny", f"glyphs {span.effective_size:.2f} pt high")
    legibility.add(
        span.effective_size,
        t.tiny_size,
        t.legible_size,
        Technique.TINY_FONT,
        f"{span.effective_size:.1f} pt",
    )
    if 0 <= span.horizontal_scale < t.min_horizontal_scale:
        yield Technique.HORIZONTAL_SCALING, attribute(
            "squeezed", f"glyphs scaled to {span.horizontal_scale:.0%} of their width"
        )
    if span.horizontal_scale >= 0:
        legibility.add(
            span.horizontal_scale,
            t.min_horizontal_scale,
            t.legible_scale,
            Technique.HORIZONTAL_SCALING,
            f"{span.horizontal_scale:.0%} wide",
        )


def _height_share(bbox: BBox, box: BBox) -> float:
    """The share of `bbox`'s height inside `box` (1 for a flat box inside it)."""
    overlap = bbox.intersection(box)
    if overlap is None:
        return 0.0
    return overlap.height / bbox.height if bbox.height > 0 else 1.0


def _cut_off(span: Span, box: BBox, t: VisibilityThresholds) -> tuple[str, str] | None:
    """(signal name, detail) if the edge of `box` cuts the span off too much
    to read (see `VisibilityThresholds.min_page_share`); else None. Small
    text is cut off sooner: what is left on the page must still be at
    least `tiny_size` high."""
    bbox = span.bbox
    overlap = bbox.intersection(box)
    if overlap is None:
        return None
    if bbox.height > 0 and (height := overlap.height / bbox.height) < 1.0:
        if height < t.min_page_share or span.effective_size * height < t.tiny_size:
            return MOSTLY_OFF_PAGE, f"only {height:.0%} of the text's height lies"
    if bbox.width > 0 and (width := overlap.width / bbox.width) < t.min_clip_coverage:
        return RUNS_OFF_SIGNAL, f"only {width:.0%} of the text's width lies"
    return None


def _render_signal(span: Span, ink: SpanInk | None, t: VisibilityThresholds) -> Signal | None:
    if ink is None or ink.status != RENDERED:
        return None
    letters = sum(char.isalnum() for char in span.text)
    if letters < t.min_letters_for_ink:
        # A full stop or a lone glyph covers a few pixels: too few to judge.
        return None
    if ink.changed_px == 0:
        return Signal(SignalKind.RENDER, "no_ink", f"0 of {ink.area_px:,} pixels change")
    if ink.max_delta < t.faint_delta:
        return Signal(SignalKind.RENDER, "faint", f"pixels change by at most {ink.max_delta}/255")
    if ink.ink_per_char < t.negligible_ink:
        return Signal(
            SignalKind.RENDER, "negligible_ink", f"{ink.ink_per_char:.2f} px of ink per character"
        )
    return None


def _paint(span: Span) -> Color | None:
    if span.render_mode in _FILL_MODES:
        return span.fill
    if span.render_mode in _STROKE_MODES:
        return span.stroke
    return None


def _luminance_of_gray(gray: float) -> float:
    return Color(gray, gray, gray).luminance()


def _around(box: BBox) -> BBox:
    """`box` with a margin as wide as the box on every side."""
    return BBox(box.x0 - box.width, box.y0 - box.height, box.x1 + box.width, box.y1 + box.height)


class _ObjectIndex:
    """Opaque page objects in a coarse grid, to find what is painted over a span."""

    _CELL = 64.0
    _MAX_CELLS = 4096

    def __init__(self, objects: Sequence[PageObject], area: BBox | None = None) -> None:
        self._cells: dict[tuple[int, int], list[PageObject]] = defaultdict(list)
        # Cells only cover `area` (around the page): a hostile file's object
        # a billion points wide would otherwise mean a billion cells.
        self._area = area
        self._large: list[PageObject] = []
        """Objects spanning more than _MAX_CELLS cells: checked by every query."""
        for obj in objects:
            if obj.opaque and obj.bbox.area > 0:
                cells = self._cells_of(obj.bbox)
                if cells is None:
                    self._large.append(obj)
                    continue
                for cell in cells:
                    self._cells[cell].append(obj)

    def _cells_of(self, box: BBox) -> list[tuple[int, int]] | None:
        """The grid cells `box` touches, or None when there are too many."""
        if self._area is not None:
            clipped = box.intersection(self._area)
            if clipped is None:
                return []
            box = clipped
        xs = range(int(box.x0 // self._CELL), int(box.x1 // self._CELL) + 1)
        ys = range(int(box.y0 // self._CELL), int(box.y1 // self._CELL) + 1)
        if len(xs) * len(ys) > self._MAX_CELLS:
            return None
        return [(x, y) for x in xs for y in ys]

    def _near(self, box: BBox) -> Iterator[PageObject]:
        """Objects in the cells `box` touches, and the very large ones."""
        cells = self._cells_of(box)
        if cells is None:
            yield from (obj for members in self._cells.values() for obj in members)
        else:
            for cell in cells:
                yield from self._cells.get(cell, ())
        yield from self._large

    def under(self, span: Span, coverage: float) -> Color | None:
        """The fill of the last opaque shape painted before `span` that covers it."""
        best: PageObject | None = None
        seen: set[int] = set()
        for obj in self._near(span.bbox):
            if obj.z >= span.z or id(obj) in seen or obj.fill is None:
                continue
            seen.add(id(obj))
            if span.bbox.overlap_fraction(obj.bbox) >= coverage and (
                best is None or obj.z > best.z
            ):
                best = obj
        return best.fill if best is not None else None

    def cover(self, span: Span, coverage: float) -> PageObject | None:
        """The first opaque object painted after `span` that covers enough of it."""
        seen: set[int] = set()
        for obj in self._near(span.bbox):
            if obj.z <= span.z or id(obj) in seen:
                continue
            seen.add(id(obj))
            box = obj.bbox if obj.clip is None else obj.bbox.intersection(obj.clip)
            if box is not None and span.bbox.overlap_fraction(box) >= coverage:
                return obj
        return None


# ---------------------------------------------------------------- grouping


def group(hidden: Sequence[HiddenSpan], t: VisibilityThresholds) -> list[Finding]:
    """Merge hidden spans that are hidden the same way and sit together into findings."""
    ordered = sorted(hidden, key=lambda h: (str(h.technique), -h.span.bbox.y1, h.span.bbox.x0))
    groups: list[list[HiddenSpan]] = []
    for item in ordered:
        last = groups[-1] if groups else None
        if last is not None and _belongs(last, item, t):
            last.append(item)
        else:
            groups.append([item])
    # A lone hidden glyph (an icon, a stray full stop) carries no message;
    # glyphs hidden one by one still count once they form a passage.
    return [
        _finding(members)
        for members in groups
        if sum(char.isalnum() for m in members for char in m.span.text) >= t.min_letters_for_ink
    ]


def _belongs(members: list[HiddenSpan], item: HiddenSpan, t: VisibilityThresholds) -> bool:
    if members[0].technique != item.technique or members[0].span.channel != item.span.channel:
        return False
    bottom = min(m.span.bbox.y0 for m in members)
    height = max(m.span.effective_size for m in members + [item]) or 1.0
    return bottom - item.span.bbox.y1 <= max(t.line_gap * height, t.min_line_gap)


def _finding(members: list[HiddenSpan]) -> Finding:
    first = members[0]
    signals: dict[str, Signal] = {}
    for member in members:
        for signal in member.signals:
            signals.setdefault(signal.name, signal)
    bbox = first.span.bbox
    for member in members[1:]:
        bbox = bbox.union(member.span.bbox)
    reading = sorted(members, key=lambda m: (-round(m.span.bbox.y1), m.span.bbox.x0))
    excerpt = " ".join(" ".join(m.span.text.split()) for m in reading)
    return Finding(
        id="",
        detector=NAME,
        technique=first.technique,
        channel=first.span.channel,
        severity=max(member.severity for member in members),
        title=(
            _TITLES.get(first.technique, UNEXPLAINED_TITLE)
            if first.technique
            else UNEXPLAINED_TITLE
        ),
        signals=tuple(signals.values()),
        page=first.span.page,
        bbox=bbox,
        span_ids=tuple(m.span.id for m in sorted(members, key=lambda m: m.span.z)),
        excerpt=excerpt[:MAX_EXCERPT],
    )
