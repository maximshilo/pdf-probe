"""The library API: `scan()` a PDF into a `ScanResult`, or `inspect()` its model.

Everything pdf-probe does is reachable from here; the CLI only formats
what these functions return. A scan runs extraction, the render diff and
the detectors in an isolated child process with limits (`sandbox.py`),
then applies the policy. A file that can't be analysed, for whatever
reason, is a result with tier `quarantine` and a one-line `error`, never an
exception and never a clean result. Mistakes by the caller (a missing file,
a directory, an invalid policy or rules file) do raise.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from pdf_probe.content import removed_span_ids, render_content
from pdf_probe.crops import Region
from pdf_probe.detectors import PROFILES, DetectionContext, run_all
from pdf_probe.errors import PdfProbeError
from pdf_probe.flatten import DPI as FLATTEN_DPI
from pdf_probe.flatten import Flattened
from pdf_probe.model import (
    BBox,
    ContentOptions,
    Document,
    ScanResult,
    ScanStats,
    Severity,
    Tier,
    Verdict,
    from_json,
    is_unread,
    page_ranges,
    to_json,
)
from pdf_probe.ocr import MODES as OCR_MODES
from pdf_probe.ocr import PLACES_BUDGET, READING_BUDGET
from pdf_probe.ocr import access as ocr_access
from pdf_probe.ocr_pages import OcrParagraph, picture_places, read_pictures, read_places
from pdf_probe.ocr_pages import read as read_image_pages
from pdf_probe.policy import Policy, decide
from pdf_probe.render import PageImages, RenderOptions, render_evidence
from pdf_probe.sandbox import AnalysisFailed, describe, run_isolated
from pdf_probe.semantic import RuleSet
from pdf_probe.tokens import estimate

_RENDER = {
    "fast": None,
    "standard": RenderOptions(scale=1.5, budget=20.0),
    "thorough": RenderOptions(scale=2.0, budget=None),
}
# Seconds for pypdf's second text extraction (invisible Unicode, extractor
# disagreement) per document.
_TEXT_BUDGET: dict[str, float | None] = {"fast": 5.0, "standard": 10.0, "thorough": None}
_MIB = 1024 * 1024


@dataclass(frozen=True)
class Limits:
    """Bounds on the analysis of one file. Exceeding any is `quarantine`."""

    timeout: float = 120.0
    """Seconds for the whole analysis."""
    max_bytes: int = 256 * _MIB
    max_pages: int = 5_000
    memory: int | None = 2048 * _MIB
    """Address-space limit for the analysing process (enforced on Linux only)."""


def scan(
    path: Path | str,
    *,
    policy: Policy | None = None,
    profile: str | None = None,
    password: str = "",
    rules: Sequence[Path] = (),
    isolate: bool = True,
    limits: Limits | None = None,
    content: bool = False,
    options: ContentOptions | None = None,
    ocr: str = "auto",
) -> ScanResult:
    """Scan the PDF at `path`: findings, a verdict, and any analysis gaps.

    With `content=True` (or any `options`) the result also carries the
    sanitised content Markdown, the visible text without anything a finding
    removed, and the record of what it leaves out. `options` sets how the
    content is written (hidden-content mode, links, spotlighting, budgets).

    `ocr` (D-034): `auto` runs the targeted OCR checks when Tesseract is
    installed; `on` also reads pages that only show images of text into
    the content, and records a gap when Tesseract is missing; `off`
    never runs OCR.

    `profile` defaults to the policy's (`standard`). `rules` are extra rule
    files on top of the built-in ones. With `isolate=False` the analysis
    runs in this process, without the timeout and memory limit: only for
    callers that sandbox pdf-probe themselves.
    """
    file = _check_file(Path(path))
    policy = policy or Policy.default()
    profile = profile or policy.profile
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}; choose one of {', '.join(PROFILES)}")
    if options is not None:
        content = True
    if ocr not in OCR_MODES:
        raise ValueError(f"unknown OCR mode {ocr!r}; choose one of {', '.join(OCR_MODES)}")
    rule_files = [Path(rule) for rule in rules]
    ruleset = RuleSet.load(rule_files)  # invalid rules are the caller's error: raise here
    limits = limits or Limits()
    start = time.perf_counter()
    sha256, size = _digest(file)
    base = ScanResult(
        tool_version=_version(),
        file=file.name,
        sha256=sha256,
        pages=0,
        profile=profile,
        verdict=Verdict(Tier.QUARANTINE),
    )
    if size > limits.max_bytes:
        error = f"the file is larger than the limit ({size:,} > {limits.max_bytes:,} bytes)"
        return _quarantine(base, error, start)
    if isolate:
        request = {
            "path": str(file.resolve()),
            "password": password,
            "profile": profile,
            "policy": to_json(policy),
            "rules": [str(rule.resolve()) for rule in rule_files],
            "max_pages": limits.max_pages,
            "content": content,
            "options": to_json(options) if options is not None else None,
            "sha256": sha256,
            "ocr": ocr,
        }
        outcome = run_isolated("scan", request, timeout=limits.timeout, memory=limits.memory)
        if outcome.error is not None:
            return _quarantine(base, outcome.error, start)
        try:
            analysed = ScanResult.from_json(outcome.value)
        except (ValueError, TypeError, KeyError):
            return _quarantine(base, "the analysis sent back a malformed result", start)
        problem = inconsistency(analysed, profile=profile, content=content)
        if problem is not None:
            return _quarantine(
                base, f"the analysis sent back an inconsistent result ({problem})", start
            )
    else:
        try:
            analysed = ScanResult.from_json(
                _analyse(
                    str(file),
                    password,
                    profile,
                    policy,
                    ruleset,
                    limits.max_pages,
                    content,
                    options,
                    sha256,
                    ocr,
                )
            )
        except AnalysisFailed as exc:
            return _quarantine(base, str(exc), start)
        except Exception as exc:
            return _quarantine(base, describe(exc), start)
    stats = replace(analysed.stats, seconds=round(time.perf_counter() - start, 3))
    return replace(
        analysed, tool_version=base.tool_version, file=file.name, sha256=sha256, stats=stats
    )


def inspect(
    path: Path | str, *, password: str = "", isolate: bool = True, limits: Limits | None = None
) -> Document:
    """The document model of `path` (spans, channels, active content), for debugging.

    Raises `PdfProbeError` with a one-line reason if it can't be built.
    """
    file = _check_file(Path(path))
    limits = limits or Limits()
    if not isolate:
        return from_json(Document, _model(str(file), password, limits.max_pages))
    request = {"path": str(file.resolve()), "password": password, "max_pages": limits.max_pages}
    outcome = run_isolated("inspect", request, timeout=limits.timeout, memory=limits.memory)
    if outcome.error is not None:
        raise PdfProbeError(outcome.error)
    return from_json(Document, outcome.value)


def page_crops(
    path: Path | str,
    regions: Sequence[Region],
    *,
    password: str = "",
    isolate: bool = True,
    limits: Limits | None = None,
) -> dict[str, bytes]:
    """PNG crops of the page around each region (for the HTML report), by
    region id. Rendered in the analysing child like a scan; a region that
    can't be rendered, or a failure, gives no image rather than an error."""
    file = _check_file(Path(path))
    limits = limits or Limits()
    wanted = [{"id": r.id, "page": r.page, "bbox": to_json(r.bbox)} for r in regions]
    request = {"path": str(file.resolve()), "password": password, "regions": wanted}
    if isolate:
        outcome = run_isolated("crops", request, timeout=limits.timeout, memory=limits.memory)
        if outcome.error is not None or not isinstance(outcome.value, dict):
            return {}
        encoded = outcome.value
    else:
        try:
            encoded = crops_request(request)
        except Exception:
            return {}
    images = {}
    for key, value in encoded.items():
        try:
            images[str(key)] = base64.b64decode(str(value), validate=True)
        except (ValueError, TypeError):
            continue
    return images


