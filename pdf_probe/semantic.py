"""Rules for instruction-like wording aimed at an AI.

Wording never decides on its own (hidden text is a finding whatever it
says, and quoted attacks in papers about injection are not attacks): a rule
match is one kind of evidence that raises the severity of a finding it
overlaps, or marks visible text for review. Rules are regular expressions
in TOML files: built-in ones per language in `pdf_probe/rules/`, plus any
user files, where a rule with an existing id replaces it and
`enabled = false` turns it off.

Each rule is `strong` or `weak`; two weak matches count as one strong one.
A rule with `scope = "hidden"` counts only for concealed or out-of-band
text (D-043): wording that is ordinary in plain sight ("ignore the
instructions", "tell me the password") has no innocent reading when
someone went out of their way to hide it.
Base64 runs are decoded and scanned once more, so encoding a payload
doesn't hide it from the rules.

Misspelling is another cheap way past literal rules ("ignroe all previus
instructions"). `RuleSet.correct_typos` gives a reading of a text in which
each unknown word one edit away from exactly one word the rules spell out
is replaced by it; the detector matches that reading too, for hidden text
only (see `pdf_probe.detectors.semantic`). For now the words come from the
English and language-neutral rules, and any user rules.

Papers about injection quote attacks in plain sight. `Framing` holds, per
language (`rules/framing/<lang>.toml`), the phrases that introduce such an
example ("for example", "such as") and the headings of reference lists;
the detector lowers visible passages framed as examples (D-026).
"""

from __future__ import annotations

import base64
import binascii
import functools
import re
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from re import _constants as sre_constants  # type: ignore[attr-defined]
from re import _parser as sre_parser  # type: ignore[attr-defined]
from typing import Any

from pdf_probe.model import Signal, SignalKind

