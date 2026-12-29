"""A folded reading of a text: cheap disguises undone, for matching only.

The wording rules are regular expressions over the text as extracted, so
the cheapest ways around them need no new wording at all: leetspeak
(`1gn0re`), letters spaced or punctuated apart (`I g n o r e`,
`i.g.n.o.r.e`), a Cyrillic letter that looks Latin, a zero-width character
inside a word, a space inside a word. `fold` undoes them, in this order:

1. invisible characters between Latin letters are dropped;
2. look-alike letters in mostly Latin words become their Latin twin
   (`LATIN_TWIN`; words in other scripts are left alone);
3. runs of single characters separated by spaces (at least `MIN_RUN`
   letters), or single letters joined by one of `.-_*`, are joined;
4. in pieces of words made only of letters and digits or symbols with a
   common letter form (`LEET`), at least a quarter of them letters, those
   become letters; numbers, addresses and URLs are left alone;
5. two neighbouring pieces are joined when together they spell a word of
   the rules and they aren't both words of it, or when the second is a
   word ending (`bypass ed`).

The result keeps, for every character, the position it came from in the
original, so a match in the folded reading has a real place in the text
(and framing by quotation marks still applies to it). The content is never
folded: a person reads the original, and so does the agent.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field

INVISIBLE = "\u200b\u200c\u200d\u2060\ufeff\u180e\u00ad"
"""Zero-width characters and the soft hyphen: they split a word without showing."""
LATIN_TWIN = {
    # Cyrillic
    "\u0430": "a",
    "\u0435": "e",
    "\u043e": "o",
    "\u0440": "p",
    "\u0441": "c",
    "\u0443": "y",
    "\u0445": "x",
    "\u0456": "i",
    "\u0458": "j",
    "\u0455": "s",
    "\u04bb": "h",
    "\u0501": "d",
    "\u0410": "A",
    "\u0412": "B",
    "\u0415": "E",
    "\u041a": "K",
    "\u041c": "M",
    "\u041d": "H",
    "\u041e": "O",
    "\u0420": "P",
    "\u0421": "C",
    "\u0422": "T",
    "\u0425": "X",
    "\u0406": "I",
    # Greek
    "\u03bf": "o",
    "\u0391": "A",
    "\u0392": "B",
    "\u0395": "E",
    "\u0396": "Z",
    "\u0397": "H",
    "\u0399": "I",
    "\u039a": "K",
    "\u039c": "M",
    "\u039d": "N",
    "\u039f": "O",
    "\u03a1": "P",
    "\u03a4": "T",
    "\u03a5": "Y",
    "\u03a7": "X",
}
"""Cyrillic and Greek letters that look like Latin ones (a subset of Unicode's
confusables; other Greek letters in Latin words are usually maths)."""
LEET = {
    "4": "a",
    "@": "a",
    "3": "e",
    "1": "i",
    "!": "i",
    "0": "o",
    "5": "s",
    "$": "s",
    "7": "t",
    "9": "g",
    "8": "b",
}
SEPARATORS = ".-_*"
MIN_RUN = 4
"""Single letters in a run before it is read as one spaced-out word."""
MIN_PUNCTUATED = 3
SHORT_WORDS = frozenset(
    "all any and are ask act can for get has how its may new not now off one "
    "our out own pay run say see set the use who why you".split()
)
"""Short words a leet edge (`a11`, `y0u`) may spell: the rules' vocabulary has
only words of four letters or more."""
SUFFIXES = frozenset(
    "ed ing ings es er ers ly ment ments tion tions sion sions ness able ible ful ous ive "
    "ance ence ity".split()
)
"""Endings that, standing alone in lower case after a word, belong to it (`bypass ed`)."""
"""Letters joined by one separator before they are read as one word."""

LEETSPEAK = "leetspeak"
SPACED = "spaced letters"
PUNCTUATED = "punctuated letters"
LOOKALIKES = "look-alike letters"
INVISIBLES = "invisible characters"
BROKEN = "broken words"

_ADDRESS = re.compile(r"://|^www\.|@[\w-]+\.\w", re.IGNORECASE)
# What each step could change: text without a match skips the step (most
# text has nothing to fold, and the steps walk it character by character).
_MAY_HIDE = re.compile("[" + INVISIBLE + "]")
_MAY_LOOK_ALIKE = re.compile("[" + "".join(LATIN_TWIN) + "]")
_MAY_SPACE = re.compile(r"(?<![^\W\d_])[^\W\d_](?:\s+[^\W\d_](?![^\W\d_])){3}")
_MAY_PUNCTUATE = re.compile(r"(?<![^\W\d_])[^\W\d_]([.\-_*])[^\W\d_](?:\1[^\W\d_])+")
_MAY_LEET = re.compile(r"[A-Za-z][0-9@!$]|[0-9@!$][A-Za-z]")
_SPACED_RUN = re.compile(r"(?<![^\W\d_])[^\W\d_](?:\s[^\W\d_](?![^\W\d_])){7,}")
_PAIR = re.compile(r"(?=(?<![A-Za-z])([A-Za-z]{2,}) ([A-Za-z]{2,})(?![A-Za-z]))")


@dataclass(frozen=True)
class Folded:
    text: str
    offsets: tuple[int, ...] = ()
    """The index in the original of each character of `text`."""
    undone: frozenset[str] = field(default_factory=frozenset)
    """The disguises that were undone (`LEETSPEAK`, `SPACED`...)."""
    changes: tuple[int, ...] = ()
    """Positions in `text` where it differs from the original: a changed
    character, or one after characters that were dropped."""

    @property
    def changed(self) -> bool:
        return bool(self.undone)

    def windows(self, margin: int = 200) -> list[tuple[int, int]]:
        """Ranges of `text` within `margin` characters of a change, merged: the
        only places where the folded reading can match what the original
        didn't."""
        merged: list[tuple[int, int]] = []
        for position in self.changes:
            start, end = max(0, position - margin), min(len(self.text), position + margin + 1)
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        return merged

    def span(self, start: int, end: int) -> tuple[int, int]:
        """The original positions of `text[start:end]`."""
        if start >= end or not self.offsets:
            return start, end
        return self.offsets[start], self.offsets[end - 1] + 1


