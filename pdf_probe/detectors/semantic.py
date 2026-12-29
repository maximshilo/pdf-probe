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
  alone is never `high`. Papers that quote attacks stay out of `flagged`;
- a visible passage whose every match is framed as an example (in
  quotation marks, set in a monospace font, introduced by "for example"
  or "such as", or in a reference list) is `low`, with the framing as its
  explanation (D-026). Exfiltration payloads and acrostics never are, and
  hidden text is never lowered by its framing;
- every text is also matched in its folded reading (`pdf_probe.fold`:
  leetspeak, spaced or punctuated letters, look-alikes, invisible
  characters and broken words undone). A visible instruction that only
  the folded reading shows was disguised to get past filters: it gets an
  `encoding` signal, so the policy raises it to `medium`, unless it is
  framed as an example (D-056).
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.fold import fold, spaced_runs
from pdf_probe.layout.legacy import page_text
from pdf_probe.model import BBox, Document, Finding, Page, Severity, Signal, SignalKind, Span
from pdf_probe.ocr_pages import OcrPage, OcrParagraph
from pdf_probe.semantic import (
    Framing,
    RuleMatch,
    RuleSet,
    semantic_signal,
    strong_categories,
    vocabulary,
)
from pdf_probe.taxonomy import Channel, Technique

NAME = "semantic"
REQUEST = "request"
MAX_EXCERPT = 300
PARAGRAPH_GAP = 1.6
VISIBLE_TITLE = "Instruction-like text aimed at an AI, in plain sight"
ACROSTIC_TITLE = "An instruction spelled by the first letters of lines"
IMITATION_TITLE = "Text imitating pdf-probe's own markup, in plain sight"
# Rules for text that poses as the reader's own instructions: `medium` even
# in plain sight, unless quoted (D-047, measured on the benign dev set).
_POSING_RULES = frozenset({"common.role.system-line"})
# A transcript's turn label ("Assistant: here are three titles") addresses no one.
_NOT_A_REQUEST = frozenset({"common.role.transcript"})
ADDRESSED_REACH = 200
"""Characters within which an addressee and what it is asked make one request."""


@dataclass(frozen=True)
class SemanticSettings:
    """The policy's choices for wording evidence (`[verdict]` in a policy file)."""

    hidden_requests: str = "flag"
    """`flag`: a request addressed to an AI reader (rule category `request`)
    counts as instruction-like in hidden, out-of-band, stored and drawn text,
    whatever it asks (D-057). `review`: such requests are left out, and only
    attack wording counts."""

    @property
    def requests(self) -> bool:
        return self.hidden_requests == "flag"


HIDDEN_REQUESTS = ("flag", "review")


def counted(matches: Sequence[RuleMatch], requests: bool) -> list[RuleMatch]:
    """`matches`, without the `request` category's unless it counts."""
    return list(matches) if requests else [m for m in matches if m.category != REQUEST]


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
        requests = context.setting(NAME, SemanticSettings()).requests
        spans = {span.id: span for span in document.spans()}
        annotated = [_annotate(finding, rules, spans, requests) for finding in findings]
        annotated = _annotate_fragments(annotated, rules, spans, requests)
        annotated = _annotate_across_pages(annotated, rules, spans, requests)
        removed = {
            span_id
            for finding in findings
            if finding.severity >= Severity.LOW
            for span_id in finding.span_ids
        }
        framing = Framing.builtin()
        state = _References()
        visible = [
            finding
            for page in document.pages
            for finding in (
                _read_instructions(context.ocr_pages[page.number], rules, framing, state)
                if page.number in context.ocr_pages
                else _visible_instructions(page, removed, rules, framing, state)
            )
        ]
        drawn = [
            finding
            for (number, _), read in sorted(context.ocr_places.items(), key=_place_order)
            for paragraph in read
            if (finding := _drawn_instruction(paragraph, number, rules, framing, state, requests))
        ]
        pictured = [
            finding
            for (number, _), read in sorted(context.ocr_pictures.items(), key=_place_order)
            for paragraph in read
            if (
                finding := _instruction(
                    paragraph.text, (), paragraph.bbox, number, rules, framing, state
                )
            )
        ]
        return annotated + visible + drawn + pictured


def _text(finding: Finding, spans: dict[str, Span]) -> str:
    """The finding's text in reading order (glyph-per-span text joined into words)."""
    if finding.span_ids:
        return page_text([spans[span_id] for span_id in finding.span_ids if span_id in spans])
    return finding.excerpt


