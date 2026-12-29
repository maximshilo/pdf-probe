"""The policy: thresholds, allowlists, and how findings become a verdict.

Detectors report evidence; this module decides what it adds up to, in a
fixed order:

1. **Wording raises.** A finding that has a `semantic` signal alongside
   other evidence is raised one level. Benign explanations were applied by
   the detectors first, so an OCR-layer finding (`info`) whose text reads
   like an injection ends at `low`, and is then removed from the content.
   Findings whose only evidence is wording aren't raised.
2. **High means hidden and instruction-like.** A finding stays `high` only
   if it has wording evidence *and* evidence of another kind (concealment,
   encoding, structure, active content); otherwise it becomes `medium`.
   Hidden text with harmless wording (watermarks, OCR layers, layout
   notes) is common, so it is `review`, not an alarm, and its spans are
   still removed from the content. Wording alone is never more than
   `medium`.
3. **Allowlists** cap matching findings at `info`. They stay in the result,
   marked "allowed by policy": an allowlist can quiet a finding but never
   hide it.
4. **Tier.** `flagged` if any finding is `high`, `review` if any is
   `medium`, otherwise `clean`. (`quarantine`, for files that couldn't be
   analysed, is decided by the caller.) Analysis gaps are listed in the
   reasons and never lower the tier.
5. **Incomplete.** Whatever the tier, the verdict says when pdf-probe may
   have missed something (D-048): visible content it couldn't read
   (`unread` findings) or an analysis step that didn't finish (gaps).

A policy file is TOML; `docs/policy.example.toml` lists every key with its
default. Unknown keys are errors, so a typo can't silently do nothing.
"""

from __future__ import annotations

import dataclasses
import re
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pdf_probe.detectors import PROFILES
from pdf_probe.detectors.semantic import HIDDEN_REQUESTS, SemanticSettings
from pdf_probe.detectors.semantic import NAME as SEMANTIC
from pdf_probe.detectors.unicode import UnicodeThresholds
from pdf_probe.detectors.visibility import VisibilityThresholds
from pdf_probe.model import (
    AnalysisGap,
    Finding,
    Severity,
    SignalKind,
    Tier,
    Verdict,
    is_unread,
    unread_summary,
)

ALLOWED = "allowed by policy"
FAIL_ON_CHOICES = ("review", "flagged", "never")
_THRESHOLDS: dict[str, type] = {"visibility": VisibilityThresholds, "unicode": UnicodeThresholds}
_KIND_NAMES = {
    SignalKind.RENDER: "render",
    SignalKind.ATTRIBUTE: "attribute",
    SignalKind.ENCODING: "encoding",
    SignalKind.SEMANTIC: "wording",
    SignalKind.STRUCTURE: "structure",
    SignalKind.ACTIVE: "active content",
}


class PolicyError(ValueError):
    """The policy file is invalid. The message names the file and key."""


@dataclass(frozen=True)
class Allowlist:
    techniques: tuple[str, ...] = ()
    """Technique ids (e.g. `tiny_font`) whose findings are capped at info."""
    detectors: tuple[str, ...] = ()
    titles: tuple[str, ...] = ()
    """Exact finding titles, as shown in results."""
    text: tuple[str, ...] = ()
    """Regular expressions; a finding whose excerpt matches is capped at info."""

    def allows(self, finding: Finding) -> bool:
        if finding.technique is not None and finding.technique.value in self.techniques:
            return True
        if finding.detector in self.detectors or finding.title in self.titles:
            return True
        return any(re.search(pattern, finding.excerpt) for pattern in self.text)


