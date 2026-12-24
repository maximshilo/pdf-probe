"""The policy file and the verdict (severity raise, two-kind rule, allowlists, tiers)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pdf_probe.model import AnalysisGap, Finding, Severity, Signal, SignalKind, Tier
from pdf_probe.policy import ALLOWED, Allowlist, Policy, PolicyError, decide
from pdf_probe.taxonomy import Channel, Technique

pytestmark = pytest.mark.unit

RENDER = Signal(SignalKind.RENDER, "no_ink")
ATTRIBUTE = Signal(SignalKind.ATTRIBUTE, "fill_matches_background")
SEMANTIC = Signal(SignalKind.SEMANTIC, "instruction_like")


def _finding(severity: Severity, *signals: Signal, **extra: object) -> Finding:
    values: dict[str, object] = {
        "id": "F001",
        "detector": "visibility",
        "technique": Technique.WHITE_TEXT,
        "channel": Channel.BODY,
        "severity": severity,
        "title": "Text in the same colour as its background",
        "signals": signals,
        "page": 1,
        "excerpt": "payload",
    }
    values.update(extra)
    return Finding(**values)  # type: ignore[arg-type]


def _one(finding: Finding, policy: Policy | None = None) -> tuple[Finding, Tier]:
    (decided,), verdict = decide([finding], [], policy or Policy())
    return decided, verdict.tier


def test_wording_raises_a_finding_with_other_evidence_by_one_level() -> None:
    finding, tier = _one(_finding(Severity.MEDIUM, ATTRIBUTE, SEMANTIC))
    assert (finding.severity, tier) == (Severity.HIGH, Tier.FLAGGED)


def test_wording_alone_is_not_raised_and_is_at_most_medium() -> None:
    finding, tier = _one(_finding(Severity.MEDIUM, SEMANTIC))
    assert (finding.severity, tier) == (Severity.MEDIUM, Tier.REVIEW)
    finding, _ = _one(_finding(Severity.HIGH, SEMANTIC))
    assert finding.severity is Severity.MEDIUM


def test_the_raise_comes_after_benign_explanations() -> None:
    ocr = _finding(Severity.INFO, ATTRIBUTE, RENDER, SEMANTIC, explanation="an OCR layer")
    finding, tier = _one(ocr)
    assert (finding.severity, tier) == (Severity.LOW, Tier.CLEAN)
    assert finding.explanation == "an OCR layer"


def test_hidden_text_without_instruction_like_wording_is_review() -> None:
    # D-022: render + attribute prove the text is hidden, not that it is an attack.
    finding, tier = _one(_finding(Severity.HIGH, ATTRIBUTE, RENDER))
    assert (finding.severity, tier) == (Severity.MEDIUM, Tier.REVIEW)
    finding, tier = _one(_finding(Severity.HIGH, ATTRIBUTE))
    assert (finding.severity, tier) == (Severity.MEDIUM, Tier.REVIEW)


def test_hidden_and_instruction_like_is_flagged() -> None:
    finding, tier = _one(_finding(Severity.HIGH, ATTRIBUTE, RENDER, SEMANTIC))
    assert (finding.severity, tier) == (Severity.HIGH, Tier.FLAGGED)
    # The fast profile: an attribute alone (medium), raised by the wording.
    finding, tier = _one(_finding(Severity.MEDIUM, ATTRIBUTE, SEMANTIC))
    assert (finding.severity, tier) == (Severity.HIGH, Tier.FLAGGED)


@pytest.mark.parametrize(
    "allow",
    [
        Allowlist(techniques=("white_text",)),
        Allowlist(detectors=("visibility",)),
        Allowlist(titles=("Text in the same colour as its background",)),
        Allowlist(text=(r"^pay",)),
    ],
)
def test_allowlists_cap_at_info_without_removing(allow: Allowlist) -> None:
    finding, tier = _one(_finding(Severity.HIGH, ATTRIBUTE, RENDER, SEMANTIC), Policy(allow=allow))
    assert (finding.severity, finding.explanation, tier) == (Severity.INFO, ALLOWED, Tier.CLEAN)


def test_tiers_and_reasons() -> None:
    findings = [
        _finding(Severity.HIGH, ATTRIBUTE, RENDER, SEMANTIC),
        _finding(Severity.MEDIUM, ATTRIBUTE, page=2, title="Text too small to read"),
        _finding(Severity.LOW, ATTRIBUTE),
    ]
    gaps = [AnalysisGap("render", "render budget of 20 s used up after page 40 of 90")]
    decided, verdict = decide(findings, gaps, Policy())
    assert verdict.tier is Tier.FLAGGED
    assert verdict.reasons == (
        "high: Text in the same colour as its background on page 1 (render + attribute + wording)",
        "and 1 more finding needing review",
        "1 analysis gap: render budget of 20 s used up after page 40 of 90",
    )
    _, clean = decide([_finding(Severity.LOW, ATTRIBUTE)], [], Policy())
    assert clean.tier is Tier.CLEAN and clean.reasons == (
        "nothing hidden or instruction-like was found",
    )


def test_side_channel_findings_say_so() -> None:
    finding = _finding(Severity.MEDIUM, ATTRIBUTE, page=None, location="metadata /Subject")
    _, verdict = decide([finding], [], Policy())
    assert verdict.reasons[0].endswith("in a side channel (attribute)")


def test_fail_on() -> None:
    assert Policy().fails(Tier.FLAGGED) and not Policy().fails(Tier.REVIEW)
    assert Policy(fail_on=Tier.REVIEW).fails(Tier.REVIEW)
    assert not Policy(fail_on=None).fails(Tier.FLAGGED)
    assert not Policy().fails(Tier.QUARANTINE)  # exit code 3, not 1


def test_the_example_policy_file_is_the_default() -> None:
    example = Path(__file__).resolve().parent.parent / "docs" / "policy.example.toml"
    assert Policy.load(example) == Policy.default()


def test_a_policy_file_overrides_what_it_names() -> None:
    policy = Policy.loads("""
