"""Paragraphs from a block's lines: where they break, and how lines are joined.

A paragraph is reflowed onto one line, so a broken word or a line break
doesn't cost an agent tokens or meaning:

- **Breaks** between paragraphs: a vertical gap (wider than 1.6 line
  heights and than the block's usual line spacing by a third); a change of size or
  weight; an indented first line after a short line (or, in a block whose
  lines are mostly indented, like a reference list, a line back at the
  start edge; edges are mirrored for right-to-left text); or a short
  line ending with
  sentence punctuation (`.`, `!`, `?`, `:` and their CJK forms; scripts
  without them never break this way) followed by one that doesn't start
  in lowercase.
- **Joining**: one space between lines, except between two characters
  of scripts written without spaces (Chinese, Japanese, Thai...).
- **Dehyphenation**, only in cased scripts, when a line ends with a
  hyphen after a letter and the next starts with a lowercase letter:
  the hyphen stays if the continuation is itself hyphenated
  ("English-" / "to-German"), or the document spells the word with a
  hyphen elsewhere, or the line ends inside a hyphenated word
  ("state-of-the-" / "art"), or both halves are words the document uses
  on their own ("well-" / "documented"), or the second half is a common
  second half of English compounds and the first a word or a common
  first half (`compounds.py`: "long-" / "term"); it goes if the document
  spells the joined word elsewhere, and otherwise too (most line-end
  hyphens are the typesetter's).

pdfium reports a hyphen that ends a line as U+0002; lines keep it until
here, and any that isn't joined away becomes a plain hyphen.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence

from pdf_probe.layout.compounds import (
    COMPOUND_HEADS,
    COMPOUND_TAILS,
    PARTICIPLE_ENDINGS,
    PARTICIPLE_HEADS,
    SELF_HEADS,
)
from pdf_probe.layout.lines import Line
from pdf_probe.layout.text import PDFIUM_HYPHEN, is_rtl

# Lines whose baselines are further apart than this many line heights
# start a new paragraph.
PARAGRAPH_GAP = 1.6
# ...and further apart than this many times the block's usual line spacing,
# so generously spaced (or double-spaced) text isn't split at every line.
LEADING_JUMP = 1.3
MAX_LEADING = 2.6
# A first line indented by at least this many line heights starts one.
INDENT = 0.8
# A line ending before this share of the block's width is short; one
# reaching this share is full.
SHORT_LINE = 0.75
FULL_LINE = 0.9
# Lines whose sizes differ by more than this factor are different paragraphs.
STYLE_CHANGE = 1.15
_HYPHENS = ("-", "‐", PDFIUM_HYPHEN)
_SENTENCE_END = ".!?:。！？"
_WORD = re.compile(r"\w+(?:[-‐]\w+)*")
# A line ending inside a hyphenated word ("state-of-the-") is a compound.
_HYPHENATED_END = re.compile(r"\w[-\u2010\x02]\w+$")
# Scripts written without spaces between words.
_UNSPACED = (
    (0x2E80, 0x2FDF),  # CJK radicals
    (0x3000, 0x30FF),  # CJK punctuation, Hiragana, Katakana
    (0x3100, 0x31FF),  # Bopomofo, Katakana extensions
    (0x3400, 0x4DBF),  # CJK extension A
    (0x4E00, 0x9FFF),  # CJK unified ideographs
    (0xF900, 0xFAFF),  # CJK compatibility ideographs
    (0xFF00, 0xFFEF),  # half- and full-width forms
    (0x20000, 0x3134F),  # CJK extensions B-G
    (0x0E00, 0x0E7F),  # Thai
    (0x0E80, 0x0EFF),  # Lao
    (0x1000, 0x109F),  # Myanmar
    (0x1780, 0x17FF),  # Khmer
)


class Vocabulary:
    """How a document spells its words: joined, hyphenated, standalone.

    Built from every block's lines, leaving out the two halves of each word
    broken at a line end, which would otherwise count as words.
    """

    def __init__(self, blocks: Iterable[Sequence[str]]) -> None:
        self.words: Counter[str] = Counter()
        self.hyphenated: set[str] = set()
        for lines in blocks:
            broken = False
            for line in lines:
                words = _WORD.findall(line.replace(PDFIUM_HYPHEN, "-").casefold())
                if broken and words:
                    words = words[1:]
                broken = line.rstrip().endswith(_HYPHENS)
                if broken and words:
                    words = words[:-1]
                for word in words:
                    if "-" in word or "‐" in word:
                        self.hyphenated.add(word.replace("‐", "-"))
                        self.words.update(re.split(r"[-‐]", word))
                    else:
                        self.words[word] += 1


def unspaced(char: str) -> bool:
    code = ord(char)
    return any(low <= code <= high for low, high in _UNSPACED)


def paragraphs(lines: Sequence[Line], vocabulary: Vocabulary) -> list[str]:
    """The block's paragraphs, each as one line of (unescaped) text."""
    return [paragraph_text(group, vocabulary) for group in paragraph_groups(lines)]


def paragraph_text(group: Sequence[Line], vocabulary: Vocabulary) -> str:
    """One paragraph's lines joined into one line of (unescaped) text."""
    return join_texts([line.text for line in group], vocabulary)


