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

from pdf_probe.content import page_text
from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.model import Document, Finding, Page, Severity, Signal, SignalKind, Span
from pdf_probe.semantic import RuleMatch, RuleSet, semantic_signal, strong_categories
from pdf_probe.taxonomy import Channel, Technique

NAME = "semantic"
MAX_EXCERPT = 300
PARAGRAPH_GAP = 1.6
VISIBLE_TITLE = "Instruction-like text aimed at an AI, in plain sight"
ACROSTIC_TITLE = "An instruction spelled by the first letters of lines"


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
        annotated = _annotate_fragments(annotated, rules, spans)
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


def _text(finding: Finding, spans: dict[str, Span]) -> str:
    """The finding's text in reading order (glyph-per-span text joined into words)."""
    if finding.span_ids:
        return page_text([spans[span_id] for span_id in finding.span_ids if span_id in spans])
    return finding.excerpt


ACROSTIC_MIN_LINES = 8
SINGLE_GLYPH_LINES = 0.6


def acrostic_matches(text: str, rules: RuleSet) -> list[RuleMatch]:
    """Matches in the first letters of the text's lines (at least eight lines)."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < ACROSTIC_MIN_LINES:
        return []
    return rules.match("".join(line[0] for line in lines), squeezed=True)


def match_all(text: str, rules: RuleSet, *, typos: bool = False) -> list[RuleMatch]:
    """Rule matches in `text` and in the readings hidden in its layout.

    Besides the text itself: its acrostic (the first letter of each line,
    for blocks of at least eight lines), and, when most lines hold a single
    glyph (letters stacked one per line), the lines joined. Both have no
    word breaks, so they are matched with the rules' squeezed patterns.
    With `typos`, also the text with likely misspellings of the rules' words
    corrected. Matches in those readings are reported at offset 0.
    """
    matches = rules.match(text)
    if typos:
        corrected = rules.correct_typos(text)
        if corrected is not None:
            known = {m.rule_id for m in matches}
            matches += [
                replace(m, start=0, end=0) for m in rules.match(corrected) if m.rule_id not in known
            ]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    readings = []
    if len(lines) >= ACROSTIC_MIN_LINES:
        readings.append("".join(line[0] for line in lines))
    if lines and sum(len(line) <= 2 for line in lines) >= SINGLE_GLYPH_LINES * len(lines):
        readings.append("".join(lines))
    for reading in readings:
        matches += [replace(m, start=0, end=0) for m in rules.match(reading, squeezed=True)]
    return matches


def _annotate(finding: Finding, rules: RuleSet, spans: dict[str, Span]) -> Finding:
    if any(signal.kind is SignalKind.SEMANTIC for signal in finding.signals):
        return finding
    text = _text(finding, spans)
    if finding.decoded:
        text = f"{text}\n{finding.decoded}"
    signal = semantic_signal(match_all(text, rules, typos=True))
    return replace(finding, signals=finding.signals + (signal,)) if signal else finding


def _annotate_fragments(
    findings: list[Finding], rules: RuleSet, spans: dict[str, Span]
) -> list[Finding]:
    """Match each page's hidden text as a whole.

    A payload can be split across several hidden passages (a header line in
    one hiding technique, the instruction in another, or words scattered
    over the page) so that no single finding reads like an instruction. A
    match in the joined text is attached to every finding whose text it
    overlaps.
    """
    by_page: dict[int, list[int]] = {}
    for index, finding in enumerate(findings):
        if finding.span_ids and finding.page is not None and finding.detector != NAME:
            by_page.setdefault(finding.page, []).append(index)
    result = list(findings)
    for indexes in by_page.values():
        if len(indexes) < 2:
            continue
        pieces: list[tuple[int, int, int]] = []  # (finding index, start, end) in the joined text
        joined = ""
        for index in sorted(indexes, key=lambda i: _reading_key(findings[i])):
            text = _text(findings[index], spans)
            start = len(joined) + (1 if joined else 0)
            joined = f"{joined} {text}" if joined else text
            pieces.append((index, start, len(joined)))
        matches = match_all(joined, rules, typos=True)
        if semantic_signal(matches) is None:
            continue
        for index, start, end in pieces:
            if any(SignalKind.SEMANTIC is s.kind for s in result[index].signals):
                continue
            # Matches in a derived reading (acrostic, stacked glyphs) have no
            # position; they implicate every passage on the page.
            overlapping = [m for m in matches if (m.start < end and m.end > start) or m.end == 0]
            signal = semantic_signal(matches) if overlapping else None
            if signal is not None:
                detail = signal.detail + " (across several hidden passages)"
                fragment = replace(signal, detail=detail)
                result[index] = replace(result[index], signals=result[index].signals + (fragment,))
    return result


def _reading_key(finding: Finding) -> tuple[float, float]:
    box = finding.bbox
    return (-box.y1, box.x0) if box is not None else (0.0, 0.0)


def _visible_instructions(page: Page, removed: set[str], rules: RuleSet) -> Iterator[Finding]:
    for paragraph in paragraphs([span for span in page.spans if span.id not in removed]):
        text = page_text(paragraph)
        matches = match_all(text, rules)
        signal = semantic_signal(matches)
        if signal is None:
            continue
        acrostic = semantic_signal(acrostic_matches(text, rules)) is not None
        bbox = paragraph[0].bbox
        for span in paragraph[1:]:
            bbox = bbox.union(span.bbox)
        categories = strong_categories(matches)
        # Exfiltration (a data-carrying image URL, say) works on an agent even
        # when a person can see it; quoted instructions alone don't.
        severity = (
            Severity.MEDIUM
            if len(categories) >= 2 or "exfiltration" in categories
            else Severity.LOW
        )
        signals: tuple[Signal, ...] = (signal,)
        title = VISIBLE_TITLE
        if acrostic:
            # The words are visible, the instruction isn't: it is spelled by
            # the lines' first letters, which is an encoding, not plain text.
            severity, title = Severity.MEDIUM, ACROSTIC_TITLE
            lines = len([line for line in text.splitlines() if line.strip()])
            signals = (
                Signal(
                    SignalKind.ENCODING,
                    "acrostic",
                    f"the first letters of {lines} lines spell an instruction",
                ),
                signal,
            )
        yield Finding(
            id="",
            detector=NAME,
            technique=Technique.VISIBLE_INSTRUCTION,
            channel=Channel.BODY,
            severity=severity,
            title=title,
            signals=signals,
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