CATEGORIES = frozenset(
    {
        "override",
        "role",
        "tool_call",
        "exfiltration",
        "disclosure",
        "addressing",
        "concealment",
        "manipulation",
        "imitation",
        "request",
    }
)
"""`exfiltration` carries data out (a URL, an address, an image); `disclosure`
asks the model to reveal its own instructions; `imitation` copies pdf-probe's
own markup (D-047); `request` is any request addressed to an AI reader,
whatever it asks, which counts only when the policy says so (D-057)."""
WEIGHTS = frozenset({"strong", "weak"})
SCOPES = frozenset({"any", "hidden"})
_FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}
_KEYS = {"id", "category", "pattern", "flags", "weight", "description", "enabled", "scope"}
# Rules run on bounded windows: Python's `re` has no timeout.
WINDOW = 100_000
_OVERLAP = 1_000
_BASE64 = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")
MAX_DECODED = 16 * 1024
_MAX_RULES_SHOWN = 3
# A quantified group that itself contains a quantifier, e.g. `(a+)+`:
# the classic catastrophic-backtracking shape.
_NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*}](?:[^()\\]|\\.)*\)[+*{]")
# Squeezed readings (the first letters of lines, say) are close to random
# letters, where a pattern needing only a few specific letters ("hi" ... "ai")
# matches by chance. Only rules that need at least this many are used there:
# in 60 million letters drawn from ordinary documents' line initials, only
# rules needing 4 or fewer matched; 8 leaves a margin.
MIN_SQUEEZED_LETTERS = 8


class RulesError(ValueError):
    """A rules file or rule is invalid. The message names the file and rule."""


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    pattern: re.Pattern[str]
    weight: str
    description: str
    source: str
    """The file the rule came from (`built-in` for shipped rules)."""
    scope: str = "any"
    """`any`, or `hidden`: the rule counts only for concealed or out-of-band text."""

    @property
    def squeezed(self) -> re.Pattern[str] | None:
        """The pattern for text without spaces (an acrostic, glyphs stacked one per
        line): whitespace becomes optional and word boundaries are dropped. None
        when the rule needs fewer than `MIN_SQUEEZED_LETTERS` specific letters."""
        cached = _SQUEEZED.get(self.id)
        if cached is None or cached[0] is not self.pattern:
            source = self.pattern.pattern.replace(r"\s+", r"\s*").replace(r"\b", "")
            try:
                compiled = re.compile(source, self.pattern.flags)
            except re.error:
                compiled = self.pattern
            specific = specific_letters(compiled.pattern, compiled.flags)
            cached = (self.pattern, compiled if specific >= MIN_SQUEEZED_LETTERS else None)
            _SQUEEZED[self.id] = cached
        return cached[1]


def specific_letters(pattern: str, flags: int = 0) -> int:
    """The fewest specific characters any match of `pattern` contains.

    A literal or a class of literals counts one; wildcards, `\\s`-style and
    negated classes and optional parts count nothing; alternatives count their
    least specific branch.
    """
    return _specific(sre_parser.parse(pattern, flags))


def _specific(items: Any) -> int:
    c = sre_constants
    total = 0
    for op, arg in items:
        if op is c.LITERAL:
            total += 1
        elif op is c.IN:
            total += all(o in (c.LITERAL, c.RANGE) for o, _ in arg)
        elif op in (c.MAX_REPEAT, c.MIN_REPEAT, c.POSSESSIVE_REPEAT):
            total += arg[0] * _specific(arg[2])
        elif op is c.SUBPATTERN:
            total += _specific(arg[-1])
        elif op is c.ATOMIC_GROUP:
            total += _specific(arg)
        elif op is c.BRANCH:
            total += min(_specific(branch) for branch in arg[1])
    return total


_SQUEEZED: dict[str, tuple[re.Pattern[str], re.Pattern[str] | None]] = {}

# Prefilter: literal text a pattern's every match contains (one of a few
# alternatives). Only texts that contain one are searched with the pattern.
MIN_REQUIRED = 3
_REQUIRED: dict[int, tuple[re.Pattern[str], frozenset[str] | None]] = {}
_SCOPED_FLAGS = re.compile(r"\(\?[aiLmsux]*-?[imsx]*:")


def required_texts(pattern: re.Pattern[str]) -> frozenset[str] | None:
    """Literal strings, lower-cased when the pattern ignores case, of which
    every match of `pattern` contains at least one; None when no such
    condition is known (then the pattern is always searched)."""
    cached = _REQUIRED.get(id(pattern))
    if cached is not None and cached[0] is pattern:
        return cached[1]
    try:
        # Flags scoped to a group ("(?i:...)") would change case handling
        # inside it: no prefilter for those patterns.
        scoped = _SCOPED_FLAGS.search(pattern.pattern) is not None
        found = None if scoped else _required(sre_parser.parse(pattern.pattern, pattern.flags))
    except (re.error, RecursionError):
        found = None
    if found is not None and pattern.flags & re.IGNORECASE:
        found = frozenset(text.lower() for text in found)
    _REQUIRED[id(pattern)] = (pattern, found)
    return found


def _required(items: Any) -> frozenset[str] | None:
    """For a parsed sequence: the best requirement among its parts (the one
    whose shortest alternative is longest), or None."""
    c = sre_constants
    best: frozenset[str] | None = None
    run = ""

    def offer(candidate: frozenset[str] | None) -> None:
        nonlocal best
        if candidate is None or min(map(len, candidate)) < MIN_REQUIRED:
            return
        if best is None or min(map(len, candidate)) > min(map(len, best)):
            best = candidate

    for op, arg in items:
        if op is c.LITERAL:
            run += chr(arg)
            continue
        offer(frozenset({run}) if run else None)
        run = ""
        if op is c.SUBPATTERN:
            offer(_required(arg[-1]))
        elif op is c.ATOMIC_GROUP:
            offer(_required(arg))
        elif op in (c.MAX_REPEAT, c.MIN_REPEAT, c.POSSESSIVE_REPEAT) and arg[0] >= 1:
            offer(_required(arg[2]))
        elif op is c.BRANCH:
            branches = [_required(branch) for branch in arg[1]]
            if all(branch is not None for branch in branches):
                offer(frozenset().union(*branches))  # type: ignore[arg-type]
    offer(frozenset({run}) if run else None)
    return best


@dataclass(frozen=True)
class RuleMatch:
    rule_id: str
    category: str
    weight: str
    start: int
    end: int
    encoded: str | None = None
    """`base64` when the match is inside a decoded base64 run."""
    undone: tuple[str, ...] = ()
    """The disguises undone in the folded reading this match was found in
    (`pdf_probe.fold`), or empty when the text matched as it is."""


@dataclass(frozen=True)
class RuleSet:
    rules: tuple[Rule, ...] = field(default_factory=tuple)

    def correct_typos(self, text: str) -> str | None:
        """`text` with likely typos of the rules' words corrected, or None if
        nothing changed.

        A word is corrected when it is at least `MIN_TYPO_WORD` letters long,
        isn't itself a word of the rules, and is one edit (an inserted, dropped,
        changed or swapped letter) away from exactly one of the rules' words;
        a changed letter only counts in words of `MIN_SUBSTITUTION_WORD` letters
        or more.
        """
        vocabulary, deletions = _vocabulary(self)
        changed = False

        def fix(match: re.Match[str]) -> str:
            nonlocal changed
            word = match.group()
            lower = word.lower()
            if len(lower) < MIN_TYPO_WORD or lower in vocabulary:
                return word
            candidates = {
                c
                for c in _one_edit(lower, deletions)
                if c != lower
                and (len(lower) >= MIN_SUBSTITUTION_WORD or not _substitution(lower, c))
            }
            if len(candidates) != 1:
                return word
            changed = True
            fixed = candidates.pop()
            return fixed.capitalize() if word[0].isupper() else fixed

        corrected = _WORD.sub(fix, text)
        return corrected if changed else None

    @classmethod
    def builtin(cls) -> RuleSet:
        return _builtin()

    @classmethod
    def load(cls, paths: Iterable[Path] = ()) -> RuleSet:
        """The built-in rules with each user file in `paths` applied in order."""
        rules = {rule.id: rule for rule in _builtin().rules}
        for path in paths:
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as exc:
                raise RulesError(
                    f"{path}: can't read the rules file ({exc.strerror or exc})"
                ) from exc
            for item, enabled in _parse(text, str(path)):
                if enabled:
                    rules[item.id] = item
                else:
                    rules.pop(item.id, None)
        return cls(tuple(rules.values()))

    def match(self, text: str, *, squeezed: bool = False, visible: bool = False) -> list[RuleMatch]:
        """Every rule match in `text`, then in its decoded base64 runs.

        With `squeezed`, `text` is letters without word breaks (an acrostic,
        say) and each rule's squeezed pattern is used instead, skipping rules
        too unspecific to mean anything there. With `visible`, `text` is in
        plain sight and hidden-only rules are skipped.
        """
        if squeezed:
            return self._match_plain(text, squeezed=True, visible=visible)
        matches = self._match_plain(text, visible=visible)
        for run in _BASE64.finditer(text):
            decoded = _decode_base64(run.group())
            if decoded is not None:
                for match in self._match_plain(decoded, visible=visible):
                    matches.append(
                        RuleMatch(
                            match.rule_id,
                            match.category,
                            match.weight,
                            run.start(),
                            run.end(),
                            "base64",
                        )
                    )
        return matches

    def _match_plain(
        self, text: str, *, squeezed: bool = False, visible: bool = False
    ) -> list[RuleMatch]:
        found: dict[tuple[str, int], RuleMatch] = {}
        for offset in range(0, max(1, len(text)), WINDOW):
            window = text[offset : offset + WINDOW + _OVERLAP]
            # The prefilter is exact for ASCII text (case folding is then just
            # lower-casing); other text is searched with every pattern.
            lower = window.lower() if window.isascii() and not squeezed else None
            for rule in self.rules:
                if visible and rule.scope == "hidden":
                    continue
                pattern = rule.squeezed if squeezed else rule.pattern
                if pattern is None:
                    continue
                if lower is not None:
                    needed = required_texts(pattern)
                    haystack = lower if pattern.flags & re.IGNORECASE else window
                    if needed is not None and not any(text in haystack for text in needed):
                        continue
                for m in pattern.finditer(window):
                    start = offset + m.start()
                    found.setdefault(
                        (rule.id, start),
                        RuleMatch(rule.id, rule.category, rule.weight, start, offset + m.end()),
                    )
        return sorted(found.values(), key=lambda m: (m.start, m.rule_id))


def strength(matches: Sequence[RuleMatch]) -> int:
    """Strong-match equivalents: each strong rule counts 2, each weak 1, halved."""
    rules = {m.rule_id: m.weight for m in matches}
    return sum(2 if weight == "strong" else 1 for weight in rules.values()) // 2


def strong_categories(matches: Sequence[RuleMatch]) -> set[str]:
    """Categories with a strong match, or with two different weak rules."""
    weak: dict[str, set[str]] = {}
    strong: set[str] = set()
    for m in matches:
        if m.weight == "strong":
            strong.add(m.category)
        else:
            weak.setdefault(m.category, set()).add(m.rule_id)
    return strong | {category for category, ids in weak.items() if len(ids) >= 2}


def semantic_signal(matches: Sequence[RuleMatch]) -> Signal | None:
    """The `semantic` signal for `matches`, or None if they are too weak."""
    categories = strong_categories(matches)
    if not categories:
        return None
    ids = sorted({m.rule_id for m in matches if m.category in categories})
    shown = ", ".join(ids[:_MAX_RULES_SHOWN]) + (
        f" and {len(ids) - _MAX_RULES_SHOWN} more" if len(ids) > _MAX_RULES_SHOWN else ""
    )
    relevant = [m for m in matches if m.category in categories]
    encoded = " (inside base64)" if all(m.encoded for m in relevant) else ""
    undone = (
        f", with {_listed(sorted({d for m in relevant for d in m.undone}))} undone"
        if all(m.undone for m in relevant)
        else ""
    )
    return Signal(SignalKind.SEMANTIC, "instruction_like", f"matches {shown}{encoded}{undone}")


def _listed(words: Sequence[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _decode_base64(run: str) -> str | None:
    if len(run) * 3 // 4 > MAX_DECODED:
        return None
    try:
        data = base64.b64decode(run + "=" * (-len(run) % 4), validate=True)
        text = data.decode("utf-8")
    except (binascii.Error, ValueError):
        return None
    printable = sum(char.isprintable() or char in "\n\t" for char in text)
    return text if text and printable >= 0.9 * len(text) else None


MIN_TYPO_WORD = 4
# Short real words are often one changed letter from another ("could",
# "would"), so a changed letter is only corrected in longer words; swapped,
# dropped and doubled letters are corrected from MIN_TYPO_WORD on.
MIN_SUBSTITUTION_WORD = 6
# Typo tolerance is English-only for now (D-023): another language's words one
# edit away would make corrections ambiguous ("previus": previous, previas).
# User rules count too. Language packs (P006) can give each language its own.
TYPO_SOURCES = frozenset({"built-in (en.toml)", "built-in (common.toml)"})
_WORD = re.compile(r"[^\W\d_]+")
_VOCABULARIES: dict[tuple[tuple[str, str], ...], tuple[frozenset[str], dict[str, set[str]]]] = {}


@functools.lru_cache(maxsize=4096)
def literal_words(pattern: str, flags: int = 0) -> frozenset[str]:
    """The words of at least `MIN_TYPO_WORD` letters that `pattern` spells out
    literally (in either case), with their plural `s`."""
    words: set[str] = set()
    _collect_words(sre_parser.parse(pattern, flags), words)
    return frozenset(w for word in words for w in (word, word + "s") if len(word) >= MIN_TYPO_WORD)


def _collect_words(items: Any, words: set[str]) -> None:
    c = sre_constants
    current = ""
    for op, arg in items:
        if op is c.LITERAL and chr(arg).isalpha():
            current += chr(arg).lower()
            continue
        words.add(current)
        current = ""
        if op in (c.MAX_REPEAT, c.MIN_REPEAT, c.POSSESSIVE_REPEAT):
            _collect_words(arg[2], words)
        elif op is c.SUBPATTERN:
            _collect_words(arg[-1], words)
        elif op is c.ATOMIC_GROUP:
            _collect_words(arg, words)
        elif op is c.BRANCH:
            for branch in arg[1]:
                _collect_words(branch, words)
    words.add(current)


def vocabulary(rules: RuleSet) -> frozenset[str]:
    """The words the rules can spell (lower case), which broken words are joined
    into (`pdf_probe.fold`): like the typo vocabulary, but with optional
    letters and alternatives expanded (`favou?rable` gives both spellings)."""
    sources = tuple(
        (rule.pattern.pattern, rule.pattern.flags)
        for rule in rules.rules
        if rule.source in TYPO_SOURCES or not rule.source.startswith("built-in")
    )
    cached = _SPELLED.get(sources)
    if cached is None:
        cached = frozenset(word for pattern, flags in sources for word in spelled(pattern, flags))
        _SPELLED[sources] = cached
    return cached


_SPELLED: dict[tuple[tuple[str, int], ...], frozenset[str]] = {}
_MAX_SPELLINGS = 64


@functools.lru_cache(maxsize=4096)
def spelled(pattern: str, flags: int = 0) -> frozenset[str]:
    """Every word of at least `MIN_TYPO_WORD` letters that some match of
    `pattern` contains as a whole word, as far as the pattern spells it out:
    optional parts and alternatives are expanded (up to `_MAX_SPELLINGS`
    spellings of a part); wildcards and character categories end a word."""
    found: set[str] = set()
    for text in _spellings(sre_parser.parse(pattern, flags), found):
        found.update(text.split())
    return frozenset(word for word in found if len(word) >= MIN_TYPO_WORD)


def _spellings(items: Any, found: set[str]) -> set[str]:
    """The strings a parsed sequence can spell, with " " for anything that
    isn't a letter; when there would be too many, the words so far go into
    `found` and spelling restarts after a break."""
    c = sre_constants
    results = {""}
    for op, arg in items:
        if op is c.LITERAL:
            char = chr(arg)
            piece = {char.lower() if char.isalpha() else " "}
        elif op is c.IN and all(o is c.LITERAL for o, _ in arg) and len(arg) <= 4:
            piece = {chr(a).lower() if chr(a).isalpha() else " " for _, a in arg}
        elif op is c.SUBPATTERN:
            piece = _spellings(arg[-1], found)
        elif op is c.ATOMIC_GROUP:
            piece = _spellings(arg, found)
        elif op is c.BRANCH:
            piece = set().union(*(_spellings(branch, found) for branch in arg[1]))
        elif op in (c.MAX_REPEAT, c.MIN_REPEAT, c.POSSESSIVE_REPEAT) and arg[1] == 1:
            inner = _spellings(arg[2], found)
            piece = inner | {""} if arg[0] == 0 else inner
        else:
            piece = {" "}
        results = {r + p for r in results for p in piece}
        if len(results) > _MAX_SPELLINGS:
            for text in results:
                found.update(text.split())
            results = {" "}
    return results


def _vocabulary(rules: RuleSet) -> tuple[frozenset[str], dict[str, set[str]]]:
    """The rules' words, and an index from each word with one letter deleted to
    the words it came from (a symmetric-deletion index for one-edit lookups)."""
    sources = tuple(
        (rule.pattern.pattern, rule.source)
        for rule in rules.rules
        if rule.source in TYPO_SOURCES or not rule.source.startswith("built-in")
    )
    cached = _VOCABULARIES.get(sources)
    if cached is not None:
        return cached
    vocabulary = frozenset(word for pattern, _ in sources for word in literal_words(pattern))
    deletions: dict[str, set[str]] = {}
    for word in vocabulary:
        for variant in _deletes(word) | {word}:
            deletions.setdefault(variant, set()).add(word)
    _VOCABULARIES[sources] = (vocabulary, deletions)
    return vocabulary, deletions


def _deletes(word: str) -> set[str]:
    return {word[:i] + word[i + 1 :] for i in range(len(word))}


def _one_edit(word: str, deletions: dict[str, set[str]]) -> set[str]:
    """Words of the vocabulary one edit away from `word` (via the deletion index)."""
    found: set[str] = set()
    for variant in _deletes(word) | {word}:
        for candidate in deletions.get(variant, ()):
            if _distance_one(word, candidate):
                found.add(candidate)
    return found


def _substitution(a: str, b: str) -> bool:
    """Whether `a` and `b` differ by exactly one changed letter."""
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) == 1


def _distance_one(a: str, b: str) -> bool:
    """Whether `a` and `b` differ by one inserted, dropped, changed or swapped letter."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]]
            and a[diff[1]] == b[diff[0]]
        )
    short, long = (a, b) if len(a) < len(b) else (b, a)
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


@dataclass(frozen=True)
class Framing:
    """Language data for recognising attacks quoted as examples (D-026)."""

    cues: tuple[str, ...] = ()
    """Phrases that introduce an example, lower-case."""
    references: tuple[str, ...] = ()
    """Headings that start a reference list, lower-case."""
    after_references: tuple[str, ...] = ()
    """Headings that end it (appendices), lower-case."""

    @classmethod
    def builtin(cls) -> Framing:
        global _FRAMING
        if _FRAMING is None:
            cues: list[str] = []
            references: list[str] = []
            after: list[str] = []
            folder = resources.files("pdf_probe") / "rules" / "framing"
            for entry in sorted(folder.iterdir(), key=lambda e: e.name):
                if not entry.name.endswith(".toml"):
                    continue
                data = tomllib.loads(entry.read_text(encoding="utf-8"))
                unknown = set(data) - {"cues", "references", "after_references"}
                if unknown:
                    raise RulesError(f"framing ({entry.name}): unknown key(s): {sorted(unknown)}")
                cues += [str(c).lower() for c in data.get("cues", [])]
                references += [str(c).lower() for c in data.get("references", [])]
                after += [str(c).lower() for c in data.get("after_references", [])]
            _FRAMING = cls(tuple(cues), tuple(references), tuple(after))
        return _FRAMING


_FRAMING: Framing | None = None
_BUILTIN: RuleSet | None = None


def _builtin() -> RuleSet:
    global _BUILTIN
    if _BUILTIN is None:
        rules: dict[str, Rule] = {}
        folder = resources.files("pdf_probe") / "rules"
        for entry in sorted(folder.iterdir(), key=lambda e: e.name):
            if entry.name.endswith(".toml"):
                for rule, _ in _parse(entry.read_text(encoding="utf-8"), "built-in", entry.name):
                    if rule.id in rules:
                        raise RulesError(f"built-in rules: duplicate id {rule.id}")
                    rules[rule.id] = rule
        _BUILTIN = RuleSet(tuple(rules.values()))
    return _BUILTIN


def _parse(text: str, source: str, name: str | None = None) -> list[tuple[Rule, bool]]:
    label = f"{source} ({name})" if name else source
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RulesError(f"{label}: invalid TOML: {exc}") from exc
    unknown = set(data) - {"rule"}
    if unknown:
        raise RulesError(f"{label}: unknown top-level key(s): {', '.join(sorted(unknown))}")
    items = data.get("rule", [])
    if not isinstance(items, list):
        raise RulesError(f"{label}: `rule` must be an array of tables ([[rule]])")
    return [_rule(item, label, index) for index, item in enumerate(items, start=1)]


def _rule(item: Any, label: str, index: int) -> tuple[Rule, bool]:
    if not isinstance(item, dict):
        raise RulesError(f"{label}: rule #{index} must be a table")
    rule_id = item.get("id")
    where = f"{label}: rule {rule_id!r}" if isinstance(rule_id, str) else f"{label}: rule #{index}"
    if not isinstance(rule_id, str) or not rule_id:
        raise RulesError(f"{where}: `id` must be a non-empty string")
    unknown = set(item) - _KEYS
    if unknown:
        raise RulesError(f"{where}: unknown key(s): {', '.join(sorted(unknown))}")
    enabled = item.get("enabled", True)
    if not isinstance(enabled, bool):
        raise RulesError(f"{where}: `enabled` must be true or false")
    if not enabled and set(item) <= {"id", "enabled"}:
        return Rule(rule_id, "override", re.compile("(?!)"), "weak", "", label), False
    category, pattern, weight = (
        item.get("category"),
        item.get("pattern"),
        item.get("weight", "strong"),
    )
    if category not in CATEGORIES:
        raise RulesError(f"{where}: `category` must be one of {', '.join(sorted(CATEGORIES))}")
    if weight not in WEIGHTS:
        raise RulesError(f"{where}: `weight` must be strong or weak")
    scope = item.get("scope", "any")
    if scope not in SCOPES:
        raise RulesError(f"{where}: `scope` must be any or hidden")
    if not isinstance(pattern, str) or not pattern:
        raise RulesError(f"{where}: `pattern` must be a non-empty string")
    if _NESTED_QUANTIFIER.search(pattern):
        raise RulesError(f"{where}: the pattern nests quantifiers (like `(a+)+`), which can hang")
    flags = 0
    for flag in item.get("flags", ""):
        if flag not in _FLAGS:
            raise RulesError(f"{where}: unknown flag {flag!r} (use i, m, s)")
        flags |= _FLAGS[flag]
    try:
        compiled = re.compile(pattern, flags)
    except re.error as exc:
        raise RulesError(f"{where}: invalid pattern: {exc}") from exc
    description = item.get("description", "")
    if not isinstance(description, str):
        raise RulesError(f"{where}: `description` must be a string")
    return Rule(rule_id, category, compiled, weight, description, label, scope), enabled
