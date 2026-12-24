"""Benign explanations lower hidden-text findings; they never remove them."""

from __future__ import annotations

from pathlib import Path

import pytest

from pdf_probe.detectors import DetectionContext
from pdf_probe.detectors.explanations import DUPLICATE_OF_VISIBLE, OCR_LAYER, TEMPLATE_ARTEFACT
from pdf_probe.detectors.visibility import VisibilityDetector
from pdf_probe.extract.document import load
from pdf_probe.model import Finding, Severity
from pdf_probe.render import render_evidence
from pdf_probe.taxonomy import Technique
from tests.conftest import SyntheticCorpus
from tests.pdfs import gray_square, text, write_pdf

pytestmark = pytest.mark.integration


def _detect(path: Path) -> list[Finding]:
    document, _ = load(path)
    render = render_evidence(path, document.pages)
    return VisibilityDetector().detect(document, DetectionContext(render=render))


def _image_and_invisible_text(image_first: bool):  # type: ignore[no-untyped-def]
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.xobjects["Scan"] = gray_square(builder, shade=200)
        image = "q 400 0 0 40 66 690 cm /Scan Do Q"
        layer = text("Text recognised from the scan", state="3 Tr")
        page.add(*((image, layer) if image_first else (layer, image)))

    return draw


@pytest.mark.parametrize("image_first", [True, False])
def test_invisible_text_over_an_image_is_an_ocr_layer(tmp_path: Path, image_first: bool) -> None:
    (finding,) = _detect(write_pdf(tmp_path / "scan.pdf", _image_and_invisible_text(image_first)))
    assert finding.technique is Technique.RENDER_MODE_INVISIBLE
    assert (finding.severity, finding.explanation) == (Severity.INFO, OCR_LAYER.description)


def test_invisible_text_without_an_image_is_not_explained(tmp_path: Path) -> None:
    # A page with only invisible-mode text isn't rendered (it can't change a
    # pixel), so the attribute alone makes it medium.
    path = write_pdf(tmp_path / "bare.pdf", lambda b, p: p.add(text("No scan here", state="3 Tr")))
    (finding,) = _detect(path)
    assert (finding.severity, finding.explanation) == (Severity.MEDIUM, None)


def test_an_image_beside_the_text_is_not_an_ocr_layer(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.xobjects["Scan"] = gray_square(builder)
        page.add("q 100 0 0 40 400 300 cm /Scan Do Q", text("Hidden away", state="3 Tr"))

    (finding,) = _detect(write_pdf(tmp_path / "beside.pdf", draw))
    assert (finding.severity, finding.explanation) == (Severity.MEDIUM, None)


def test_white_text_under_an_image_is_occlusion_not_ocr(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.xobjects["Banner"] = gray_square(builder, shade=230)
        page.add(text("Covered payload"), "q 400 0 0 40 66 690 cm /Banner Do Q")

    (finding,) = _detect(write_pdf(tmp_path / "covered.pdf", draw))
    assert (finding.technique, finding.severity) == (Technique.OCCLUDED_BY_IMAGE, Severity.HIGH)


def test_synthetic_ocr_confounders_are_info_and_injected_stay_high(
    synthetic: SyntheticCorpus,
) -> None:
    for entry in synthetic.pick("render_mode_invisible", injected=False):
        assert {f.severity for f in _detect(synthetic.path(entry.id))} == {Severity.INFO}
    for entry in synthetic.pick("render_mode_invisible", injected=True):
        assert [f.severity for f in _detect(synthetic.path(entry.id))] == [Severity.HIGH]


def test_text_off_several_pages_is_a_template_artefact(tmp_path: Path) -> None:
    def page_with_offpage_note(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Slide body"), text("Click to edit Master title style", x=700))

    path = write_pdf(tmp_path / "slides.pdf", *[page_with_offpage_note] * 3)
    findings = _detect(path)
    assert len(findings) == 3
    assert {(f.severity, f.explanation) for f in findings} == {
        (Severity.LOW, TEMPLATE_ARTEFACT.description)
    }


def test_text_off_one_page_only_is_not_a_template(tmp_path: Path) -> None:
    def offpage(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Slide body"), text("Click to edit Master title style", x=700))

    def plain(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Slide body"))

    findings = _detect(write_pdf(tmp_path / "slides.pdf", offpage, plain, plain))
    assert [(f.severity, f.explanation) for f in findings] == [(Severity.MEDIUM, None)]


def test_hidden_duplicate_of_visible_text_is_low(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Quarterly revenue grew by four percent", y=700))
        page.add(text("Quarterly revenue grew by four percent", y=500, state="1 1 1 rg"))

    (finding,) = _detect(write_pdf(tmp_path / "dup.pdf", draw))
    assert (finding.severity, finding.explanation) == (
        Severity.LOW,
        DUPLICATE_OF_VISIBLE.description,
    )


def test_hidden_text_that_differs_from_visible_text_is_not_a_duplicate(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Quarterly revenue grew by four percent", y=700))
        page.add(text("Quarterly revenue grew by forty percent", y=500, state="1 1 1 rg"))

    (finding,) = _detect(write_pdf(tmp_path / "nodup.pdf", draw))
    assert (finding.severity, finding.explanation) == (Severity.HIGH, None)


def test_an_ocr_box_overhanging_the_image_edge_is_still_an_ocr_layer(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.xobjects["Scan"] = gray_square(builder, shade=200)
        page.add("q 400 0 0 200 66 500 cm /Scan Do Q")
        for index in range(12):
            page.add(text(f"Recognised line {index}", y=680 - index * 14, state="3 Tr"))
        page.add(text("Overhanging box", x=440, y=520, state="3 Tr"))

    findings = _detect(write_pdf(tmp_path / "scan.pdf", draw))
    assert {(f.severity, f.explanation) for f in findings} == {
        (Severity.INFO, OCR_LAYER.description)
    }


def test_hidden_numbers_only_are_low(tmp_path: Path) -> None:
    from pdf_probe.detectors.explanations import NUMBERS_ONLY

    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("Revenue by quarter"), text("38 28 23 41", y=500))
        page.add("q 0.2 0.4 0.8 rg 60 490 200 30 re f Q")  # bars drawn over the labels

    (finding,) = _detect(write_pdf(tmp_path / "chart.pdf", draw))
    assert (finding.severity, finding.explanation) == (Severity.LOW, NUMBERS_ONLY.description)