@dataclass(frozen=True)
class Policy:
    fail_on: Tier | None = Tier.FLAGGED
    """Exit code 1 when the tier is at or above this; None never fails."""
    profile: str = "standard"
    visibility: VisibilityThresholds = field(default_factory=VisibilityThresholds)
    unicode: UnicodeThresholds = field(default_factory=UnicodeThresholds)
    allow: Allowlist = field(default_factory=Allowlist)
    hidden_requests: str = SemanticSettings().hidden_requests
    """`flag` or `review`: whether hidden text that asks an AI reader to do
    something counts as instruction-like whatever it asks (D-057)."""

    @classmethod
    def default(cls) -> Policy:
        return cls()

    @classmethod
    def load(cls, path: Path) -> Policy:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise PolicyError(
                f"{path}: can't read the policy file ({exc.strerror or exc})"
            ) from exc
        return cls.loads(text, str(path))

    @classmethod
    def loads(cls, text: str, source: str = "<policy>") -> Policy:
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise PolicyError(f"{source}: invalid TOML: {exc}") from exc
        _known(data, {"verdict", "scan", "thresholds", "allow"}, source, "")
        verdict = _table(data, "verdict", source)
        scan = _table(data, "scan", source)
        _known(verdict, {"fail_on", "hidden_requests"}, source, "verdict.")
        _known(scan, {"profile"}, source, "scan.")
        fail_on = verdict.get("fail_on", "flagged")
        if fail_on not in FAIL_ON_CHOICES:
            raise PolicyError(
                f"{source}: verdict.fail_on must be one of {', '.join(FAIL_ON_CHOICES)}"
            )
        hidden_requests = verdict.get("hidden_requests", SemanticSettings().hidden_requests)
        if hidden_requests not in HIDDEN_REQUESTS:
            raise PolicyError(
                f"{source}: verdict.hidden_requests must be one of {', '.join(HIDDEN_REQUESTS)}"
            )
        profile = scan.get("profile", "standard")
        if profile not in PROFILES:
            raise PolicyError(f"{source}: scan.profile must be one of {', '.join(PROFILES)}")
        thresholds = _table(data, "thresholds", source)
        _known(thresholds, set(_THRESHOLDS), source, "thresholds.")
        values = {
            name: _dataclass(
                kind, _table(thresholds, name, source, "thresholds."), source, f"thresholds.{name}."
            )
            for name, kind in _THRESHOLDS.items()
        }
        allow = _table(data, "allow", source)
        _known(allow, {f.name for f in dataclasses.fields(Allowlist)}, source, "allow.")
        lists = {name: _strings(allow.get(name, []), source, f"allow.{name}") for name in allow}
        for pattern in lists.get("text", ()):
            try:
                re.compile(pattern)
            except re.error as exc:
                raise PolicyError(
                    f"{source}: allow.text: invalid pattern {pattern!r}: {exc}"
                ) from exc
        return cls(
            fail_on=None if fail_on == "never" else Tier(fail_on),
            profile=profile,
            allow=Allowlist(**lists),
            hidden_requests=hidden_requests,
            **values,
        )

    def settings(self) -> dict[str, Any]:
        """Per-detector thresholds, for `DetectionContext.settings`."""
        return {
            **{name: getattr(self, name) for name in _THRESHOLDS},
            SEMANTIC: SemanticSettings(self.hidden_requests),
        }

    def fails(self, tier: Tier) -> bool:
        """Whether `tier` reaches the `fail_on` threshold (exit code 1)."""
        return self.fail_on is not None and tier >= self.fail_on and tier is not Tier.QUARANTINE


def decide(
    findings: Sequence[Finding], gaps: Sequence[AnalysisGap], policy: Policy
) -> tuple[list[Finding], Verdict]:
    """Apply the policy to `findings` and decide the verdict (see the module docstring)."""
    decided = [_cap(_raise(finding), policy) for finding in findings]
    if any(f.severity is Severity.HIGH for f in decided):
        tier = Tier.FLAGGED
    elif any(f.severity is Severity.MEDIUM for f in decided):
        tier = Tier.REVIEW
    else:
        tier = Tier.CLEAN
    unread = [f for f in decided if is_unread(f)]
    verdict = Verdict(
        tier,
        incomplete=bool(unread or gaps),
        unread=len(unread),
        unread_pages=tuple(sorted({f.page for f in unread if f.page is not None})),
        gap_steps=tuple(dict.fromkeys(gap.step for gap in gaps)),
    )
    return decided, dataclasses.replace(verdict, reasons=reasons(decided, gaps, verdict))


