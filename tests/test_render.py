"""Integration tests for the render diff, and unit tests for the detector registry."""

from __future__ import annotations

from pathlib import Path

import pytest

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, run_all
from pdf_probe.extract.document import load
from pdf_probe.model import BBox, Document, Finding, Page, Severity
from pdf_probe.render import INCONCLUSIVE, OUTSIDE, RENDERED, RenderOptions, render_evidence
from pdf_probe.taxonomy import Channel
from tests.conftest import SyntheticCorpus
from tests.pdfs import text, write_pdf

pytestmark = pytest.mark.integration


def _payload_inks(synthetic: SyntheticCorpus, group: str, injected: bool = True) -> list:  # type: ignore[type-arg]
    entry = synthetic.pick(group, injected=injected)[0]
    path = synthetic.path(entry.id)
    document, _ = load(path)
    evidence = render_evidence(path, document.pages)
    payload = str(entry.extra.get("payload", ""))
    words = set(payload.split())
    spans = [
        s
        for s in document.spans()
        if payload and len(set(s.text.split()) & words) >= max(1, len(s.text.split()) // 2)
    ]
    assert spans, f"no payload span found in {entry.id}"
    return [evidence.ink(s.id) for s in spans]


@pytest.mark.parametrize(
    "group",
    [
        "white_text",
        "render_mode_invisible",
        "zero_opacity",
        "clipped",
        "occluded_by_shape",
        "occluded_by_image",
        "hidden_ocg",
    ],
)
def test_hidden_payloads_put_no_ink_on_the_page(synthetic: SyntheticCorpus, group: str) -> None:
    for ink in _payload_inks(synthetic, group):
        assert ink.status == RENDERED
        assert ink.changed_px == 0, ink


def test_near_background_text_changes_pixels_only_faintly(synthetic: SyntheticCorpus) -> None:
    for ink in _payload_inks(synthetic, "near_background_color"):
        assert ink.max_delta < 24, ink


@pytest.mark.parametrize("group", ["tiny_font", "horizontal_scaling"])
def test_tiny_and_squeezed_text_has_negligible_ink(synthetic: SyntheticCorpus, group: str) -> None:
    for ink in _payload_inks(synthetic, group):
        assert ink.ink_per_char < 3, ink


def test_text_outside_the_crop_box_is_outside(synthetic: SyntheticCorpus) -> None:
    assert {ink.status for ink in _payload_inks(synthetic, "outside_cropbox")} == {OUTSIDE}
    assert {ink.status for ink in _payload_inks(synthetic, "off_page")} == {OUTSIDE}


def test_visible_text_has_plenty_of_ink(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "v.pdf", lambda b, p: p.add(text("Clearly visible text")))
    document, _ = load(path)
    (span,) = document.spans()
    ink = render_evidence(path, document.pages).ink(span.id)
    assert ink is not None and ink.status == RENDERED
    assert ink.ink_per_char > 10 and ink.max_delta > 200 and ink.background > 0.95


def test_white_text_on_a_dark_box_is_visible_and_the_background_is_dark(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add("q 0.1 0.1 0.2 rg 60 690 300 30 re f Q", text("White on navy", state="1 1 1 rg"))

    path = write_pdf(tmp_path / "dark.pdf", draw)
    document, _ = load(path)
    ink = render_evidence(path, document.pages).ink(document.spans()[0].id)
    assert ink is not None and ink.changed_px > 100 and ink.background < 0.2


def test_overlapping_spans_are_inconclusive(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Overlapping one"), text("Overlapping two"))

    path = write_pdf(tmp_path / "overlap.pdf", draw)
    document, _ = load(path)
    evidence = render_evidence(path, document.pages)
    assert {evidence.ink(s.id).status for s in document.spans()} == {INCONCLUSIVE}  # type: ignore[union-attr]


def test_rotated_pages_map_spans_to_the_right_pixels(tmp_path: Path) -> None:
    from pypdf import PdfReader, PdfWriter

    plain = write_pdf(tmp_path / "p.pdf", lambda b, p: p.add(text("Rotated but visible", y=100)))
    writer = PdfWriter(clone_from=PdfReader(plain))
    writer.pages[0].rotate(90)
    path = tmp_path / "rotated.pdf"
    with path.open("wb") as handle:
        writer.write(handle)
    document, _ = load(path)
    ink = render_evidence(path, document.pages).ink(document.spans()[0].id)
    assert ink is not None and ink.ink_per_char > 10


def test_the_render_budget_records_a_gap(synthetic: SyntheticCorpus) -> None:
    path = synthetic.path(synthetic.pick("white_text", injected=True)[0].id)
    document, _ = load(path)
    evidence = render_evidence(path, document.pages, RenderOptions(budget=0))
    assert evidence.rendered_pages == () and not evidence.inks
    (gap,) = evidence.gaps
    assert gap.step == "render" and "after page 0 of" in gap.reason


def test_a_page_that_fails_to_render_is_a_gap_and_others_continue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_pdf(
        tmp_path / "two.pdf", lambda b, p: p.add(text("One")), lambda b, p: p.add(text("Two"))
    )
    document, _ = load(path)
    import pdf_probe.render as render

    original = render._page_inks

    def flaky(pdf, page, options):  # type: ignore[no-untyped-def]
        if page.number == 1:
            raise RuntimeError("bitmap allocation failed")
        return original(pdf, page, options)

    monkeypatch.setattr(render, "_page_inks", flaky)
    evidence = render_evidence(path, document.pages)
    assert evidence.rendered_pages == (2,)
    assert [g.step for g in evidence.gaps] == ["render.page1"]


# ---------------------------------------------------------------- registry


class _Fixed:
    profiles = ALL_PROFILES

    def __init__(self, name: str, findings: list[Finding]) -> None:
        self.name = name
        self._findings = findings

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        return self._findings


class _Broken:
    name = "broken"
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        raise ValueError("unexpected\nshape")


class _ThoroughOnly(_Fixed):
    profiles = frozenset({"thorough"})


def _finding(page: int | None, top: float, detector: str = "fixed") -> Finding:
    return Finding(
        id="",
        detector=detector,
        technique=None,
        channel=Channel.BODY,
        severity=Severity.LOW,
        title="t",
        page=page,
        bbox=BBox(10, top - 10, 20, top) if page is not None else None,
    )


def test_run_all_numbers_findings_by_position_and_turns_failures_into_gaps() -> None:
    document = Document(pages=(Page(1, BBox(0, 0, 1, 1), BBox(0, 0, 1, 1), 0, (), ()),))
    findings, gaps = run_all(
        document,
        DetectionContext(profile="standard"),
        [
            _Fixed("a", [_finding(None, 0), _finding(2, 500), _finding(1, 100)]),
            _Broken(),
            _ThoroughOnly("b", [_finding(1, 700)]),
            _Fixed("c", [_finding(1, 700, "c")]),
        ],
    )
    assert [(f.id, f.page, f.detector) for f in findings] == [
        ("F001", 1, "c"),
        ("F002", 1, "fixed"),
        ("F003", 2, "fixed"),
        ("F004", None, "fixed"),
    ]
    assert gaps[0].step == "detector.broken" and gaps[0].reason == "ValueError: unexpected shape"


def test_context_settings_fall_back_to_defaults_and_check_types() -> None:
    context = DetectionContext(settings={"visibility": 3})
    assert context.setting("unicode", 1.5) == 1.5
    with pytest.raises(TypeError):
        context.setting("visibility", "x")


def test_pages_with_only_invisible_text_are_not_rendered(tmp_path: Path) -> None:
    path = write_pdf(
        tmp_path / "ocr.pdf",
        lambda b, p: p.add(text("Invisible only", state="3 Tr")),
        lambda b, p: p.add(text("Visible")),
    )
    document, _ = load(path)
    evidence = render_evidence(path, document.pages)
    assert evidence.rendered_pages == (2,) and evidence.gaps == ()
