"""Token estimates without a tokenizer (D-029).

Agents pay per token, so pdf-probe reports how many tokens its Markdown
costs and how many the plain extracted text would have. A real tokenizer
would be a dependency and, for most, a download on first use, which a
security tool shouldn't do quietly; and every model counts differently
anyway. So this is an estimate: the text is split into the kinds of
pieces byte-pair tokenizers see (ordinary Latin words, all-caps and
mixed-case ones, digit groups, punctuation, line breaks, runs of spaces,
CJK characters, letters of other scripts), each counted with
a weight fitted against OpenAI's `o200k_base` encoding on the benchmark's
ordinary documents (`python -m bench tokens --fit`). Those documents are
mostly English, so the weights for CJK and other scripts are set from
o200k's behaviour on sample text rather than fitted. On the ordinary
documents the estimate is within 10% of the real count for most texts
(`bench/results/*-p003-tokens.md`).
"""

from __future__ import annotations

import re

# Weights fitted by `python -m bench tokens --fit` (see the module docstring).
WEIGHTS = {
    "words": 1.139,
    "other_words": 2.218,
    "digits": 1.964,
    "symbols": 0.435,
    "newlines": 0.486,
    "space_runs": 1.803,
    "cjk": 0.7,
    "other_letters": 0.33,
}
_WORD = re.compile(r"[A-Za-z\u00c0-\u024f]+")
_DIGITS = re.compile(r"\d+")
_CJK = re.compile(
    r"[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]"
)
_LETTER = re.compile(r"[^\W\d_]")
_SYMBOL = re.compile(r"[^\w\s]")
_SPACE_RUN = re.compile(r"  +")


def features(text: str) -> dict[str, float]:
    """The counts the estimate weighs."""
    words = _WORD.findall(text)
    plain = sum(1 for word in words if _plain(word))
    cjk = len(_CJK.findall(text))
    latin = sum(len(word) for word in words)
    letters = len(_LETTER.findall(text))
    return {
        "words": plain,
        "other_words": len(words) - plain,
        "digits": sum((len(group) + 2) // 3 for group in _DIGITS.findall(text)),
        "symbols": len(_SYMBOL.findall(text)),
        "newlines": text.count("\n"),
        "space_runs": len(_SPACE_RUN.findall(text)),
        "cjk": cjk,
        "other_letters": max(0, letters - latin - cjk),
    }


def _plain(word: str) -> bool:
    """Lowercase or capitalised: the words a tokenizer has seen most."""
    return word.islower() or (word[0].isupper() and (len(word) == 1 or word[1:].islower()))


def estimate(text: str) -> int:
    """About how many tokens `text` costs an agent."""
    if not text:
        return 0
    counts = features(text)
    return max(1, round(sum(WEIGHTS[name] * value for name, value in counts.items())))