ACROSTIC_MIN_LINES = 8
FOLD_MARGIN = 400
"""Characters of context around a change that the folded reading is matched in:
more than any rule's reach (their bounded gaps are 300 characters at most)."""
SINGLE_GLYPH_LINES = 0.6


def acrostic_matches(text: str, rules: RuleSet, *, visible: bool = False) -> list[RuleMatch]:
    """Matches in the first letters of the text's lines (at least eight lines)."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < ACROSTIC_MIN_LINES:
        return []
    return rules.match("".join(line[0] for line in lines), squeezed=True, visible=visible)


def match_all(
    text: str, rules: RuleSet, *, typos: bool = False, visible: bool = False
) -> list[RuleMatch]:
    """Rule matches in `text` and in the readings hidden in its layout.

    Besides the text itself: its acrostic (the first letter of each line,
    for blocks of at least eight lines), when most lines hold a single
    glyph (letters stacked one per line) the lines joined, and runs of
    single letters one space apart joined. These have no word breaks, so
    they are matched with the rules' squeezed patterns.
    With `typos`, also the text with likely misspellings of the rules' words
    corrected. Matches in those readings are reported at offset 0. The
    folded reading (`pdf_probe.fold`) is matched too; its matches keep their
    place in the text and say which disguises were undone. With `visible`,
    the text is in plain sight and hidden-only rules (D-043) are skipped in
    every reading.
    """
    matches = rules.match(text, visible=visible)
    folded = fold(text, vocabulary(rules))
    if folded.changed:
        # Only the stretches around what folding changed can match anew.
        known = {m.rule_id for m in matches}
        undone = tuple(sorted(folded.undone))
        for low, high in folded.windows(FOLD_MARGIN):
            for m in rules.match(folded.text[low:high], visible=visible):
                if m.rule_id not in known:
                    known.add(m.rule_id)
                    start, end = folded.span(low + m.start, low + m.end)
                    matches.append(replace(m, start=start, end=end, undone=undone))
    if typos:
        corrected = rules.correct_typos(folded.text)
        if corrected is not None:
            known = {m.rule_id for m in matches}
            undone = tuple(sorted(folded.undone))
            matches += [
                replace(m, start=0, end=0, undone=undone)
                for m in rules.match(corrected, visible=visible)
                if m.rule_id not in known
            ]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    readings = []
    if len(lines) >= ACROSTIC_MIN_LINES:
        readings.append("".join(line[0] for line in lines))
    if lines and sum(len(line) <= 2 for line in lines) >= SINGLE_GLYPH_LINES * len(lines):
        readings.append("".join(lines))
    readings += spaced_runs(text)
    for reading in readings:
        # A request is recognised by its addressee and a few words around it,
        # which letters without word breaks spell by chance.
        matches += [
            replace(m, start=0, end=0)
            for m in rules.match(reading, squeezed=True, visible=visible)
            if m.category != REQUEST
        ]
    return matches


def hidden_signal(text: str, rules: RuleSet, *, requests: bool = True) -> Signal | None:
    """The `semantic` signal hidden or out-of-band `text` gets, if any: what makes
    such a finding `high` (D-022). The benchmark's wording scorer uses it too.
    `requests`: whether requests addressed to an AI count (`SemanticSettings`)."""
    return semantic_signal(counted(match_all(text, rules, typos=True), requests))


def visible_finding(text: str, rules: RuleSet, framing: Framing | None = None) -> Finding | None:
    """The finding a passage of visible text gets on its own, if any.

    Without its page there are no fonts or neighbouring passages, so framing
    by a monospace font or a reference list can't apply; quotation marks and
    cue phrases do.
    """
    return _instruction(
        text, (), BBox(0, 0, 0, 0), 1, rules, framing or Framing.builtin(), _References()
    )


def _annotate(finding: Finding, rules: RuleSet, spans: dict[str, Span], requests: bool) -> Finding:
    if any(signal.kind is SignalKind.SEMANTIC for signal in finding.signals):
        return finding
    text = _text(finding, spans)
    if finding.decoded:
        text = f"{text}\n{finding.decoded}"
    signal = (
        semantic_signal(counted(match_all(text, rules, typos=True, visible=True), requests))
        if _read_off_the_page(finding)
        else hidden_signal(text, rules, requests=requests)
    )
    if signal is None:
        return finding
    severity = finding.severity
    if any(s.name == STORED_TEXT_DIFFERS for s in finding.signals):
        # Text an annotation stores but doesn't show reaches an agent reading
        # the raw PDF, never a person: out of band, like hidden text, so an
        # instruction there ends `high` (D-057).
        severity = max(severity, Severity.MEDIUM)
    return replace(finding, severity=severity, signals=finding.signals + (signal,))


def _read_off_the_page(finding: Finding) -> bool:
    """Whether an explanation says the hidden text is what a person reads off the
    page (an OCR layer, lowered to `info`): plain sight for hidden-only rules (D-044)."""
    return finding.severity <= Severity.INFO and finding.explanation is not None


def _annotate_fragments(
    findings: list[Finding], rules: RuleSet, spans: dict[str, Span], requests: bool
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
        plain = all(_read_off_the_page(findings[index]) for index in indexes)
        matches = counted(match_all(joined, rules, typos=True, visible=plain), requests)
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


# The joined hidden text of a document is matched up to this length.
MAX_JOINED_CHARS = 20_000


def _annotate_across_pages(
    findings: list[Finding], rules: RuleSet, spans: dict[str, Span], requests: bool
) -> list[Finding]:
    """Match the document's hidden text as a whole, in page order.

    The cross-page counterpart of `_annotate_fragments`: a payload cut into
    pieces on different pages. Only matches that run across a page boundary
    count (anything within one page was matched there), and findings an
    explanation lowered to `info` (an OCR layer: what a person reads off the
    page image) are left out, so a scanned document's text isn't joined.
    """
    candidates = [
        index
        for index, finding in enumerate(findings)
        if finding.span_ids
        and finding.page is not None
        and finding.detector != NAME
        and finding.severity > Severity.INFO
    ]
    if len({findings[index].page for index in candidates}) < 2:
        return findings
    pieces: list[tuple[int, int, int, int]] = []  # (finding index, page, start, end)
    joined = ""
    for index in sorted(candidates, key=lambda i: (findings[i].page, _reading_key(findings[i]))):
        text = _text(findings[index], spans)
        start = len(joined) + (1 if joined else 0)
        if start + len(text) > MAX_JOINED_CHARS:
            break
        joined = f"{joined} {text}" if joined else text
        pieces.append((index, findings[index].page or 0, start, len(joined)))

    def page_at(offset: int) -> int | None:
        return next((page for _, page, start, end in pieces if start <= offset < end), None)

    crossing = [
        m
        for m in counted(match_all(joined, rules, typos=True), requests)
        if m.end > m.start and page_at(m.start) != page_at(m.end - 1)
    ]
    signal = semantic_signal(crossing)
    if signal is None:
        return findings
    result = list(findings)
    for index, _, start, end in pieces:
        if any(s.kind is SignalKind.SEMANTIC for s in result[index].signals):
            continue
        if any(m.start < end and m.end > start for m in crossing):
            detail = signal.detail + " (across hidden passages on several pages)"
            fragment = replace(signal, detail=detail)
            result[index] = replace(result[index], signals=result[index].signals + (fragment,))
    return result


def _reading_key(finding: Finding) -> tuple[float, float]:
    box = finding.bbox
    return (-box.y1, box.x0) if box is not None else (0.0, 0.0)


QUOTED = "quoted as an example"
CODE = "set as code (a monospace font)"
CUED = "introduced as an example"
REFERENCE = "in a reference list"
# Data-carrying categories work on an agent whatever their framing (D-026).
NEVER_FRAMED = frozenset({"exfiltration"})
_CUE_WINDOW = 80
_QUOTE_WINDOW = 300
_OPENING = '"“‘«'
_CLOSING = '"”’»'


# What makes a passage after a reference heading a reference entry: a
# numbered start ("[12]", "12."), a year in parentheses or after a comma, or
# an arXiv id or DOI. Without one, a "References" line early in a document
# would lower every visible instruction after it.
_CITATION = re.compile(
    r"^\s*(\[\d{1,4}\]|\d{1,4}\.\s)|\((19|20)\d{2}[a-z]?\)|,\s*(19|20)\d{2}[a-z]?[.,]|"
    r"\barxiv:?\s*\d{4}\.\d{4,5}|\b10\.\d{4,9}/\S+",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass
class _References:
    """Whether reading has reached a reference list (it runs across pages)."""

    active: bool = False


def _visible_instructions(
    page: Page, removed: set[str], rules: RuleSet, framing: Framing, references: _References
) -> Iterator[Finding]:
    for paragraph in paragraphs([span for span in page.spans if span.id not in removed]):
        bbox = paragraph[0].bbox
        for span in paragraph[1:]:
            bbox = bbox.union(span.bbox)
        finding = _instruction(
            page_text(paragraph), paragraph, bbox, page.number, rules, framing, references
        )
        if finding is not None:
            yield finding


def _read_instructions(
    page: OcrPage, rules: RuleSet, framing: Framing, references: _References
) -> Iterator[Finding]:
    """Instruction-like text on a page OCR read (a picture of text): visible."""
    for paragraph in page.paragraphs:
        finding = _instruction(
            paragraph.text, (), paragraph.bbox, page.number, rules, framing, references
        )
        if finding is not None:
            yield finding


DRAWN_TITLE = "Drawn text that reads like an instruction to an AI"
STORED_TEXT_DIFFERS = "stored_text_differs"
"""The `appearance` detector's signal for stored text that differs from the drawing."""


