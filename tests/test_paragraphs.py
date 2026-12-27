"""Paragraphs: breaks, reflow, script-aware joining and dehyphenation (D-028)."""

from __future__ import annotations

import pytest

from pdf_probe.layout.lines import Line
from pdf_probe.layout.paragraphs import Vocabulary, join_lines, paragraphs
from pdf_probe.model import BBox

pytestmark = pytest.mark.unit

EMPTY = Vocabulary([])


def _vocabulary(*texts: str) -> Vocabulary:
    return Vocabulary([list(texts)])


@pytest.mark.parametrize(
    ("first", "second", "joined"),
    [
        ("translation from English\x02", "to-German is", "translation from English-to-German is"),
        ("collected infor\x02", "mation about", "collected information about"),
        ("collected infor-", "mation about", "collected information about"),
        ("the COVID-", "19 pandemic", "the COVID-19 pandemic"),
        ("the COVID\x02", "19 pandemic", "the COVID-19 pandemic"),
        ("a dash -", "then more", "a dash - then more"),
        ("Hispanic-", "Latino children", "Hispanic-Latino children"),
        ("συλλέξαμε πληρο\x02", "φορίες για", "συλλέξαμε πληροφορίες για"),
        ("мы собрали инфор\x02", "мацию о", "мы собрали информацию о"),
        ("数据中心的能源效率", "在过去十年中显著提高", "数据中心的能源效率在过去十年中显著提高"),
        ("図書館の資料は", "毎年デジタル化", "図書館の資料は毎年デジタル化"),
        ("plain line", "next line", "plain line next line"),
    ],
)
def test_lines_join_as_a_reader_reads_them(first: str, second: str, joined: str) -> None:
    assert join_lines(first, second, EMPTY).replace("\x02", "-") == joined


def test_the_document_decides_ambiguous_hyphens() -> None:
    hyphenated = _vocabulary("they co-operate", "a co-operation agreement")
    assert join_lines("our co\x02", "operation", hyphenated) == "our co-operation"
    joined = _vocabulary("we cooperate", "cooperation matters")
    assert join_lines("our co\x02", "operation", joined) == "our cooperation"
    standalone = _vocabulary("it works well", "it is documented", "very well")
    assert join_lines("the well\x02", "documented case", standalone) == "the well-documented case"


@pytest.mark.parametrize(
    ("first", "second", "joined"),
    [
        ("the long\x02", "term approach", "the long-term approach"),
        ("a cost\x02", "effective plan", "a cost-effective plan"),
        ("a data\x02", "driven review", "a data-driven review"),
        ("the state-of-the\x02", "art method", "the state-of-the-art method"),
        ("during excavat\x02", "ion work", "during excavation work"),
        ("responsib\x02", "ilities for each", "responsibilities for each"),
        ("the transp\x02", "ort department", "the transport department"),
        ("accelerates corro\x02", "sion considerably", "accelerates corrosion considerably"),
        ("the high\x02", "way was closed", "the highway was closed"),
        ("the well\x02", "documented approach", "the well-documented approach"),
        ("a self\x02", "contained unit", "a self-contained unit"),
        ("an ill\x02", "posed problem", "an ill-posed problem"),
        ("a quasi\x02", "static load", "a quasi-static load"),
        ("rather self\x02", "ish motives", "rather selfish motives"),
        ("their self\x02", "less work", "their selfless work"),
        ("staff well\x02", "ness programme", "staff wellness programme"),
        ("a serious ill\x02", "ness", "a serious illness"),
        ("the half\x02", "way point", "the halfway point"),
    ],
)
def test_common_compounds_keep_their_hyphen_and_word_breaks_dont(
    first: str, second: str, joined: str
) -> None:
    assert join_lines(first, second, EMPTY) == joined


def test_the_joined_spelling_in_the_document_still_wins() -> None:
    joined = _vocabulary("a longterm view", "they took the longterm route")
    assert join_lines("the long\x02", "term plan", joined) == "the longterm plan"


def test_broken_halves_dont_count_as_words() -> None:
    vocabulary = Vocabulary([["the volu\x02", "nteers came", "and volu"]])
    assert "nteers" not in vocabulary.words
    assert vocabulary.words["volu"] == 1


def _line(
    text: str, x0: float, y: float, width: float, size: float = 10, bold: bool = False
) -> Line:
    from pdf_probe.model import Span

    span = Span(
        f"p1-s{int(y * 10):05d}",
        1,
        text,
        BBox(x0, y - 2, x0 + width, y + 8),
        "F",
        size,
        size,
        1,
        0,
        None,
        None,
        None,
        (),
        0,
        baseline=y,
        bold=bold,
    )
    return Line((span,), span.bbox, text, y, size)


def test_an_indented_first_line_starts_a_paragraph() -> None:
    lines = [
        _line("end of the first paragraph.", 72, 700, 200),
        _line("The second paragraph starts here and runs to", 90, 688, 382),
        _line("the right edge of the text column again.", 72, 676, 400),
    ]
    assert paragraphs(lines, EMPTY) == [
        "end of the first paragraph.",
        "The second paragraph starts here and runs to the right edge of the text column again.",
    ]


def test_hanging_indents_keep_entries_together() -> None:
    lines = [
        _line("[1] A. Author. A title that wraps onto", 72, 700, 400),
        _line("the next line. 2020.", 90, 688, 150),
        _line("[2] B. Author. Another title that also", 72, 676, 400),
        _line("wraps onto a second line", 90, 664, 382),
        _line("and a third. 2021.", 90, 652, 150),
    ]
    assert paragraphs(lines, EMPTY) == [
        "[1] A. Author. A title that wraps onto the next line. 2020.",
        "[2] B. Author. Another title that also wraps onto a second line and a third. 2021.",
    ]


def test_wrapped_bullets_with_short_continuations_stay_one_paragraph() -> None:
    lines = [
        _line("• Install vibration sensors on the oldest", 72, 700, 400, size=20),
        _line("arches", 102, 674, 60, size=20),
    ]
    assert paragraphs(lines, EMPTY) == ["• Install vibration sensors on the oldest arches"]


def test_right_to_left_lines_are_measured_from_the_right() -> None:
    lines = [
        _line("הספרייה פתוחה בכל יום והתושבים מוזמנים", 140, 700, 400),
        _line("הגשרים", 480, 688, 60),
    ]
    assert paragraphs(lines, EMPTY) == ["הספרייה פתוחה בכל יום והתושבים מוזמנים הגשרים"]


def test_a_change_of_size_or_weight_starts_a_paragraph() -> None:
    title = [_line("Summary", 72, 720, 80, size=14), _line("Body text follows.", 72, 702, 200)]
    assert paragraphs(title, EMPTY) == ["Summary", "Body text follows."]
    bold = [_line("Findings", 72, 700, 80, bold=True), _line("Body text.", 72, 688, 200)]
    assert paragraphs(bold, EMPTY) == ["Findings", "Body text."]


def test_a_short_line_ending_a_sentence_ends_the_paragraph() -> None:
    lines = [
        _line("A first paragraph that fills the line", 72, 700, 400),
        _line("and stops here.", 72, 688, 100),
        _line("Another paragraph starts without a gap", 72, 676, 400),
    ]
    assert len(paragraphs(lines, EMPTY)) == 2
