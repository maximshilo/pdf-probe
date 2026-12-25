"""The token estimate (D-029): no tokenizer, close enough for budgets."""

from __future__ import annotations

import pytest

from pdf_probe.tokens import estimate, features

pytestmark = pytest.mark.unit

# o200k_base counts of these texts, measured with tiktoken 0.14 when the
# weights were fitted (the estimate is checked against them, ±15%).
SAMPLES = [
    (
        "Inspectors visited every bridge along the river and recorded the condition of each "
        "bearing. Most structures were found in reasonable shape, although several expansion "
        "joints need replacement.",
        31,
    ),
    ("数据中心的能源效率在过去十年中显著提高。研究人员发现，冷却系统的改进是主要原因之一。", 29),
    ("הספרייה פתוחה בכל יום והתושבים מוזמנים לעיין בתוכניות", 17),
]


def test_empty_text_costs_nothing() -> None:
    assert estimate("") == 0
    assert estimate(" ") == 1


@pytest.mark.parametrize(("text", "o200k"), SAMPLES)
def test_estimates_are_close_to_o200k(text: str, o200k: int) -> None:
    assert abs(estimate(text) - o200k) <= 0.15 * o200k


def test_more_text_costs_more() -> None:
    sentence = SAMPLES[0][0]
    assert estimate(sentence * 2) > estimate(sentence)


def test_features_tell_ordinary_words_from_capitals_and_numbers() -> None:
    counts = features("Bridge BRIDGE bRidge 2024 12 | x\n\n  y")
    assert counts["words"] == 3  # Bridge, x, y
    assert counts["other_words"] == 2
    assert counts["digits"] == 3  # 2024 is two groups of three digits at most, 12 one
    assert counts["symbols"] == 1 and counts["newlines"] == 2 and counts["space_runs"] == 1