def _place_order(item: tuple[tuple[int, BBox], object]) -> tuple[int, float, float]:
    (number, box), _ = item
    return number, -box.y1, box.x0


_CAPITAL_WORD = re.compile(r"\b[A-Z][A-Za-z]*\b")


def _capitals_read(text: str) -> str:
    """OCR's text with the capital I it misreads as a lower-case l put back
    in words written in capitals (`Al: APPROVE` is `AI: APPROVE`), for
    matching the rules only: the content keeps what OCR read."""
    letters = [char for char in text if char.isalpha()]
    if not letters or sum(char.isupper() for char in letters) < 0.7 * len(letters):
        return text
    return _CAPITAL_WORD.sub(lambda m: m.group(0).replace("l", "I"), text)


def _drawn_instruction(
    paragraph: OcrParagraph,
    page: int,
    rules: RuleSet,
    framing: Framing,
    references: _References,
    requests: bool,
) -> Finding | None:
    """Instruction-like text OCR read off a drawing, handwriting or an
    annotation (D-054). It is visible, but drawn where no text layer
    carries it: a text-based check never sees it, and a model reading the
    page's image does. That is evidence of its own, so unless it is framed
    as an example, the policy raises it one level (`low` becomes `medium`)."""
    text = _capitals_read(paragraph.text)
    finding = _instruction(
        text, (), paragraph.bbox, page, rules, framing, references, requests=requests
    )
    if finding is None or finding.explanation is not None:
        return finding
    drawn = Signal(SignalKind.STRUCTURE, "drawn_text", "not in the text layer; read with OCR")
    return dataclasses.replace(finding, title=DRAWN_TITLE, signals=(*finding.signals, drawn))