def flatten(
    path: Path | str,
    out: Path | str,
    *,
    dpi: int = FLATTEN_DPI,
    pages: str | None = None,
    password: str = "",
    annotations: bool = True,
    isolate: bool = True,
    limits: Limits | None = None,
) -> Flattened:
    """Write an image-only copy of the PDF at `path` to `out`: each page (or
    each of `pages`, e.g. `"1,4-6"`) rendered at `dpi` and nothing else, so no
    text, fonts, forms, scripts, attachments or metadata of the original.

    Rendered in the analysing child under `limits`; written atomically and
    deterministically. `annotations=False` leaves out what annotations draw
    on the page. `Flattened.unread_pages` lists the pages whose visible
    content pdf-probe couldn't read (drawn text, handwriting, pictures):
    the copy passes it on unchecked. Raises `PdfProbeError` with a one-line
    reason when the file can't be rendered or the copy written;
    `ValueError` for bad arguments."""
    import tempfile

    from pdf_probe.flatten import MAX_DPI, MIN_DPI, check_answer, check_unread, pixels, write_pdf
    from pdf_probe.io import replacing

    file = _check_file(Path(path))
    target = Path(out)
    if target.exists() and target.resolve() == file.resolve():
        raise ValueError("the copy would overwrite the original; choose another output file")
    if not MIN_DPI <= dpi <= MAX_DPI:
        raise ValueError(f"dpi must be between {MIN_DPI} and {MAX_DPI}")
    if pages:
        page_ranges(pages)
    limits = limits or Limits()
    _, size = _digest(file)
    if size > limits.max_bytes:
        raise PdfProbeError(
            f"the file is larger than the limit ({size:,} > {limits.max_bytes:,} bytes)"
        )
    with tempfile.TemporaryDirectory(prefix="pdf-probe-") as folder:
        request = {
            "path": str(file.resolve()),
            "password": password,
            "folder": folder,
            "dpi": dpi,
            "pages": pages,
            "annotations": annotations,
            "max_pages": limits.max_pages,
        }
        if isolate:
            outcome = run_isolated("flatten", request, timeout=limits.timeout, memory=limits.memory)
            if outcome.error is not None:
                raise PdfProbeError(outcome.error)
            answer = outcome.value
        else:
            try:
                answer = flatten_request(request)
            except PdfProbeError:
                raise
            except Exception as exc:
                raise PdfProbeError(describe(exc)) from exc
        count, rendered = check_answer(answer, pages=pages, dpi=dpi, max_pages=limits.max_pages)
        unread = check_unread(answer, rendered)
        images = (pixels(Path(folder), page) for page in rendered)
        with replacing(target, encoding=None) as stream:
            write_pdf(stream, rendered, images, producer=f"pdf-probe {_version()}")
    return Flattened(target, len(rendered), count, dpi, target.stat().st_size, unread)


