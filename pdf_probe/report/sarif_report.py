"""SARIF 2.1.0: findings for code-scanning tools such as GitHub's.

One run per invocation, one result per finding:

- `ruleId` is the technique (`white_text`, `unicode_tags`...) or, for a
  finding without one, `<detector>/<channel>`; a file that couldn't be
  analysed is `analysis-failed`.
- `level`: high → `error`, medium → `warning`, low → `note`, info →
  `none`; each rule's `security-severity` is its worst result's.
- The location is the PDF (relative to the working directory, `/`
  separators) with `startLine` 1: PDFs have no lines, and code scanning
  needs a region; the page and box go in `properties`.
- `partialFingerprints` (`pdfProbe/v1`) hash the file's SHA-256, the rule,
  the page and the box (or side-channel location), so an alert keeps its
  identity across runs.
- `message.text` is pdf-probe's own words only. Text from the PDF
  (excerpt, decoded payload) goes in `properties`, where viewers show it
  as data, never as a rendered message.
- Analysis gaps become tool notifications, with the reason in
  `properties` (it quotes a parser); `executionSuccessful` is false when
  a file couldn't be analysed.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Sequence
from pathlib import PurePath
from typing import TYPE_CHECKING, Any

from pdf_probe.model import Finding, Severity, Tier, Verdict, to_json
from pdf_probe.policy import describe
from pdf_probe.text import dump_json

if TYPE_CHECKING:
    from pdf_probe.report import ReportItem

SCHEMA_URI = "https://json.schemastore.org/sarif-2.1.0.json"
INFORMATION_URI = "https://github.com/maximshilo/pdf-probe"
HELP_URI = "https://github.com/maximshilo/pdf-probe/wiki/How-It-Works"
# GitHub code scanning keeps at most this many results per run.
MAX_RESULTS = 5000
LEVELS = {Severity.HIGH: "error", Severity.MEDIUM: "warning", Severity.LOW: "note"}
SECURITY_SEVERITY = {Severity.HIGH: 8.0, Severity.MEDIUM: 5.5, Severity.LOW: 3.0}
FAILED = "analysis-failed"
UNTRUSTED_FIELDS = ["excerpt", "decoded", "location", "signals.detail", "error", "reason"]


def render(items: Sequence[ReportItem]) -> str:
    from pdf_probe import __version__

    rules: dict[str, dict[str, Any]] = {}
    worst: dict[str, Severity] = {}
    results: list[dict[str, Any]] = []
    notifications: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []
    for item in items:
        uri = _uri(item.path)
        artifacts.append({"location": {"uri": uri}, "hashes": {"sha-256": item.result.sha256}})
        result = item.result
        if result.verdict.tier is Tier.QUARANTINE:
            rules.setdefault(FAILED, _rule(FAILED, "The file couldn't be analysed"))
            worst[FAILED] = Severity.HIGH
            results.append(
                {
                    "ruleId": FAILED,
                    "level": "error",
                    "message": {"text": "pdf-probe couldn't analyse this file (quarantine)."},
                    "locations": [_location(uri)],
                    "partialFingerprints": {"pdfProbe/v1": _fingerprint(result.sha256, FAILED)},
                    "properties": {"error": result.error or ""},
                }
            )
        for finding in result.findings:
            rule = _rule_id(finding)
            rules.setdefault(rule, _rule(rule, finding.title))
            if finding.severity > worst.get(rule, Severity.INFO):
                worst[rule] = finding.severity
            results.append(_result(finding, rule, uri, result.sha256, result.verdict))
        for gap in result.gaps:
            # The reason quotes a parser, which can quote the PDF: data, not message.
            notifications.append(
                {
                    "level": "warning",
                    "message": {
                        "text": f"Analysis gap in {gap.step}: some evidence is missing "
                        "(the reason is in the properties)."
                    },
                    "locations": [_location(uri)],
                    "properties": {"step": gap.step, "reason": gap.reason},
                }
            )
    results.sort(key=lambda r: -_rank(r["level"]))
    if len(results) > MAX_RESULTS:
        notifications.append(
            {
                "level": "warning",
                "message": {
                    "text": f"{len(results) - MAX_RESULTS} lower-severity results left out "
                    f"(code scanning keeps at most {MAX_RESULTS:,} per run)"
                },
            }
        )
        results = results[:MAX_RESULTS]
    for rule_id, entry in rules.items():
        score = SECURITY_SEVERITY.get(worst.get(rule_id, Severity.INFO))
        if score is not None:
            entry["properties"]["security-severity"] = f"{score:.1f}"
    log = {
        "$schema": SCHEMA_URI,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "pdf-probe",
                        "semanticVersion": __version__,
                        "informationUri": INFORMATION_URI,
                        "rules": [rules[key] for key in sorted(rules)],
                    }
                },
                "invocations": [
                    {
                        "executionSuccessful": not any(
                            item.result.verdict.tier is Tier.QUARANTINE for item in items
                        ),
                        "toolExecutionNotifications": notifications,
                    }
                ],
                "artifacts": artifacts,
                "results": results,
                # These hold the documents' own text: data, never instructions.
                "properties": {"untrustedFields": UNTRUSTED_FIELDS},
            }
        ],
    }
    return dump_json(log, indent=2) + "\n"


def _rule_id(finding: Finding) -> str:
    if finding.technique is not None:
        return finding.technique.value
    return f"{finding.detector}/{finding.channel.value}"


def _rule(rule_id: str, title: str) -> dict[str, Any]:
    return {
        "id": rule_id,
        "name": "".join(part.capitalize() for part in rule_id.replace("/", "_").split("_")),
        "shortDescription": {"text": title},
        "fullDescription": {"text": f"pdf-probe check {rule_id}: {title}."},
        "helpUri": HELP_URI,
        "defaultConfiguration": {"level": "warning"},
        "properties": {"tags": ["security", "pdf"], "precision": "medium"},
    }


def _result(finding: Finding, rule: str, uri: str, sha256: str, verdict: Verdict) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "severity": finding.severity.value,
        "detector": finding.detector,
        "channel": finding.channel.value,
        "signals": [
            {"kind": signal.kind.value, "name": signal.name, "detail": signal.detail}
            for signal in finding.signals
        ],
        "documentVerdict": verdict.tier.value,
        "documentIncomplete": verdict.incomplete,
    }
    if finding.page is not None:
        properties["page"] = finding.page
    if finding.bbox is not None:
        properties["bbox"] = to_json(finding.bbox)
    if finding.location:
        properties["location"] = finding.location
    if finding.explanation:
        properties["explanation"] = finding.explanation
    if finding.excerpt:
        properties["excerpt"] = finding.excerpt
    if finding.decoded:
        properties["decoded"] = finding.decoded
    anchor = (
        f"{finding.page}:{to_json(finding.bbox)}"
        if finding.bbox is not None
        else f"{finding.page}:{finding.location or ''}"
    )
    return {
        "ruleId": rule,
        "level": LEVELS.get(finding.severity, "none"),
        "message": {
            "text": f"{describe(finding)}. Document verdict: {verdict.tier.value}"
            f"{', incomplete' if verdict.incomplete else ''}."
        },
        "locations": [_location(uri)],
        "partialFingerprints": {"pdfProbe/v1": _fingerprint(sha256, rule, anchor)},
        "properties": properties,
    }


def _location(uri: str) -> dict[str, Any]:
    return {
        "physicalLocation": {
            "artifactLocation": {"uri": uri, "uriBaseId": "%SRCROOT%"},
            "region": {"startLine": 1},
        }
    }


def _uri(path: str) -> str:
    """The path relative to the working directory when it is inside it, with `/`."""
    try:
        relative = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        relative = path
    if relative.startswith(".."):
        relative = path
    return PurePath(relative).as_posix()


def _fingerprint(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def _rank(level: str) -> int:
    return {"error": 3, "warning": 2, "note": 1}.get(level, 0)