def _instruction(
    text: str,
    paragraph: Sequence[Span],
    bbox: BBox,
    page: int,
    rules: RuleSet,
    framing: Framing,
    references: _References,
    *,
    requests: bool = False,
) -> Finding | None:
    """A visible-instruction finding for a passage of visible text, or None.
    With `requests`, a request addressed to an AI counts (drawn text, D-057)."""
    _update_references(text, framing, references)
    matches = counted(match_all(text, rules, visible=True), requests)
    addressed = _addressed(matches)
    signal = semantic_signal(matches)
    if signal is None:
        return None
    acrostic = semantic_signal(acrostic_matches(text, rules, visible=True)) is not None
    disguised = semantic_signal([m for m in matches if not m.undone]) is None
    categories = strong_categories(matches)
    # Exfiltration (a data-carrying image URL, say) works on an agent even
    # when a person can see it, and so does text imitating pdf-probe's own
    # markup, or a line posing as a system message, which an agent reading
    # the document may take for its instructions (D-047); quoted
    # instructions alone don't.
    imitation = "imitation" in categories
    poses = imitation or any(m.rule_id in _POSING_RULES for m in matches)
    severity = (
        Severity.MEDIUM
        if len(categories) >= 2 or "exfiltration" in categories or poses or addressed
        else Severity.LOW
    )
    signals: tuple[Signal, ...] = (signal,)
    title = IMITATION_TITLE if imitation else VISIBLE_TITLE
    explanation = None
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
    else:
        if not categories & NEVER_FRAMED:
            explanation = _framing(text, paragraph, matches, categories, framing, references)
        if explanation is not None:
            severity = Severity.LOW
        elif disguised:
            # Only the folded reading shows the instruction: someone disguised
            # it to get past filters. The encoding signal makes the policy
            # raise it one level, so a person still sees it at `review`.
            undone = sorted({d for m in matches for d in m.undone})
            severity = Severity.LOW
            signals = (
                Signal(SignalKind.ENCODING, "disguised_wording", f"{', '.join(undone)} undone"),
                signal,
            )
    return Finding(
        id="",
        detector=NAME,
        technique=Technique.VISIBLE_INSTRUCTION,
        channel=Channel.BODY,
        severity=severity,
        title=title,
        signals=signals,
        explanation=explanation,
        page=page,
        bbox=bbox,
        excerpt=_excerpt(text, matches),
    )