def inconsistency(result: ScanResult, *, profile: str, content: bool) -> str | None:
    """Why the child's answer contradicts itself or the request, or None.

    Cheap checks the parent can make without parsing the PDF itself: they
    catch a child that is broken or tampered with clumsily. A child taken
    over by a hostile file could still send a self-consistent false
    result; only an operating-system sandbox around pdf-probe (the
    container image) limits what such a child can reach."""
    if result.verdict.tier is Tier.QUARANTINE or result.error is not None:
        return "a quarantine verdict without the parent deciding it"
    if result.profile != profile:
        return "a different profile"
    if (result.content is not None) != content:
        return "content that wasn't asked for" if result.content is not None else "no content"
    expected = Tier.CLEAN
    if any(f.severity is Severity.HIGH for f in result.findings):
        expected = Tier.FLAGGED
    elif any(f.severity is Severity.MEDIUM for f in result.findings):
        expected = Tier.REVIEW
    if result.verdict.tier is not expected:
        return "a verdict that doesn't follow from its findings"
    unread = [f for f in result.findings if is_unread(f)]
    verdict = result.verdict
    if (
        verdict.unread != len(unread)
        or verdict.unread_pages != tuple(sorted({f.page for f in unread if f.page is not None}))
        or verdict.gap_steps != tuple(dict.fromkeys(gap.step for gap in result.gaps))
        or verdict.incomplete != bool(unread or result.gaps)
    ):
        return "an incomplete qualifier that doesn't follow from its findings and gaps"
    if result.stats.removed_spans > result.stats.spans:
        return "more spans removed than found"
    for finding in result.findings:
        if finding.page is not None and not 1 <= finding.page <= result.pages:
            return "a finding on a page the document doesn't have"
        for span_id in finding.span_ids:
            page = _span_page(span_id)
            if page is None or not 1 <= page <= result.pages:
                return "a finding that refers to a span the document doesn't have"
    return None


