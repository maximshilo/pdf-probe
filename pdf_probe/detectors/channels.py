"""Side channels and active content: what reaches a machine but not a reader.

Ordinary documents carry titles, keywords, bookmarks, form values and links,
so their mere presence is never a finding. What is reported:

- **side-channel text that reads like an injection** (a semantic match):
  in places a person never sees (metadata, XMP, attachments, alternate
  descriptions, scripts) the location itself is a second kind of
  evidence (`structure`), so with the wording the finding ends up `high`;
  where a person can look (bookmarks, visible comments and form values)
  it ends up `medium`;
- **explicitly hidden annotations and form widgets** with text: `medium`
  whatever they say, like hidden page text;
- **active content**: JavaScript, launch and import actions, remote or
  embedded go-to actions and rich media are `medium`; form submission, XFA
  and embedded files `low`; links are listed as `info`. Adobe's standard
  XFA version-check scripts and form-calculation helpers are explained and
  lowered to `low`.

Severities here are set without the wording; this detector attaches the
`semantic` signal, and the policy applies the one-level raise for it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.model import (
    ActiveItem,
    ChannelText,
    Document,
    Finding,
    Severity,
    Signal,
    SignalKind,
)
from pdf_probe.semantic import RuleSet, semantic_signal
from pdf_probe.taxonomy import Channel

NAME = "channels"
MAX_EXCERPT = 300
MAX_LINKS = 20
LONG_VALUE = 300

# Never shown to a person reading the document.
_UNSEEN = {Channel.METADATA, Channel.XMP, Channel.ATTACHMENT, Channel.ALT_TEXT}
_CHANNEL_NAMES = {
    Channel.METADATA: "the document metadata",
    Channel.XMP: "the XMP metadata",
    Channel.ANNOTATION: "an annotation",
    Channel.FORM_FIELD: "a form field",
    Channel.OUTLINE: "a bookmark",
    Channel.ATTACHMENT: "an attachment",
    Channel.ALT_TEXT: "an alternate description",
}
_ACTIVE = {
    "javascript": (Severity.MEDIUM, Channel.JAVASCRIPT, "JavaScript that runs in the viewer"),
    "launch": (Severity.MEDIUM, Channel.ACTION, "An action that launches a program or file"),
    "import_data": (Severity.MEDIUM, Channel.ACTION, "An action that imports external data"),
    "goto_remote": (Severity.MEDIUM, Channel.ACTION, "An action that opens another document"),
    "goto_embedded": (Severity.MEDIUM, Channel.ACTION, "An action that opens an embedded document"),
    "rich_media": (Severity.MEDIUM, Channel.ACTION, "Rich media that can run code"),
    "submit_form": (Severity.LOW, Channel.ACTION, "A form that submits data to a server"),
    "xfa": (Severity.LOW, Channel.ACTION, "An XFA form, which some viewers run as code"),
    "embedded_file": (Severity.LOW, Channel.ATTACHMENT, "An embedded file"),
}
_ADOBE_BOILERPLATE = re.compile(r"^named script !ADBE::\d{4}_")
_FORM_HELPERS = re.compile(r"^\s*(AF[A-Z][A-Za-z]*_[A-Za-z]+\s*\([^;]*\)\s*;?\s*)+$")
FORM_SCRIPT_EXPLANATION = "the standard script Acrobat adds to forms (version check or formatting)"


@register
class ChannelDetector:
    name = NAME
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        rules = context.ruleset()
        findings = [f for item in document.channels for f in _channel_findings(item, rules)]
        findings += _active_findings(document.active, rules)
        return findings


def _channel_findings(item: ChannelText, rules: RuleSet) -> Iterator[Finding]:
    where = _CHANNEL_NAMES.get(item.channel, "a side channel")
    # Text a viewer shows on request (a comment, a bookmark) is in plain sight
    # for hidden-only rules (D-043); hidden or never-shown text is not.
    shown = not item.hidden and item.channel not in _UNSEEN
    semantic = semantic_signal(rules.match(item.text, visible=shown))
    signals: list[Signal] = []
    if item.hidden:
        signals.append(
            Signal(
                SignalKind.ATTRIBUTE, "hidden_flag", "the annotation's Hidden or NoView flag is set"
            )
        )
        title = f"Text hidden in {where}"
        severity = Severity.MEDIUM
    elif semantic is not None:
        if item.channel in _UNSEEN:
            signals.append(
                Signal(SignalKind.STRUCTURE, "outside_page_content", "stored outside every page")
            )
            severity = Severity.MEDIUM
        else:
            signals.append(
                Signal(SignalKind.STRUCTURE, "outside_page_content", "shown only on request")
            )
            severity = Severity.LOW
        title = f"Instruction-like text in {where}"
    elif item.channel in (Channel.METADATA, Channel.OUTLINE) and len(item.text) > LONG_VALUE:
        signals.append(Signal(SignalKind.STRUCTURE, "long_value", f"{len(item.text):,} characters"))
        title = f"An unusually long value in {where}"
        severity = Severity.INFO
    else:
        return
    if semantic is not None:
        signals.append(semantic)
    yield Finding(
        id="",
        detector=NAME,
        technique=None,
        channel=item.channel,
        severity=severity,
        title=title,
        signals=tuple(signals),
        page=item.page,
        location=item.location,
        bbox=item.bbox,
        excerpt=item.text[:MAX_EXCERPT],
    )


def _active_findings(items: Sequence[ActiveItem], rules: RuleSet) -> list[Finding]:
    findings: list[Finding] = []
    links = [item for item in items if item.kind == "uri"]
    for item in items:
        if item.kind not in _ACTIVE:
            continue
        severity, channel, title = _ACTIVE[item.kind]
        signals: list[Signal] = [
            Signal(SignalKind.ACTIVE, item.kind, f"a {item.kind.replace('_', ' ')} action")
        ]
        explanation = None
        if item.kind == "javascript":
            if _ADOBE_BOILERPLATE.match(item.location) or _FORM_HELPERS.match(item.detail):
                severity, explanation = Severity.LOW, FORM_SCRIPT_EXPLANATION
            semantic = semantic_signal(rules.match(item.detail))
            if semantic is not None:
                signals.append(semantic)
        findings.append(
            Finding(
                id="",
                detector=NAME,
                technique=None,
                channel=channel,
                severity=severity,
                title=title,
                signals=tuple(signals),
                explanation=explanation,
                page=item.page,
                location=item.location,
                excerpt=item.detail[:MAX_EXCERPT],
            )
        )
    if links:
        shown = list(dict.fromkeys(item.detail for item in links if item.detail))[:MAX_LINKS]
        findings.append(
            Finding(
                id="",
                detector=NAME,
                technique=None,
                channel=Channel.ACTION,
                severity=Severity.INFO,
                title="Links to web addresses",
                signals=(Signal(SignalKind.ACTIVE, "uri", f"{len(links):,} links"),),
                excerpt=" ".join(shown)[:MAX_EXCERPT],
            )
        )
    return findings