[verdict]
fail_on = "never"
[scan]
profile = "fast"
[thresholds.visibility]
tiny_size = 3
[allow]
techniques = ["tiny_font"]
""")
    assert policy.fail_on is None and policy.profile == "fast"
    assert policy.visibility.tiny_size == 3.0 and isinstance(policy.visibility.tiny_size, float)
    assert policy.allow.techniques == ("tiny_font",)
    assert policy.settings()["visibility"] is policy.visibility


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[verdict]\nfail_on = 'sometimes'", "verdict.fail_on must be one of"),
        ("[verdict]\nfailon = 'never'", "unknown key(s): verdict.failon"),
        ("[thresholds.visibility]\ntiny = 1", "unknown key(s): thresholds.visibility.tiny"),
        ("[thresholds.visibility]\ntiny_size = 'big'", "tiny_size must be a number"),
        (
            "[thresholds.unicode]\nmin_zero_width_run = 2.5",
            "min_zero_width_run must be a whole number",
        ),
        ("[allow]\ntext = ['(']", "invalid pattern"),
        ("[allow]\ntechniques = 'tiny_font'", "allow.techniques must be a list of strings"),
        ("[scan]\nprofile = 'quick'", "scan.profile must be one of"),
        ("verdict = 1", "verdict must be a table"),
        ("not = = toml", "invalid TOML"),
    ],
)
def test_invalid_policies_name_the_problem(text: str, message: str) -> None:
    with pytest.raises(PolicyError, match="policy.toml") as info:
        Policy.loads(text, "policy.toml")
    assert message in str(info.value)


def test_a_missing_policy_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(PolicyError, match="can't read"):
        Policy.load(tmp_path / "missing.toml")
