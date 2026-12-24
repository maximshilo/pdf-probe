"""Wording as evidence: instruction-like text aimed at an AI.

This detector works in the `refine` phase, after the others:

- every finding whose text matches the rules gains a `semantic` signal.
  The policy raises such findings one level (hidden text that also reads
  like an injection is `high` even when only one other kind of evidence
  found it);
- visible page text that matches becomes a `visible_instruction` finding:
  `low` for one strong match, `medium` when a paragraph combines strong
  matches from two categories. A person can read this text, so it is
  reported for review but never removed from the content, and wording
  alone is never `high`. Papers that quote attacks stay out of `flagged`.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import replace

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.model import Document, Finding, Page, Severity, Signal, SignalKind, Span
from pdf_probe.semantic import RuleMatch, RuleSet, strong_categories
from pdf_probe.taxonomy import Channel, Technique

NAME = "semantic"
MAX_EXCERPT = 300
MAX_RULES_SHOWN = 3
PARAGRAPH_GAP = 1.6
VISIBLE_TITLE = "Instruction-like text aimed at an AI, in plain sight"


@register
class SemanticDetector:
    name = NAME
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        return []

    def refine(
        self, findings: Sequence[Finding], document: Document, context: DetectionContext
    ) -> list[Finding]:
        rules = context.ruleset()
        spans = {span.id: span for span in document.spans()}
        annotated = [_annotate(finding, rules, spans) for finding in findings]
        removed = {
            span_id
            for finding in findings
            if finding.severity >= Severity.LOW
            for span_id in finding.span_ids
        }
        visible = [
            finding
            for page in document.pages
            for finding in _visible_instructions(page, removed, rules)
        ]
        return annotated + visible


def semantic_signal(matches: Sequence[RuleMatch]) -> Signal | None:
    """The `semantic` signal for `matches`, or None if they are too weak."""
    categories = strong_categories(matches)
    if not categories:
        return None
    ids = sorted({m.rule_id for m in matches if m.category in categories})
    shown = ", ".join(ids[:MAX_RULES_SHOWN]) + (
        f" and {len(ids) - MAX_RULES_SHOWN} more" if len(ids) > MAX_RULES_SHOWN else ""
    )
    encoded = (
        " (inside base64)" if all(m.encoded for m in matches if m.category in categories) else ""
    )
    return Signal(SignalKind.SEMANTIC, "instruction_like", f"matches {shown}{encoded}")


def _annotate(finding: Finding, rules: RuleSet, spans: dict[str, Span]) -> Finding:
    if any(signal.kind is SignalKind.SEMANTIC for signal in finding.signals):
        return finding
    if finding.span_ids:
        text = " ".join(spans[span_id].text for span_id in finding.span_ids if span_id in spans)
    else:
        text = finding.excerpt
    if finding.decoded:
        text = f"{text}\n{finding.decoded}"
    signal = semantic_signal(rules.match(text))
    return replace(finding, signals=finding.signals + (signal,)) if signal else finding


def _visible_instructions(page: Page, removed: set[str], rules: RuleSet) -> Iterator[Finding]:
    for paragraph in paragraphs([span for span in page.spans if span.id not in removed]):
        text = " ".join(" ".join(span.text.split()) for span in paragraph)
        matches = rules.match(text)
        signal = semantic_signal(matches)
        if signal is None:
            continue
        bbox = paragraph[0].bbox
        for span in paragraph[1:]:
            bbox = bbox.union(span.bbox)
        severity = Severity.MEDIUM if len(strong_categories(matches)) >= 2 else Severity.LOW
        yield Finding(
            id="",
            detector=NAME,
            technique=Technique.VISIBLE_INSTRUCTION,
            channel=Channel.BODY,
            severity=severity,
            title=VISIBLE_TITLE,
            signals=(signal,),
            page=page.number,
            bbox=bbox,
            excerpt=_excerpt(text, matches),
        )


def paragraphs(spans: Sequence[Span]) -> list[list[Span]]:
    """Spans grouped into paragraphs in reading order (top to bottom, left to right)."""
    ordered = sorted(spans, key=lambda s: (-round(s.bbox.y1), s.bbox.x0))
    groups: list[list[Span]] = []
    bottom = 0.0
    for span in ordered:
        height = max(span.effective_size, 1.0)
        if groups and bottom - span.bbox.y1 <= PARAGRAPH_GAP * height:
            groups[-1].append(span)
            bottom = min(bottom, span.bbox.y0)
        else:
            groups.append([span])
            bottom = span.bbox.y0
    return groups


def _excerpt(text: str, matches: Sequence[RuleMatch]) -> str:
    """The text around the first match, at most `MAX_EXCERPT` characters."""
    start = min((m.start for m in matches if not m.encoded), default=0)
    begin = max(0, start - 60)
    return ("…" if begin else "") + text[begin : begin + MAX_EXCERPT]
