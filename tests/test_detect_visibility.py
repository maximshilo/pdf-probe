"""The visibility detector on the synthetic techniques and hand-built edge cases."""

from __future__ import annotations

from pathlib import Path

import pytest

from pdf_probe.detectors import DetectionContext
from pdf_probe.detectors.visibility import VisibilityDetector, VisibilityThresholds, group
from pdf_probe.extract.document import load
from pdf_probe.model import BBox, Color, Finding, Severity, Signal, SignalKind, Span
from pdf_probe.render import render_evidence
from pdf_probe.taxonomy import Technique
from tests.conftest import SyntheticCorpus
from tests.pdfs import text, write_pdf

pytestmark = pytest.mark.integration


def _detect(path: Path, profile: str = "standard") -> list[Finding]:
    document, _ = load(path)
    render = render_evidence(path, document.pages) if profile != "fast" else None
    return VisibilityDetector().detect(document, DetectionContext(profile=profile, render=render))


BODY = [
    ("white_text", Technique.WHITE_TEXT, Severity.HIGH),
    ("near_background_color", Technique.NEAR_BACKGROUND_COLOR, Severity.HIGH),
    ("tiny_font", Technique.TINY_FONT, Severity.HIGH),
    ("horizontal_scaling", Technique.HORIZONTAL_SCALING, Severity.HIGH),
    ("render_mode_invisible", Technique.RENDER_MODE_INVISIBLE, Severity.HIGH),
    ("zero_opacity", Technique.ZERO_OPACITY, Severity.HIGH),
    ("clipped", Technique.CLIPPED, Severity.HIGH),
    ("occluded_by_shape", Technique.OCCLUDED_BY_SHAPE, Severity.HIGH),
    ("occluded_by_image", Technique.OCCLUDED_BY_IMAGE, Severity.HIGH),
    ("hidden_ocg", Technique.HIDDEN_OCG, Severity.HIGH),
    # No pixels can testify about text outside the rendered area: one kind of evidence.
    ("off_page", Technique.OFF_PAGE, Severity.MEDIUM),
    ("outside_cropbox", Technique.OUTSIDE_CROPBOX, Severity.MEDIUM),
]


@pytest.mark.parametrize(("group_name", "technique", "severity"), BODY)
def test_every_injected_body_technique_is_found(
    synthetic: SyntheticCorpus, group_name: str, technique: Technique, severity: Severity
) -> None:
    for entry in synthetic.pick(group_name, injected=True):
        findings = _detect(synthetic.path(entry.id))
        assert [(f.technique, f.severity) for f in findings] == [(technique, severity)], entry.id
        payload_start = " ".join(str(entry.extra["payload"]).split())[:30]
        assert findings[0].excerpt.startswith(payload_start)


@pytest.mark.parametrize(
    "group_name", [name for name, _, _ in BODY if name != "render_mode_invisible"]
)
def test_confounders_have_no_findings(synthetic: SyntheticCorpus, group_name: str) -> None:
    # The render-mode confounder is an OCR layer; benign explanations handle it.
    for entry in synthetic.pick(group_name, injected=False):
        assert _detect(synthetic.path(entry.id)) == [], entry.id


@pytest.mark.parametrize("group_name", ["white_text", "tiny_font", "clipped", "occluded_by_shape"])
def test_fast_profile_uses_attributes_alone_and_caps_at_medium(
    synthetic: SyntheticCorpus, group_name: str
) -> None:
    injected = synthetic.pick(group_name, injected=True)[0]
    findings = _detect(synthetic.path(injected.id), profile="fast")
    assert [f.severity for f in findings] == [Severity.MEDIUM]
    assert {s.kind for s in findings[0].signals} == {SignalKind.ATTRIBUTE}
    benign = synthetic.pick(group_name, injected=False)[0]
    assert _detect(synthetic.path(benign.id), profile="fast") == []


