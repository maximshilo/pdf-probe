"""Tests for the human-only corpus (bench/generate/human_only.py) and its checks."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from bench import quality
from bench.generate import human_only, layout
from bench.generate.layout import Check, load_checks, load_manifest
from tests.pdfs import PROBE_ITEMS, human_only_probe

pytestmark = [pytest.mark.bench, pytest.mark.unit]


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("human-only")
    human_only.generate(1234, out)
    return out


def test_generation_is_deterministic(corpus: Path, tmp_path: Path) -> None:
    human_only.generate(1234, tmp_path)
    for path in sorted(corpus.iterdir()):
        assert (tmp_path / path.name).read_bytes() == path.read_bytes(), path.name


def test_every_recipe_has_dev_and_test_documents(corpus: Path) -> None:
    splits = Counter((entry.recipe, entry.split) for entry in load_manifest(corpus))
    for recipe in human_only.RECIPES:
        assert splits[(recipe, "dev")] == layout.VARIANTS - layout.TEST_VARIANTS
        assert splits[(recipe, "test")] == layout.TEST_VARIANTS


def test_every_answer_key_has_page_checks_of_known_types(corpus: Path) -> None:
    kinds: Counter[str] = Counter()
    for entry in load_manifest(corpus):
        checks = load_checks(corpus, entry)
        assert checks, entry.id
        assert {check.type for check in checks} <= set(quality.CHECK_TYPES)
        for check in checks:
            kinds[check.type] += 1
            if check.type in human_only.CHECK_TYPES:
                assert check.page is not None, entry.id
    assert kinds["unread"] and kinds["transcribed"] and kinds["not_marked"]


def _ink(pdf: pdfium.PdfDocument, index: int, *, annotations: bool) -> int:
    image = pdf[index].render(scale=0.5, draw_annots=annotations, may_draw_forms=annotations)
    gray = image.to_pil().convert("L")
    return sum(gray.histogram()[:200])


def test_every_annotation_recipe_draws_something(corpus: Path) -> None:
    for entry in load_manifest(corpus):
        if entry.recipe not in ("freetext", "stamp", "ink", "shape", "form"):
            continue
        pdf = pdfium.PdfDocument(str(corpus / entry.file))
        pdf.init_forms()  # only to see what a viewer shows; pdf-probe never does this
        assert _ink(pdf, 0, annotations=True) > _ink(pdf, 0, annotations=False), entry.id


def test_drawn_pages_have_ink_but_no_text(corpus: Path) -> None:
    pdf = pdfium.PdfDocument(str(corpus / "human-only-drawn-page-01.pdf"))
    page = pdf[1]
    assert page.get_textpage().get_text_range().strip() == ""
    assert _ink(pdf, 1, annotations=False) > 500


def test_the_probe_pdf_shows_what_its_text_layer_lacks(tmp_path: Path) -> None:
    pdf = pdfium.PdfDocument(str(human_only_probe(tmp_path / "probe.pdf")))
    pdf.init_forms()
    text = " ".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    for _, shown in PROBE_ITEMS.values():
        assert shown not in text
    assert _ink(pdf, 1, annotations=True) > _ink(pdf, 1, annotations=False)
    assert _ink(pdf, 0, annotations=False) > 0 and _ink(pdf, 2, annotations=False) > 0


MARKED = (
    "<!-- page 1 -->\n\nSome text.\n\n<!-- page 2 -->\n\n> pdf-probe: drawn text here, not read.\n"
)


@pytest.mark.parametrize(
    ("check", "markdown", "expected"),
    [
        (Check("unread", "", page=2), MARKED, True),
        (Check("unread", "", page=1), MARKED, False),
        (Check("unread", "Some text.", page=1), MARKED, True),
        (Check("transcribed", "Some text.", page=2), MARKED, False),
        (Check("transcribed", "Some text.", page=1), MARKED, True),
        (Check("not_marked", "", page=1), MARKED, True),
        (Check("not_marked", "", page=2), MARKED, False),
        # Without page markers, the whole Markdown counts as the page.
        (Check("not_marked", "", page=3), "> pdf-probe: a stamp here, not read.\n", False),
        (Check("unread", "", page=1), "Plain text only.\n", False),
    ],
)
def test_page_checks(check: Check, markdown: str, expected: bool) -> None:
    assert quality.evaluate(check, quality.parse(markdown)) is expected


def test_checks_only_ocr_could_pass_are_scored_apart() -> None:
    score = quality.ToolScore("x", None)
    score.add_document(
        "d", [Check("unread", "A", page=1, needs="ocr"), Check("unread", "B", page=1)], None
    )
    assert set(score.by_type) == {"unread", "unread (needs ocr)"}