def _raise(finding: Finding) -> Finding:
    kinds = finding.signal_kinds
    if SignalKind.SEMANTIC in kinds and len(kinds) > 1:
        finding = dataclasses.replace(finding, severity=finding.severity.raised())
    if finding.severity is Severity.HIGH and not (SignalKind.SEMANTIC in kinds and len(kinds) > 1):
        finding = dataclasses.replace(finding, severity=Severity.MEDIUM)
    return finding


def _cap(finding: Finding, policy: Policy) -> Finding:
    if finding.severity > Severity.INFO and policy.allow.allows(finding):
        return dataclasses.replace(finding, severity=Severity.INFO, explanation=ALLOWED)
    return finding


def reasons(
    findings: Sequence[Finding], gaps: Sequence[AnalysisGap], verdict: Verdict
) -> tuple[str, ...]:
    """Up to three short sentences explaining the tier, written by pdf-probe only."""
    tier = verdict.tier
    out: list[str] = []
    if tier is Tier.CLEAN:
        out.append("nothing hidden or instruction-like was found")
    else:
        level = Severity.HIGH if tier is Tier.FLAGGED else Severity.MEDIUM
        listed = [f for f in findings if f.severity is level][:2]
        out += [f"{level.value}: {describe(finding)}" for finding in listed]
        rest = sum(1 for f in findings if f.severity >= Severity.MEDIUM) - len(listed)
        if rest > 0:
            out.append(f"and {rest} more finding{'s' if rest != 1 else ''} needing review")
    if verdict.unread:
        out = out[:2] + [f"incomplete: {unread_summary(verdict)}"]
    if gaps:
        noun = "analysis gap" if len(gaps) == 1 else "analysis gaps"
        out = out[:2] + [f"{len(gaps)} {noun}: {gaps[0].reason}"]
    return tuple(out[:3])


def describe(finding: Finding) -> str:
    """`title` on page N (evidence kinds): one trusted line about a finding."""
    where = f" on page {finding.page}" if finding.page is not None else ""
    if finding.page is None and finding.location:
        where = " in a side channel"
    kinds = " + ".join(
        _KIND_NAMES[k] for k in sorted(finding.signal_kinds, key=list(SignalKind).index)
    )
    return f"{finding.title}{where} ({kinds})" if kinds else f"{finding.title}{where}"


# ---------------------------------------------------------------- loading


def _known(data: Mapping[str, Any], keys: Iterable[str], source: str, prefix: str) -> None:
    unknown = sorted(set(data) - set(keys))
    if unknown:
        raise PolicyError(f"{source}: unknown key(s): {', '.join(prefix + k for k in unknown)}")


def _table(data: Mapping[str, Any], key: str, source: str, prefix: str = "") -> dict[str, Any]:
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise PolicyError(f"{source}: {prefix}{key} must be a table")
    return value


def _dataclass(kind: type, values: Mapping[str, Any], source: str, prefix: str) -> Any:
    fields = {f.name: f for f in dataclasses.fields(kind)}
    _known(values, fields, source, prefix)
    default = kind()
    for name, value in values.items():
        expected = type(getattr(default, name))
        if isinstance(value, bool) or not isinstance(
            value, (int, float) if expected is float else expected
        ):
            noun = {"float": "a number", "int": "a whole number"}.get(
                expected.__name__, expected.__name__
            )
            raise PolicyError(f"{source}: {prefix}{name} must be {noun}")
    return kind(
        **{
            name: float(v) if isinstance(getattr(default, name), float) else v
            for name, v in values.items()
        }
    )


def _strings(value: Any, source: str, key: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise PolicyError(f"{source}: {key} must be a list of strings")
    return tuple(value)