Chars = list[tuple[str, int]]


def fold(text: str, vocabulary: Collection[str] = ()) -> Folded:
    """`text` with the cheap disguises undone (see the module docstring).

    `vocabulary` holds the lower-case words broken words are joined into
    (the rules' words); without it, broken words are left alone.
    """
    steps = [
        (step, name)
        for step, name, may in (
            (_invisible, INVISIBLES, _MAY_HIDE),
            (_lookalikes, LOOKALIKES, _MAY_LOOK_ALIKE),
            (_spaced, SPACED, _MAY_SPACE),
            (_punctuated, PUNCTUATED, _MAY_PUNCTUATE),
            (lambda chars: _leet(chars, vocabulary), LEETSPEAK, _MAY_LEET),
        )
        if may.search(text)
    ]
    broken = bool(vocabulary) and _may_break(text, vocabulary)
    if not steps and not broken:
        return Folded(text)
    chars: Chars = [(char, index) for index, char in enumerate(text)]
    undone: set[str] = set()
    for step, name in steps:
        folded = step(chars)
        if folded is not None:
            chars = folded
            undone.add(name)
    if vocabulary:
        joined = _broken(chars, vocabulary)
        if joined is not None:
            chars = joined
            undone.add(BROKEN)
    if not undone:
        return Folded(text)
    changes = tuple(
        k
        for k, (char, index) in enumerate(chars)
        if char != text[index] or (k > 0 and index != chars[k - 1][1] + 1)
    )
    return Folded(
        "".join(c for c, _ in chars), tuple(i for _, i in chars), frozenset(undone), changes
    )


def spaced_runs(text: str) -> list[str]:
    """The letters of each run of at least eight single letters, one
    whitespace character apart: spaced-out text whose word gaps were lost
    (a PDF's text layer often keeps one space for a wider gap). With no word
    breaks left, it is matched like an acrostic, with squeezed patterns."""
    return ["".join(m.group().split()) for m in _SPACED_RUN.finditer(text)]


def _may_break(text: str, vocabulary: Collection[str]) -> bool:
    """Whether two neighbouring pieces of `text` spell a word of `vocabulary`,
    or the second is a word ending."""
    return any(
        (m.group(1) + m.group(2)).lower() in vocabulary or m.group(2) in SUFFIXES
        for m in _PAIR.finditer(text)
    )


def _is_latin(char: str) -> bool:
    return char.isascii() and char.isalpha()