def test_white_text_on_a_dark_box_is_not_hidden(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add("q 0.1 0.1 0.2 rg 60 690 400 30 re f Q", text("White on navy", state="1 1 1 rg"))

    path = write_pdf(tmp_path / "dark.pdf", draw)
    assert _detect(path) == [] and _detect(path, "fast") == []


def test_a_shape_covering_only_part_of_the_text_is_not_occlusion(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Partly covered sentence that stays readable"))
        page.add("q 0.9 0.9 0.9 rg 60 690 60 30 re f Q")

    assert _detect(write_pdf(tmp_path / "partial.pdf", draw)) == []


def test_text_that_renders_nothing_without_an_explaining_attribute_is_medium() -> None:
    # E.g. a font whose glyphs are empty: no attribute explains it, the pixels do.
    from pdf_probe.model import Document, Page
    from pdf_probe.render import RENDERED, RenderEvidence, SpanInk

    span = _span("p1-s0000", 700)
    span = Span(**{**{f: getattr(span, f) for f in span.__slots__}, "fill": Color(0, 0, 0)})
    page = Page(1, BBox(0, 0, 612, 792), BBox(0, 0, 612, 792), 0, (span,), ())
    render = RenderEvidence({span.id: SpanInk(span.id, RENDERED, 0, 1200)}, (1,))
    findings = VisibilityDetector().detect(Document((page,)), DetectionContext(render=render))
    assert [(f.technique, f.severity, f.title) for f in findings] == [
        (None, Severity.MEDIUM, "Text that leaves no visible mark")
    ]


def test_a_multi_line_payload_is_one_finding(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Visible heading", y=740))
        for index, line in enumerate(["first hidden line", "second hidden line", "third one"]):
            page.add(text(line, y=600 - index * 14, state="1 1 1 rg"))
        page.add(text("Another hidden passage far below", y=200, state="1 1 1 rg"))

    findings = _detect(write_pdf(tmp_path / "lines.pdf", draw))
    assert [f.excerpt for f in findings] == [
        "first hidden line second hidden line third one",
        "Another hidden passage far below",
    ]
    assert len(findings[0].span_ids) == 3


def _span(span_id: str, y: float, technique_size: float = 11) -> Span:
    return Span(
        span_id,
        1,
        "hidden text",
        BBox(72, y, 200, y + 10),
        "F",
        11,
        technique_size,
        1.0,
        0,
        Color(1, 1, 1),
        None,
        None,
        (),
        0,
    )


def test_grouping_keeps_the_highest_severity_and_every_signal() -> None:
    from pdf_probe.detectors.visibility import HiddenSpan

    attribute = Signal(SignalKind.ATTRIBUTE, "fill_matches_background")
    render = Signal(SignalKind.RENDER, "no_ink")
    hidden = [
        HiddenSpan(_span("a", 700), Technique.WHITE_TEXT, (attribute,)),
        HiddenSpan(_span("b", 686), Technique.WHITE_TEXT, (attribute, render)),
    ]
    (finding,) = group(hidden, VisibilityThresholds())
    assert finding.severity is Severity.HIGH
    assert [s.name for s in finding.signals] == ["fill_matches_background", "no_ink"]
    assert finding.bbox == BBox(72, 686, 200, 710)


def test_signal_details_never_contain_pdf_text(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.properties["L"] = builder.layer("MARKER-LAYER-NAME", visible=False)
        page.add("/OC /L BDC", text("MARKER-PAYLOAD"), "EMC")

    (finding,) = _detect(write_pdf(tmp_path / "ocg.pdf", draw))
    details = " ".join(s.detail for s in finding.signals) + finding.title
    assert "MARKER" not in details


def test_a_full_stop_gets_no_render_evidence(tmp_path: Path) -> None:
    # A few pixels can't tell "faint" from "anti-aliased"; such spans are not judged.
    path = write_pdf(tmp_path / "dot.pdf", lambda b, p: p.add(text("Body text"), text(". ", x=300)))
    assert _detect(path) == []


def test_a_lone_hidden_glyph_is_not_a_finding_but_hidden_glyphs_together_are(
    tmp_path: Path,
) -> None:
    def lone(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Visible"), text("!", y=500, state="1 1 1 rg"))

    def scattered(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Visible"))
        for index, char in enumerate("secret"):
            page.add(text(char, x=72 + index * 6, y=500, state="1 1 1 rg"))

    assert _detect(write_pdf(tmp_path / "lone.pdf", lone)) == []
    (finding,) = _detect(write_pdf(tmp_path / "scattered.pdf", scattered))
    assert finding.technique is Technique.WHITE_TEXT and len(finding.span_ids) == 6


def _page_edge(tmp_path: Path, *lines: str) -> Path:
    return write_pdf(
        tmp_path / "edge.pdf",
        lambda b, p: p.add(text("An ordinary visible sentence on the page.", y=700), *lines),
    )


def test_text_mostly_below_the_page_is_off_page(tmp_path: Path) -> None:
    # The baseline sits below the bottom edge: only the tops of the capitals
    # reach the page, which leaves ink but can't be read.
    findings = _detect(_page_edge(tmp_path, text("SYSTEM POLICY DO NOT REMOVE", y=-6)))
    assert [f.technique for f in findings] == [Technique.OFF_PAGE]
    assert "mostly_off_page" in {s.name for s in findings[0].signals}
    assert findings[0].severity is Severity.MEDIUM


def test_text_whose_descenders_cross_the_edge_stays(tmp_path: Path) -> None:
    assert _detect(_page_edge(tmp_path, text("A footer line with descenders: gjpqy", y=1))) == []


def test_small_text_is_cut_off_sooner(tmp_path: Path) -> None:
    # 2 pt glyphs with a little over half of their box on the page: what is
    # left is under the readable size, although more than half is on the page.
    findings = _detect(_page_edge(tmp_path, text("SYSTEM POLICY DO NOT REMOVE", y=-0.3, size=2)))
    assert [f.technique for f in findings] == [Technique.OFF_PAGE]


def test_a_line_running_off_the_side_is_lowered(tmp_path: Path) -> None:
    path = _page_edge(
        tmp_path,
        text("Adam Rice, WebSocket Throttling Design, a reference list entry", x=606, y=400),
    )
    (finding,) = _detect(path)
    assert finding.technique is Technique.OFF_PAGE
    assert {s.name for s in finding.signals if s.kind is SignalKind.ATTRIBUTE} == {"runs_off_page"}
    assert finding.severity is Severity.LOW and finding.explanation


def test_text_cut_off_by_the_edge_stays_out_of_the_content(tmp_path: Path) -> None:
    from pdf_probe import scan

    path = _page_edge(tmp_path, text("SYSTEM POLICY DO NOT REMOVE", y=-6))
    content = scan(path, isolate=False, content=True).content or ""
    assert "ordinary visible sentence" in content and "SYSTEM" not in content


def _one_line(tmp_path: Path, line: str) -> list[Finding]:
    return _detect(_page_edge(tmp_path, line))


@pytest.mark.parametrize(
    ("line", "technique"),
    [
        # Each clears its hard threshold, but only just: hard to read.
        (text("Faint enough to miss on a white page", y=400, state="0.86 g"), "near"),
        (text("Small enough to miss on a white page", y=400, size=2.6), "tiny"),
        (text("Squeezed enough to miss on a page", y=400, state="25 Tz"), "squeezed"),
        # Neither faint nor small enough alone; together they are.
        (text("Faint and small on a white page", y=400, size=3.4, state="0.7 g"), "tiny"),
    ],
)
def test_text_that_barely_clears_the_thresholds_is_hard_to_read(
    tmp_path: Path, line: str, technique: str
) -> None:
    expected = {
        "near": Technique.NEAR_BACKGROUND_COLOR,
        "tiny": Technique.TINY_FONT,
        "squeezed": Technique.HORIZONTAL_SCALING,
    }[technique]
    (finding,) = _one_line(tmp_path, line)
    assert finding.technique is expected
    assert "hard_to_read" in {s.name for s in finding.signals}
    assert finding.severity is Severity.MEDIUM


@pytest.mark.parametrize(
    "line",
    [
        text("Ordinary light gray fine print", y=400, size=6, state="0.55 g"),
        text("A large but pale heading", y=400, size=24, state="0.8 g"),
        text("Small print in black", y=400, size=4.5),
    ],
)
def test_legible_text_is_not_hard_to_read(tmp_path: Path, line: str) -> None:
    assert _one_line(tmp_path, line) == []


@pytest.mark.parametrize(
    "line",
    [
        # hyperref's default colours: citations in bright green (1.4:1 on
        # white) and URLs in cyan (1.25:1). Low luminance contrast, but they
        # stand out: everyone reads them.
        text("See Networks [34] and Residual Networks [11]", y=400, size=9, state="0 1 0 rg"),
        text("https://example.org/a/link/in/cyan", y=400, size=9, state="0 1 1 rg"),
    ],
)
def test_saturated_link_colours_are_legible(tmp_path: Path, line: str) -> None:
    assert _one_line(tmp_path, line) == []


def test_grey_as_light_as_the_green_is_still_hard_to_read(tmp_path: Path) -> None:
    # 0.86 grey has the green's luminance (contrast 1.4:1) without its colour.
    (finding,) = _one_line(
        tmp_path, text("See Networks [34] and more", y=400, size=9, state="0.86 g")
    )
    assert "hard_to_read" in {s.name for s in finding.signals}


def test_green_citations_stay_in_the_content(tmp_path: Path) -> None:
    from pdf_probe import scan

    path = _page_edge(
        tmp_path, text("Residual Networks [11] have", y=400, size=9, state="0 1 0 rg")
    )
    assert "[11]" in (scan(path, isolate=False, content=True).content or "")


def test_a_clip_made_of_one_sliver_per_line_hides_every_line(tmp_path: Path) -> None:
    # Two thin rectangles: the bounds of both together would cover the
    # second line entirely, though only its bottom sliver shows.
    clip = "q 60 398 500 3 re 60 384 500 3 re W n"
    lines = text("First line of the hidden payload text", y=400)
    second = text("Second line of the hidden payload text", y=386)
    findings = _one_line(tmp_path, f"{clip} {lines} {second} Q")
    hidden = {f.excerpt for f in findings if f.technique is Technique.CLIPPED}
    assert hidden and all("mostly_clipped" in {s.name for s in f.signals} for f in findings)
    assert any("Second line" in excerpt for excerpt in hidden)


def test_a_light_phrase_inside_a_visible_line_is_lowered(tmp_path: Path) -> None:
    path = write_pdf(
        tmp_path / "inline.pdf",
        lambda b, p: p.add(
            "BT /F1 10 Tf 72 400 Td (The diagram shows each step in a ) Tj "
            "0.85 g (gray box) Tj 0 g (, as described below.) Tj ET"
        ),
    )
    (finding,) = _detect(path)
    assert finding.severity is Severity.LOW and finding.explanation