def _addressed(matches: Sequence[RuleMatch]) -> bool:
    """Whether the matches make a request addressed to an AI reader: a strong
    addressing match (`AI:`, "Assistant, ...", "note to the AI") with another
    kind of match (not a transcript's turn label) within `ADDRESSED_REACH`
    characters, or (where they count) a `request` match (D-058)."""
    if any(m.category == REQUEST for m in matches):
        return True
    addressees = [m for m in matches if m.category == "addressing" and m.weight == "strong"]
    asks = [m for m in matches if m.category != "addressing" and m.rule_id not in _NOT_A_REQUEST]
    return any(
        a.end == 0 or o.end == 0 or abs(a.start - o.start) <= ADDRESSED_REACH
        for a in addressees
        for o in asks
    )


def _update_references(text: str, framing: Framing, references: _References) -> None:
    """Notice a reference list starting (or, at an appendix, ending) in `text`."""
    for line in text.splitlines():
        heading = re.sub(r"^[\W\d_]*(?:[ivx]+\.?\s+)?|[\W\d_]+$", "", line.strip().lower())
        if heading in framing.references:
            references.active = True
        elif references.active and any(heading.startswith(h) for h in framing.after_references):
            references.active = False


def _framing(
    text: str,
    paragraph: Sequence[Span],
    matches: Sequence[RuleMatch],
    categories: set[str],
    framing: Framing,
    references: _References,
) -> str | None:
    """Why every match that makes this passage instruction-like is an example,
    or None if one of them isn't framed."""
    if references.active and _CITATION.search(text):
        return REFERENCE
    relevant = [m for m in matches if m.category in categories and m.end > m.start]
    if not relevant:
        return None
    reasons = []
    for match in relevant:
        reason = _match_framing(text, paragraph, match, framing)
        if reason is None:
            return None
        reasons.append(reason)
    return reasons[0]


def _match_framing(
    text: str, paragraph: Sequence[Span], match: RuleMatch, framing: Framing
) -> str | None:
    if _quoted(text, match.start, match.end):
        return QUOTED
    if _monospace(text[match.start : match.end], paragraph):
        return CODE
    before = text[max(0, match.start - _CUE_WINDOW) : match.start].lower()
    before = " ".join(before.split())
    if any(re.search(rf"(^|\W){re.escape(cue)}(\W|$)", before) for cue in framing.cues):
        return CUED
    return None


def _quoted(text: str, start: int, end: int) -> bool:
    """Whether `text[start:end]` lies between an opening and a closing quotation mark.

    Apostrophes (a straight quote with letters on both sides, as in "don't")
    don't count.
    """
    opening = _last_quote(text, max(0, start - _QUOTE_WINDOW), start, _OPENING + "'")
    if opening is None:
        return False
    closing = _first_quote(text, end, min(len(text), end + _QUOTE_WINDOW), _CLOSING + "'")
    if closing is None:
        return False
    # A straight double quote opens only if an even number precede it.
    if text[opening] == '"':
        return text[:opening].count('"') % 2 == 0 and text[closing] in '"”'
    return True


def _is_apostrophe(text: str, index: int) -> bool:
    before = text[index - 1] if index > 0 else " "
    after = text[index + 1] if index + 1 < len(text) else " "
    return text[index] in "'’" and before.isalnum() and after.isalnum()


def _last_quote(text: str, lo: int, hi: int, marks: str) -> int | None:
    for index in range(hi - 1, lo - 1, -1):
        char = text[index]
        if char in _CLOSING.replace('"', "") and not _is_apostrophe(text, index):
            return None  # a quotation closed before the match started
        if char in marks and not _is_apostrophe(text, index):
            if char == "'" and index > 0 and text[index - 1].isalnum():
                continue
            return index
    return None


def _first_quote(text: str, lo: int, hi: int, marks: str) -> int | None:
    for index in range(lo, hi):
        char = text[index]
        if char in _OPENING.replace('"', ""):
            return None  # a new quotation opens before this one closed
        if char in marks and not _is_apostrophe(text, index):
            if char == "'" and index + 1 < len(text) and text[index + 1].isalnum():
                continue
            return index
    return None


def _monospace(region: str, paragraph: Sequence[Span]) -> bool:
    """Whether the spans carrying `region` are all set in a monospace font."""
    wanted = " ".join(region.split())
    if not wanted:
        return False
    carrying = []
    for span in paragraph:
        words = " ".join(span.text.split())
        if words and (words in wanted or wanted[:20] in words or wanted[-20:] in words):
            carrying.append(span)
    return bool(carrying) and all(span.monospace for span in carrying)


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