def paragraph_groups(lines: Sequence[Line]) -> list[list[Line]]:
    """The block's lines grouped into paragraphs."""
    lines = [line for line in lines if line.text]
    if not lines:
        return []
    shape = _Shape(lines)
    shape.leading = _leading(lines)
    indented = [shape.indent(line) >= INDENT * line.size for line in lines]
    hanging = sum(indented) > len(lines) - sum(indented) >= 2
    result: list[list[Line]] = [[lines[0]]]
    for index in range(1, len(lines)):
        previous, line = lines[index - 1], lines[index]
        if hanging:
            starts = not indented[index]
        else:
            starts = (
                indented[index]
                and not indented[index - 1]
                and (shape.short(previous) or shape.full(line))
            )
        if starts or _breaks(previous, line, shape):
            result.append([line])
        else:
            result[-1].append(line)
    return result


def _leading(lines: Sequence[Line]) -> float:
    """The block's usual distance between baselines (0 with too few lines to tell)."""
    gaps = sorted(
        a.baseline - b.baseline
        for a, b in zip(lines, lines[1:], strict=False)
        if 0 < a.baseline - b.baseline <= MAX_LEADING * max(a.size, b.size)
    )
    return gaps[len(gaps) // 2] if len(gaps) >= 3 else 0.0


class _Shape:
    """A block's edges, measured from the side its lines start on (the right
    for right-to-left text)."""

    def __init__(self, lines: Sequence[Line]) -> None:
        self.left = min(line.bbox.x0 for line in lines)
        self.right = max(line.bbox.x1 for line in lines)
        self.width = self.right - self.left
        self.rtl = is_rtl(" ".join(line.text for line in lines))
        self.leading = 0.0

    def indent(self, line: Line) -> float:
        return self.right - line.bbox.x1 if self.rtl else line.bbox.x0 - self.left

    def reach(self, line: Line) -> float:
        return self.right - line.bbox.x0 if self.rtl else line.bbox.x1 - self.left

    def short(self, line: Line) -> bool:
        return self.width > 0 and self.reach(line) < SHORT_LINE * self.width

    def full(self, line: Line) -> bool:
        return self.width > 0 and self.reach(line) >= FULL_LINE * self.width


def _breaks(previous: Line, line: Line, shape: _Shape) -> bool:
    size = max(line.size, previous.size)
    gap = previous.baseline - line.baseline
    if gap > max(PARAGRAPH_GAP * size, LEADING_JUMP * shape.leading):
        return True
    if max(line.size, previous.size) > STYLE_CHANGE * min(line.size, previous.size):
        return True
    if _bold(line) != _bold(previous):
        return True
    last = previous.text.rstrip()[-1:]
    first = line.text.lstrip()[:1]
    return (
        shape.short(previous)
        and last != ""
        and last in _SENTENCE_END
        and first != ""
        and not first.islower()
    )


def _bold(line: Line) -> bool:
    return all(span.bold for span in line.spans)


def join_texts(texts: Sequence[str], vocabulary: Vocabulary) -> str:
    """Lines of one paragraph (or list item) joined into one line."""
    text = texts[0].rstrip()
    for following in texts[1:]:
        following = following.strip()
        if not following:
            continue
        text = join_lines(text, following, vocabulary)
    return text.replace(PDFIUM_HYPHEN, "-")


def join_lines(text: str, following: str, vocabulary: Vocabulary) -> str:
    """`text` and the next line `following`, joined as a reader would read them."""
    if text.endswith(_HYPHENS) and len(text) >= 2 and text[-2].isalpha():
        first = following[:1]
        if unicodedata.category(first) == "Ll":
            head = _last_word(text[:-1])
            tail = following.split(maxsplit=1)[0]
            if _HYPHENATED_END.search(text[:-1]) or _keep_hyphen(head, tail, vocabulary):
                return text[:-1] + "-" + following
            return text[:-1] + following
        return text[:-1] + "-" + following if text.endswith(PDFIUM_HYPHEN) else text + following
    if text and unspaced(text[-1]) and unspaced(following[0]):
        return text + following
    return text + " " + following


def _keep_hyphen(head: str, tail: str, vocabulary: Vocabulary) -> bool:
    tail_word = _WORD.match(tail.casefold())
    if tail_word is None:
        return False
    continuation = tail_word.group()
    if "-" in continuation or "‐" in continuation:
        return True
    head = head.casefold()
    if f"{head}{continuation}" in vocabulary.words:
        return False
    if f"{head}-{continuation}" in vocabulary.hyphenated:
        return True
    if len(head) < 3 or len(continuation) < 3:
        return False
    if vocabulary.words[head] >= 1 and vocabulary.words[continuation] >= 1:
        return True
    if head in SELF_HEADS and len(continuation) >= SELF_HEADS[head]:
        return True
    if head in PARTICIPLE_HEADS and len(continuation) >= 4:
        if continuation.endswith(PARTICIPLE_ENDINGS):
            return True
    return continuation in COMPOUND_TAILS and (
        vocabulary.words[head] >= 1 or head in COMPOUND_HEADS
    )


def _last_word(text: str) -> str:
    match = re.search(r"\w+$", text)
    return match.group() if match else ""