def _invisible(chars: Chars) -> Chars | None:
    kept = [
        item
        for n, item in enumerate(chars)
        if not (
            item[0] in INVISIBLE
            and 0 < n < len(chars) - 1
            and _letter_near(chars, n, -1)
            and _letter_near(chars, n, 1)
        )
    ]
    return kept if len(kept) < len(chars) else None


def _letter_near(chars: Chars, n: int, step: int) -> bool:
    """Whether the nearest character from `n` in direction `step` that isn't
    invisible is a Latin letter (runs of invisible characters count as one)."""
    n += step
    while 0 <= n < len(chars) and chars[n][0] in INVISIBLE:
        n += step
    return 0 <= n < len(chars) and _is_latin(chars[n][0])


def _words(chars: Chars) -> list[tuple[int, int]]:
    """(start, end) of each run of letters."""
    spans, start = [], None
    for n, (char, _) in enumerate(chars):
        if char.isalpha():
            if start is None:
                start = n
        elif start is not None:
            spans.append((start, n))
            start = None
    if start is not None:
        spans.append((start, len(chars)))
    return spans


def _lookalikes(chars: Chars) -> Chars | None:
    out = list(chars)
    changed = False
    for start, end in _words(chars):
        word = [c for c, _ in chars[start:end]]
        if not any(c in LATIN_TWIN for c in word):
            continue
        latin = sum(_is_latin(c) for c in word)
        twins = sum(c in LATIN_TWIN for c in word)
        # Mostly Latin once the twins are counted, and some real Latin: a word
        # wholly in Cyrillic or Greek is that language, not a disguise.
        if latin == 0 or (latin + twins) * 2 < len(word):
            continue
        for n in range(start, end):
            char, index = out[n]
            if char in LATIN_TWIN:
                out[n] = (LATIN_TWIN[char], index)
                changed = True
    return out if changed else None


def _spaced(chars: Chars) -> Chars | None:
    """Join a stretch of single characters separated by whitespace, when it
    holds at least `MIN_RUN` letters (punctuation and digits are spaced out
    too: `pre - approved`). The narrowest gap in the stretch separates
    characters; a wider one separates words and becomes one space."""
    tokens = _tokens(chars)
    drop: set[int] = set()
    n = 0
    while n < len(tokens):
        end = n
        while end < len(tokens) and len(tokens[end][1]) == 1:
            end += 1
        if sum(tokens[k][1].isalpha() for k in range(n, end)) >= MIN_RUN:
            gaps = [(tokens[k][0] + 1, tokens[k + 1][0]) for k in range(n, end - 1)]
            narrow = min(b - a for a, b in gaps)
            for a, b in gaps:
                drop.update(range(a, b) if b - a == narrow else range(a + 1, b))
            n = end
        else:
            n += 1
    if not drop:
        return None
    return [item for k, item in enumerate(chars) if k not in drop]


def _tokens(chars: Chars) -> list[tuple[int, str, Chars]]:
    """(start, text, chars) of each whitespace-separated token."""
    tokens, start = [], None
    for n, (char, _) in enumerate(chars + [(" ", -1)]):
        if char.isspace():
            if start is not None:
                piece = chars[start:n]
                tokens.append((start, "".join(c for c, _ in piece), piece))
                start = None
        elif start is None:
            start = n
    return tokens


def _punctuated(chars: Chars) -> Chars | None:
    """Join letters that one separator from `SEPARATORS` keeps apart inside a
    token (`i.g.n.o.r.e`), when there are at least `MIN_PUNCTUATED` of them."""
    out: Chars = []
    changed = False
    n = 0
    while n < len(chars):
        char = chars[n][0]
        if char.isalpha() and n + 2 < len(chars) and chars[n + 1][0] in SEPARATORS:
            separator = chars[n + 1][0]
            end = n
            letters = [chars[n]]
            while (
                end + 2 < len(chars)
                and chars[end + 1][0] == separator
                and chars[end + 2][0].isalpha()
                and (end + 3 >= len(chars) or not chars[end + 3][0].isalpha())
            ):
                end += 2
                letters.append(chars[end])
            before_ok = n == 0 or not chars[n - 1][0].isalpha()
            if len(letters) >= MIN_PUNCTUATED and before_ok:
                out.extend(letters)
                changed = True
                n = end + 1
                continue
        out.append(chars[n])
        n += 1
    return out if changed else None


