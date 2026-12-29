"""Detectors and the registry that runs them.

A detector reads the document model (and, when the profile renders, the
render evidence) and returns findings. It never touches the PDF libraries
itself, so it can be tested on hand-built documents, and every detector
reads the same span list the content renderer uses (what is flagged is
exactly what is removed).

Adding a technique means adding a module with a class decorated with
`@register`, plus its tests; nothing else needs to change. Detectors run in
registration order. One that raises costs only its own findings: the
failure becomes an analysis gap and the rest still run (fail closed).

A detector may also define `refine(findings, document, context)`, which
runs after every `detect()` and returns the complete, possibly annotated,
list of findings. The semantic detector uses it to attach evidence about
wording to the findings other detectors made.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from pdf_probe.model import AnalysisGap, BBox, Document, Finding
from pdf_probe.ocr import Access
from pdf_probe.ocr_pages import OcrPage, OcrParagraph
from pdf_probe.render import RenderEvidence
from pdf_probe.semantic import RuleSet
from pdf_probe.text import exception_reason

PROFILES = ("fast", "standard", "thorough")
ALL_PROFILES = frozenset(PROFILES)

T = TypeVar("T")


@dataclass(frozen=True)
class DetectionContext:
    """What a detector may use besides the document."""

    profile: str = "standard"
    render: RenderEvidence | None = None
    """None when the profile doesn't render (`fast`)."""
    settings: Mapping[str, Any] = field(default_factory=dict)
    """Per-detector threshold objects from the policy, keyed by detector name."""
    rules: RuleSet | None = None
    """Semantic rules; None means the built-in ones."""
    ocr: Access = field(default_factory=Access)
    """OCR of page regions, for checks the text layer can't settle (D-034)."""
    ocr_pages: Mapping[int, OcrPage] = field(default_factory=dict)
    """Pages that only show pictures of text, as OCR read them (visible text)."""
    ocr_places: Mapping[tuple[int, BBox], tuple[OcrParagraph, ...]] = field(default_factory=dict)
    """Places of drawn text, handwriting or annotation drawings OCR read, by
    (page, the unread finding's box): visible text (D-054)."""
    ocr_pictures: Mapping[tuple[int, BBox], tuple[OcrParagraph, ...]] = field(default_factory=dict)
    """Pictures of text on ordinary pages OCR read (`on`, `thorough`), by
    (page, image box): visible text, like the page's own."""

    def ruleset(self) -> RuleSet:
        return self.rules if self.rules is not None else RuleSet.builtin()

    def setting(self, name: str, default: T) -> T:
        """The policy's settings for detector `name`, or `default`."""
        value = self.settings.get(name, default)
        if not isinstance(value, type(default)):
            raise TypeError(f"settings for {name} must be {type(default).__name__}")
        return value


class Detector(Protocol):
    name: str
    profiles: frozenset[str]

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]: ...


_REGISTRY: list[Detector] = []

D = TypeVar("D")


def register(cls: type[D]) -> type[D]:
    """Class decorator: add an instance of `cls` to the registry."""
    instance: Any = cls()
    if any(existing.name == instance.name for existing in _REGISTRY):
        raise ValueError(f"a detector named {instance.name!r} is already registered")
    _REGISTRY.append(instance)
    return cls


def registered() -> tuple[Detector, ...]:
    _load_builtin_detectors()
    return tuple(_REGISTRY)


def run_all(
    document: Document,
    context: DetectionContext,
    detectors: Iterable[Detector] | None = None,
) -> tuple[list[Finding], list[AnalysisGap]]:
    """Run every detector for `context.profile`; findings get stable ids `F001`..."""
    findings: list[Finding] = []
    gaps: list[AnalysisGap] = []
    active = [
        detector
        for detector in (registered() if detectors is None else detectors)
        if context.profile in detector.profiles
    ]
    for detector in active:
        try:
            findings.extend(detector.detect(document, context))
        except Exception as exc:
            gaps.append(AnalysisGap(f"detector.{detector.name}", exception_reason(exc)))
    for detector in active:
        refine = getattr(detector, "refine", None)
        if refine is None:
            continue
        try:
            findings = list(refine(findings, document, context))
        except Exception as exc:
            gaps.append(AnalysisGap(f"detector.{detector.name}.refine", exception_reason(exc)))
    return number(findings), gaps


def number(findings: Iterable[Finding]) -> list[Finding]:
    """Sort findings by position (page, top to bottom, left to right) and number them."""
    ordered = sorted(findings, key=_position)
    return [
        dataclasses.replace(finding, id=f"F{index:03d}")
        for index, finding in enumerate(ordered, start=1)
    ]


def _position(finding: Finding) -> tuple[Any, ...]:
    page = finding.page if finding.page is not None else 1 << 30
    top = -finding.bbox.y1 if finding.bbox is not None else 0.0
    left = finding.bbox.x0 if finding.bbox is not None else 0.0
    return (
        page,
        top,
        left,
        finding.detector,
        finding.title,
        finding.location or "",
        finding.excerpt,
    )


def _load_builtin_detectors() -> None:
    """Import the built-in detector modules, which register themselves."""
    # Imported here, not at module level, so the registry module has no
    # import cycle with the detectors that use it.
    from pdf_probe.detectors import builtin  # noqa: F401
