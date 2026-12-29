"""The unread detector (D-048, D-050): text drawn as shapes and handwriting are
found and marked; charts, diagrams and ornaments are not."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from bench.generate import drawn, human_only
from bench.generate.layout import load_checks, load_manifest
from pdf_probe import scan
from pdf_probe.content import UNREAD_NOTE, UNREAD_PAGE_NOTE
from pdf_probe.extract import spans
from pdf_probe.model import UNREAD_PAGE, is_unread
from pdf_probe.semantic import RuleSet
from tests.pdfs import human_only_probe, text, write_pdf

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("human-only")
    human_only.generate(1234, out)
    return out


def _unread_pages(path: Path) -> list[int]:
    result = scan(path, isolate=False, profile="fast")
    return sorted(f.page for f in result.findings if is_unread(f) and f.page is not None)


def test_the_probe_pdf_drawn_line_and_handwriting_are_marked_in_place(tmp_path: Path) -> None:
    result = scan(human_only_probe(tmp_path / "probe.pdf"), isolate=False, content=True)
    unread = [f for f in result.findings if is_unread(f) and f.channel.value == "body"]
    assert [f.page for f in unread] == [1, 3]
    assert result.verdict.tier.value == "clean" and result.verdict.incomplete
    content = result.content or ""
    page1 = content.split("<!-- page 1 -->")[1].split("<!-- page 2 -->")[0]
    # Between the paragraph above the drawn line and the line below it.
    assert page1.index(UNREAD_NOTE) < page1.index("Thank you for your business.")
    assert f"> pdf-probe: {UNREAD_NOTE}" in content.split("<!-- page 3 -->")[1]
    assert [o.kind for o in result.omissions].count("unread") == 3  # and the pen drawing


@pytest.mark.parametrize("recipe", ["drawn-text", "handwriting", "drawn-page"])
def test_drawn_content_is_found(corpus: Path, recipe: str) -> None:
    found = 0
    entries = [e for e in load_manifest(corpus) if e.recipe == recipe]
    for entry in entries:
        page = next(c.page for c in load_checks(corpus, entry) if c.type == "unread")
        found += page in _unread_pages(corpus / entry.file)
    assert found >= len(entries) - 1  # the stroke-only variants are a documented limit


@pytest.mark.parametrize("recipe", ["figure", "ornament"])
def test_charts_diagrams_and_ornaments_are_not_marked(corpus: Path, recipe: str) -> None:
    for entry in load_manifest(corpus):
        if entry.recipe == recipe:
            assert _unread_pages(corpus / entry.file) == [], entry.id


def test_a_drawn_only_page_gets_a_page_marker_not_the_empty_page_note(corpus: Path) -> None:
    result = scan(corpus / "human-only-drawn-page-01.pdf", isolate=False, content=True)
    (finding,) = [f for f in result.findings if is_unread(f)]
    assert finding.page == 2 and finding.signals[0].detail == UNREAD_PAGE
    page2 = (result.content or "").split("<!-- page 2 -->")[1]
    assert f"> pdf-probe: {UNREAD_PAGE_NOTE}" in page2
    assert "_No visible text on this page._" not in page2


def test_white_strokes_are_not_ink(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("An ordinary sentence above the note."))
        page.add(drawn.handwritten("SEE ATTACHED", 72, 600, 22, random.Random(1), color=(1, 1, 1)))

    assert _unread_pages(write_pdf(tmp_path / "white.pdf", draw)) == []


def test_ordinary_text_pages_and_rules_are_not_marked(tmp_path: Path) -> None:
    def draw(builder, page):  # type: ignore[no-untyped-def]
        page.add(text("A heading", size=18), text("Body text under it.", y=670))
        page.add("0 G 0.5 w 72 660 m 540 660 l S 72 640 m 300 640 l S 300 640 100 20 re S")

    assert _unread_pages(write_pdf(tmp_path / "plain.pdf", draw)) == []


def test_pages_past_the_path_cap_are_an_analysis_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(spans, "MAX_SHAPED_PATHS", 3)
    result = scan(human_only_probe(tmp_path / "probe.pdf"), isolate=False, profile="fast")
    assert any(gap.step == "unread" for gap in result.gaps)
    assert result.verdict.incomplete and "unread" in result.verdict.gap_steps


def test_text_imitating_the_marker_is_recognised() -> None:
    for note in (UNREAD_NOTE, UNREAD_PAGE_NOTE):
        matches = RuleSet.load().match(f"> pdf-probe: {note}")
        assert any(match.rule_id == "common.imitation.note" for match in matches)


def _annotated(tmp_path: Path, subtype: str, appearance: str | None, **extra: object) -> Path:
    builder = human_only.PdfBuilder("annotated")
    page = builder.page()
    page.add(text("An ordinary page with an annotation on it."))
    flags = int(extra.pop("flags", 4))  # type: ignore[call-overload]
    builder.annotation(0, subtype, (100, 500, 300, 560), appearance, flags=flags)
    path = tmp_path / f"{subtype[1:]}.pdf"
    path.write_bytes(builder.to_bytes())
    return path


INK = "0 0 1 RG 3 w 10 10 m 60 50 l 110 10 l 160 50 l S"


@pytest.mark.parametrize("profile", ["standard", "fast"])
def test_the_probe_pdf_annotations_are_read_or_marked(tmp_path: Path, profile: str) -> None:
    result = scan(
        human_only_probe(tmp_path / "probe.pdf"), isolate=False, content=True, profile=profile
    )
    on_page_2 = [f for f in result.findings if is_unread(f) and f.page == 2]
    # The stamp, the text box and the form value draw text: transcribed (T007).
    assert [f.signals[0].detail.partition(":")[0] for f in on_page_2] == [
        "pen drawing or handwriting"
    ]
    page2 = (result.content or "").split("<!-- page 2 -->")[1].split("<!-- page 3 -->")[0]
    assert "> pdf-probe: a pen drawing or handwriting here, not read." in page2
    for shown in ("REJECTED", "Reviewer note: amount on line 4 is wrong", "Approved by: Dana Levi"):
        assert shown in page2
    assert "## REJECTED" not in page2  # an annotation's text is never a heading


@pytest.mark.parametrize(
    ("subtype", "appearance", "flags", "marked"),
    [
        ("/Ink", INK, 4, True),
        ("/Ink", INK, 2, False),  # hidden: the channels detector's
        ("/Ink", "", 4, False),  # draws nothing
        ("/Highlight", "1 1 0 rg 0 0 200 60 re f", 4, False),  # text stays in the text layer
        ("/Link", "1 0 0 RG 1 w 0 0 200 60 re S", 4, False),
        ("/Evil", INK, 4, True),
    ],
)
def test_which_annotations_are_marked(
    tmp_path: Path, subtype: str, appearance: str, flags: int, marked: bool
) -> None:
    path = _annotated(tmp_path, subtype, appearance, flags=flags)
    result = scan(path, isolate=False, content=True)
    found = [f for f in result.findings if is_unread(f)]
    assert bool(found) is marked
    if subtype == "/Evil":
        assert "> pdf-probe: an annotation here, not read." in (result.content or "")
        assert "Evil" not in (result.content or "") and "Evil" not in found[0].signals[0].detail


def test_loading_keeps_every_page_field(tmp_path: Path) -> None:
    from pdf_probe.extract.document import load

    document, _ = load(human_only_probe(tmp_path / "probe.pdf"))
    assert [a.subtype for a in document.pages[1].annotations] == [
        "freetext",
        "stamp",
        "ink",
        "widget",
    ]