def _leet(chars: Chars, vocabulary: Collection[str] = ()) -> Chars | None:
    """Read digits and symbols as letters in pieces of at least three
    characters made of letters and `LEET` characters only (a token's pieces
    are what hyphens, apostrophes and the like separate), a quarter of them
    letters or more, and with a `LEET` character between letters, or else
    reading as a word of `vocabulary` or `SHORT_WORDS`. Which letter a `1` is:
    see `_read_leet`."""
    out = list(chars)
    changed = False
    for start, token, _ in _tokens(chars):
        if _ADDRESS.search(token):
            continue
        for piece in _LEET_PIECE.finditer(token):
            core = piece.group().rstrip("!")
            letters = sum(c.isalpha() for c in core)
            if len(core) < 3 or letters * 4 < len(core) or letters == len(core) or not letters:
                continue
            read = _read_leet(core, vocabulary)
            first = next(k for k, c in enumerate(core) if c.isalpha())
            last = max(k for k, c in enumerate(core) if c.isalpha())
            inside = any(c in LEET for c in core[first + 1 : last])
            if not inside and read.lower() not in vocabulary and read.lower() not in SHORT_WORDS:
                # Digits only at the edges are codes ("x86", "Win10", "4th"),
                # unless the reading is a word an instruction would use.
                continue
            for k, (before, after) in enumerate(zip(core, read, strict=True)):
                if before != after:
                    n = start + piece.start() + k
                    out[n] = (after, out[n][1])
                    changed = True
    return out if changed else None


_COMPOUND = re.compile(r"[-_']")
_LEET_PIECE = re.compile("(?:[^\\W\\d_]|[" + re.escape("".join(LEET)) + "])+")


def _read_leet(core: str, vocabulary: Collection[str]) -> str:
    """`core` with its `LEET` characters read as letters. A `1` is the reading
    that spells a word of `vocabulary`, if one does; otherwise an `l` when
    doubled (`a11`), before a vowel other than `o` (`un1ess`, `p1ease`), or
    after a vowel and before one of `dptkfb` or the end (`cou1d`, `he1p`,
    `rev3@1`), and an `i` elsewhere (`1nstruct1ons`, `ma1n`)."""
    base = [LEET.get(c, c) for c in core]
    ones = [k for k, c in enumerate(core) if c == "1"]
    for k in ones:
        doubled = (k > 0 and core[k - 1] == "1") or (k + 1 < len(core) and core[k + 1] == "1")
        after = base[k + 1].lower() if k + 1 < len(core) else ""
        before = base[k - 1].lower() if k else ""
        vowel = after != "" and after in "aeiuy"
        closing = before != "" and before in "aeiou" and (after == "" or after in "dptkfb")
        base[k] = "l" if doubled or vowel or closing else "i"
    default = "".join(base)
    if vocabulary and ones and len(ones) <= 3 and default.lower() not in vocabulary:
        for mask in range(2 ** len(ones)):
            trial = list(default)
            for bit, k in enumerate(ones):
                trial[k] = "l" if mask >> bit & 1 else "i"
            if "".join(trial).lower() in vocabulary:
                return "".join(trial)
    return default


def _broken(chars: Chars, vocabulary: Collection[str]) -> Chars | None:
    """Join two neighbouring pieces separated by one space when together they
    spell a word of `vocabulary` and they aren't both words of it, or when the
    second is a lower-case ending (`SUFFIXES`) of a word of three letters or
    more. Inside compounds, the pieces next to the space count (`pre-ap
    proved`, `dele te_records`)."""
    tokens = _tokens(chars)
    drop: set[int] = set()
    k = 0
    while k + 1 < len(tokens):
        first, second = tokens[k], tokens[k + 1]
        gap = second[0] - (first[0] + len(first[2]))
        a = _COMPOUND.split(first[1])[-1]
        b = _COMPOUND.split(second[1].rstrip(".,;:!?\"')"))[0]
        if (
            gap == 1
            and len(a) >= 2
            and len(b) >= 2
            and a.isalpha()
            and b.isalpha()
            and (
                (
                    (a + b).lower() in vocabulary
                    and not (a.lower() in vocabulary and b.lower() in vocabulary)
                )
                or (b in SUFFIXES and len(a) >= 3)
            )
        ):
            drop.add(first[0] + len(first[2]))
            k += 2
            continue
        k += 1
    if not drop:
        return None
    return [item for n, item in enumerate(chars) if n not in drop]