def _span_page(span_id: str) -> int | None:
    """The page number in a span id (`p<page>-s<index>`), or None."""
    head, _, index = span_id.partition("-s")
    if not head.startswith("p") or not head[1:].isdigit() or not index.isdigit():
        return None
    return int(head[1:])


def _check_file(path: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")
    if path.is_dir():
        raise IsADirectoryError(f"{path} is a directory")
    return path


def _digest(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _quarantine(base: ScanResult, error: str, start: float) -> ScanResult:
    return replace(
        base,
        verdict=Verdict(Tier.QUARANTINE, (f"could not analyse: {error}",)),
        error=error,
        stats=ScanStats(seconds=round(time.perf_counter() - start, 3)),
    )


def _version() -> str:
    from pdf_probe import __version__

    return __version__


# ------------------------------------------------------- in the analyser


def _analyse(
    path: str,
    password: str,
    profile: str,
    policy: Policy,
    rules: RuleSet,
    max_pages: int,
    content: bool = False,
    content_options: ContentOptions | None = None,
    sha256: str = "",
    ocr_mode: str = "auto",
) -> dict[str, Any]:
    """The whole analysis of one file, as `ScanResult` JSON. Runs in the child.

    `sha256` is the file's hash, computed by the parent (it seeds the
    spotlighting nonce)."""
    from pdf_probe.extract.document import load

    file = Path(path)
    document, load_gaps = load(
        file, password, max_pages=max_pages, text_budget=_TEXT_BUDGET[profile]
    )
    options = _RENDER[profile]
    render = render_evidence(file, document.pages, options, password=password) if options else None
    images: list[PageImages] = []

    def page_images() -> PageImages:
        images.append(PageImages(file, password))
        return images[-1]

    def drawn_images() -> PageImages:
        # The page's own text is already in the content: OCR reads only
        # what is drawn (handwriting over a paragraph, say).
        images.append(PageImages(file, password, text=False))
        return images[-1]

    def annotated_images() -> PageImages:
        images.append(PageImages(file, password, annotations=True, text=False))
        return images[-1]

    reading = ocr_mode == "on" or (profile == "thorough" and ocr_mode != "off")
    ocr = ocr_access(ocr_mode, page_images, READING_BUDGET if reading else None)
    places_budget = READING_BUDGET if reading else PLACES_BUDGET
    places_ocr = ocr_access(ocr_mode, drawn_images, places_budget)
    annotated_ocr = ocr_access(ocr_mode, annotated_images, places_budget)
    annotated_ocr.budget = places_ocr.budget  # one budget for both renderings
    try:
        image_pages = read_image_pages(document, ocr) if reading else {}
        ocr_places: dict[tuple[int, BBox], tuple[OcrParagraph, ...]] = {}
        ocr_pictures: dict[tuple[int, BBox], tuple[OcrParagraph, ...]] = {}
        if ocr_mode != "off" and places_ocr.available:
            # After the built-in detectors registered, so their order stands.
            from pdf_probe.detectors import builtin  # noqa: F401
            from pdf_probe.detectors.unread import UnreadDetector

            # D-054: what the unread detector would mark is read first, in
            # every OCR mode, so it reaches the content and its wording is checked.
            places = UnreadDetector().detect(
                document, DetectionContext(profile, render, ocr_pages=image_pages)
            )
            read_pages, ocr_places = read_places(places, places_ocr, annotated_ocr)
            image_pages = {**read_pages, **image_pages}
            if reading:
                # Pictures of text on ordinary pages, with what budget is left:
                # only when asked to read more (`on`, `thorough`), for their cost.
                ocr_pictures = read_pictures(picture_places(document), places_ocr)
        context = DetectionContext(
            profile, render, policy.settings(), rules, ocr, image_pages, ocr_places, ocr_pictures
        )
        findings, detector_gaps = run_all(document, context)
        gaps = list(load_gaps) + list(render.gaps if render else ()) + detector_gaps
        gaps += ocr.all_gaps()
        gaps += [g for g in places_ocr.all_gaps() + annotated_ocr.all_gaps() if g not in gaps]
        findings, verdict = decide(findings, gaps, policy)
        removed = removed_span_ids(findings)
        rendered = None
        if content:
            content_options = content_options or ContentOptions()
            rendered = render_content(
                document,
                findings,
                verdict,
                _version(),
                content_options,
                sha256=sha256,
                ocr_pages=image_pages,
                ocr_places={**ocr_places, **ocr_pictures},
            )
    finally:
        for opened in images:
            opened.close()
    plain = "\n".join(page.pypdf_text for page in document.pages)
    result = ScanResult(
        tool_version="",
        file=file.name,
        sha256="",
        pages=document.page_count,
        profile=profile,
        verdict=verdict,
        findings=tuple(findings),
        gaps=tuple(gaps),
        stats=ScanStats(
            spans=len(document.spans()),
            removed_spans=len(removed),
            rendered_pages=len(render.rendered_pages) if render else 0,
            content_tokens=estimate(rendered.markdown) if rendered else None,
            text_tokens=estimate(plain),
        ),
        content=rendered.markdown if rendered else None,
        omissions=rendered.omissions if rendered else (),
        options=content_options if rendered else None,
    )
    return result.to_json()


def _model(path: str, password: str, max_pages: int) -> dict[str, Any]:
    from pdf_probe.extract.document import load

    document, _ = load(Path(path), password, max_pages=max_pages)
    data: dict[str, Any] = to_json(document)
    return data


def analyse_request(request: dict[str, Any]) -> dict[str, Any]:
    """`scan()`'s work in the analysing child, from its JSON request."""
    _quiet_pypdf()
    policy = from_json(Policy, request["policy"])
    rules = RuleSet.load(Path(rule) for rule in request["rules"])
    options = request.get("options")
    return _analyse(
        request["path"],
        request["password"],
        request["profile"],
        policy,
        rules,
        request["max_pages"],
        bool(request.get("content")),
        from_json(ContentOptions, options) if options is not None else None,
        str(request.get("sha256", "")),
        str(request.get("ocr", "auto")),
    )


def model_request(request: dict[str, Any]) -> dict[str, Any]:
    """`inspect()`'s work in the analysing child."""
    _quiet_pypdf()
    return _model(request["path"], request["password"], request["max_pages"])


def _quiet_pypdf() -> None:
    """pypdf warns about every malformed structure it recovers from. In the
    analysing child nobody configures logging, and without a handler Python
    would print those warnings on stderr. (In-process scans leave the host's
    logging alone.)"""
    logging.getLogger("pypdf").setLevel(logging.ERROR)


def crops_request(request: dict[str, Any]) -> dict[str, Any]:
    """`page_crops()`'s work in the analysing child."""
    from pdf_probe.crops import Region as CropRegion
    from pdf_probe.crops import render_crops

    _quiet_pypdf()
    regions = [
        CropRegion(str(item["id"]), int(item["page"]), from_json(BBox, item["bbox"]))
        for item in request["regions"]
    ]
    return render_crops(Path(request["path"]), regions, request["password"])


def flatten_request(request: dict[str, Any]) -> dict[str, Any]:
    """`flatten()`'s rendering in the analysing child."""
    from pdf_probe.flatten import render_pages

    _quiet_pypdf()
    return render_pages(
        Path(request["path"]),
        Path(request["folder"]),
        password=request["password"],
        dpi=int(request["dpi"]),
        pages=request["pages"],
        annotations=bool(request["annotations"]),
        max_pages=int(request["max_pages"]),
    )
