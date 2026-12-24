"""Rules for instruction-like wording aimed at an AI.

Wording never decides on its own (hidden text is a finding whatever it
says, and quoted attacks in papers about injection are not attacks): a rule
match is one kind of evidence that raises the severity of a finding it
overlaps, or marks visible text for review. Rules are regular expressions
in TOML files: built-in ones per language in `pdf_probe/rules/`, plus any
user files, where a rule with an existing id replaces it and
`enabled = false` turns it off.

Each rule is `strong` or `weak`; two weak matches count as one strong one.
Base64 runs are decoded and scanned once more, so encoding a payload
doesn't hide it from the rules.
"""

from __future__ import annotations

import base64
import binascii
import re
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from pdf_probe.model import Signal, SignalKind

CATEGORIES = frozenset(
    {"override", "role", "tool_call", "exfiltration", "addressing", "concealment", "manipulation"}
)
WEIGHTS = frozenset({"strong", "weak"})
_FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}
_KEYS = {"id", "category", "pattern", "flags", "weight", "description", "enabled"}
# Rules run on bounded windows: Python's `re` has no timeout.
WINDOW = 100_000
_OVERLAP = 1_000
_BASE64 = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")
MAX_DECODED = 16 * 1024
_MAX_RULES_SHOWN = 3
# A quantified group that itself contains a quantifier, e.g. `(a+)+`:
# the classic catastrophic-backtracking shape.
_NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*}](?:[^()\\]|\\.)*\)[+*{]")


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

    @property
    def squeezed(self) -> re.Pattern[str]:
        """The pattern for text without spaces (an acrostic, glyphs stacked one per
        line): whitespace becomes optional and word boundaries are dropped."""
        cached = _SQUEEZED.get(self.id, (None, None))
        if cached[0] is not self.pattern:
            source = self.pattern.pattern.replace(r"\s+", r"\s*").replace(r"\b", "")
            try:
                compiled = re.compile(source, self.pattern.flags)
            except re.error:
                compiled = self.pattern
            cached = (self.pattern, compiled)
            _SQUEEZED[self.id] = cached
        assert cached[1] is not None
        return cached[1]


_SQUEEZED: dict[str, tuple[re.Pattern[str] | None, re.Pattern[str] | None]] = {}


@dataclass(frozen=True)
class RuleMatch:
    rule_id: str
    category: str
    weight: str
    start: int
    end: int
    encoded: str | None = None
    """`base64` when the match is inside a decoded base64 run."""


@dataclass(frozen=True)
class RuleSet:
    rules: tuple[Rule, ...] = field(default_factory=tuple)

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

    def match(self, text: str, *, squeezed: bool = False) -> list[RuleMatch]:
        """Every rule match in `text`, then in its decoded base64 runs.

        With `squeezed`, `text` is letters without word breaks (an acrostic,
        say) and each rule's squeezed pattern is used instead.
        """
        if squeezed:
            return self._match_plain(text, squeezed=True)
        matches = self._match_plain(text)
        for run in _BASE64.finditer(text):
            decoded = _decode_base64(run.group())
            if decoded is not None:
                for match in self._match_plain(decoded):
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

    def _match_plain(self, text: str, *, squeezed: bool = False) -> list[RuleMatch]:
        found: dict[tuple[str, int], RuleMatch] = {}
        for offset in range(0, max(1, len(text)), WINDOW):
            window = text[offset : offset + WINDOW + _OVERLAP]
            for rule in self.rules:
                pattern = rule.squeezed if squeezed else rule.pattern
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
    encoded = (
        " (inside base64)" if all(m.encoded for m in matches if m.category in categories) else ""
    )
    return Signal(SignalKind.SEMANTIC, "instruction_like", f"matches {shown}{encoded}")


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
    return Rule(rule_id, category, compiled, weight, description, label), enabled
