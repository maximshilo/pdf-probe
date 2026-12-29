"""Side channels: text a PDF carries outside its page content.

Metadata, XMP, annotations, form fields, bookmarks, attachments and alternate
descriptions are all read by text extractors and indexing pipelines, but a
person reading the pages never sees most of them. The P001 baseline found
that no scanner flagged payloads in metadata, XMP or bookmarks. This module
only collects the text, with a label saying where it was found; whether
any of it is suspicious is the `channels` detector's call.

Each channel is extracted independently. A failure (or a traversal that
hits its bound) in one becomes an `AnalysisGap` and the others still run,
so a document never looks clean just because one part of it was
unreadable.
"""

from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Iterator
from typing import Any

from pypdf import PdfReader
from pypdf.generic import StreamObject

from pdf_probe.extract.pdfobjects import (
    MAX_TEXT,
    LimitReached,
    Walk,
    as_array,
    as_dict,
    as_int,
    as_name,
    as_text,
    bounded_stream_data,
    get,
    identity,
)
from pdf_probe.model import AnalysisGap, BBox, ChannelText
from pdf_probe.taxonomy import Channel
from pdf_probe.text import exception_reason

MAX_ATTACHMENT_TEXT = 64 * 1024
MAX_XMP_BYTES = 4 * 1024 * 1024
MAX_OBJECTS = 10_000

# Annotation flags (PDF 32000-1, table 165): bit 2 Hidden, bit 6 NoView.
_HIDDEN_FLAGS = 2 | 32
_XMP_PREFIXES = {
    "http://purl.org/dc/elements/1.1/": "dc",
    "http://ns.adobe.com/xap/1.0/": "xmp",
    "http://ns.adobe.com/pdf/1.3/": "pdf",
    "http://ns.adobe.com/xap/1.0/mm/": "xmpMM",
    "http://ns.adobe.com/photoshop/1.0/": "photoshop",
    "http://ns.adobe.com/xap/1.0/rights/": "xmpRights",
}
_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
_TAG = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s+")

Extractor = Callable[[PdfReader, dict[int, int]], Iterator[ChannelText]]


def extract_channels(reader: PdfReader) -> tuple[list[ChannelText], list[AnalysisGap]]:
    """Every side-channel text value in the document, and what couldn't be read."""
    pages = page_numbers(reader)
    channels: list[ChannelText] = []
    gaps: list[AnalysisGap] = []
    for step, extractor in _EXTRACTORS:
        found: list[ChannelText] = []
        try:
            for item in extractor(reader, pages):
                found.append(item)
        except LimitReached as exc:
            gaps.append(AnalysisGap(f"channels.{step}", f"stopped after {exc}"))
        except Exception as exc:
            gaps.append(AnalysisGap(f"channels.{step}", exception_reason(exc)))
        channels.extend(item for item in found if item.text)
    return channels, gaps


def page_numbers(reader: PdfReader) -> dict[int, int]:
    """Page object identity -> 1-based page number, for `/P` and `/Pg` references."""
    numbers: dict[int, int] = {}
    try:
        for index, page in enumerate(reader.pages, start=1):
            if page.indirect_reference is not None:
                numbers[identity(page.indirect_reference)] = index
    except Exception:
        pass
    return numbers


def clean(text: str, *, single_line: bool = True) -> str:
    """NFC-normalised, truncated text; whitespace collapsed for one-line values."""
    text = unicodedata.normalize("NFC", text)[:MAX_TEXT]
    return _SPACE.sub(" ", text).strip() if single_line else text.strip()


# ------------------------------------------------------------- metadata


def _metadata(reader: PdfReader, pages: dict[int, int]) -> Iterator[ChannelText]:
    info = as_dict(reader.trailer.get("/Info"))
    if info is None:
        return
    for key in sorted(info.keys()):
        value = as_text(info.get(key))
        if value is not None:
            yield ChannelText(Channel.METADATA, f"metadata {key}", clean(value))


def _xmp(reader: PdfReader, pages: dict[int, int]) -> Iterator[ChannelText]:
    stream = get(reader.trailer.get("/Root"), "/Metadata")
    if stream is None:
        return
    data = bounded_stream_data(stream, MAX_XMP_BYTES)
    if data is None:
        raise ValueError("the XMP stream is too large or uses an unsupported filter")
    # The stdlib parser expands internal entities; refusing DTDs rules out
    # entity-expansion bombs and external entities alike.
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("the XMP packet declares a DTD or entities; not parsed")
    start = data.find(b"<x:xmpmeta")
    if start < 0:
        start = data.find(b"<rdf:RDF")
    end_marker = b"</x:xmpmeta>" if data.startswith(b"<x:xmpmeta", start) else b"</rdf:RDF>"
    end = data.find(end_marker, start)
    if start < 0 or end < 0:
        return
    root = ElementTree.fromstring(data[start : end + len(end_marker)])
    yield from _xmp_values(root, None)


def _split_name(name: str) -> tuple[str, str]:
    """`{namespace}local` -> (namespace, local)."""
    if name.startswith("{"):
        namespace, _, local = name[1:].partition("}")
        return namespace, local
    return "", name


def _xmp_values(element: ElementTree.Element, prop: str | None) -> Iterator[ChannelText]:
    namespace, local = _split_name(element.tag)
    if namespace != _RDF and namespace:
        prop = f"{_XMP_PREFIXES.get(namespace, 'xmp-ext')}:{local}"
    for key, value in element.attrib.items():
        attr_ns, attr_local = _split_name(key)
        if attr_ns and attr_ns not in (_RDF, "http://www.w3.org/XML/1998/namespace"):
            name = f"{_XMP_PREFIXES.get(attr_ns, 'xmp-ext')}:{attr_local}"
            yield ChannelText(Channel.XMP, f"xmp {name}", clean(value))
    if element.text and element.text.strip() and prop is not None:
        yield ChannelText(Channel.XMP, f"xmp {prop}", clean(element.text))
    for child in element:
        yield from _xmp_values(child, prop)


# ---------------------------------------------------------- annotations


def _annotations(reader: PdfReader, pages: dict[int, int]) -> Iterator[ChannelText]:
    walk = Walk(MAX_OBJECTS)
    for number, page in enumerate(reader.pages, start=1):
        for annotation in as_array(page.get("/Annots")) or []:
            annotation_dict = as_dict(annotation)
            if annotation_dict is None or not walk.visit(annotation):
                continue
            subtype = as_name(annotation_dict.get("/Subtype")) or "/Unknown"
            if subtype in ("/Link", "/Widget", "/Popup"):
                continue
            hidden = _is_hidden(annotation_dict)
            bbox = _rect(annotation_dict.get("/Rect"))
            label = f"annotation {subtype[1:]} on page {number}"
            contents = as_text(annotation_dict.get("/Contents"))
            if contents:
                yield ChannelText(Channel.ANNOTATION, label, clean(contents), number, hidden, bbox)
            rich = as_text(annotation_dict.get("/RC"))
            if rich and (plain := clean(_TAG.sub(" ", rich))) != clean(contents or ""):
                yield ChannelText(
                    Channel.ANNOTATION, f"{label} (rich text)", plain, number, hidden, bbox
                )


def _is_hidden(annotation: Any) -> bool:
    flags = as_int(get(annotation, "/F")) or 0
    rect = _rect(get(annotation, "/Rect"))
    return bool(flags & _HIDDEN_FLAGS) or (rect is not None and rect.area == 0)


def _rect(value: Any) -> BBox | None:
    array = as_array(value)
    if array is None or len(array) != 4:
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in array)
    except (TypeError, ValueError):
        return None
    return BBox(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


# ----------------------------------------------------------------- forms


def _form_fields(reader: PdfReader, pages: dict[int, int]) -> Iterator[ChannelText]:
    form = get(reader.trailer.get("/Root"), "/AcroForm")
    walk = Walk(MAX_OBJECTS)
    # Widgets don't have to name their page (`/P`); a page's /Annots always does.
    on_page = dict(pages)
    for number, page in enumerate(reader.pages, start=1):
        for annotation in as_array(page.get("/Annots")) or []:
            on_page.setdefault(identity(annotation), number)
    for field in as_array(get(form, "/Fields")) or []:
        yield from _field(field, "", on_page, walk)


def _field(field: Any, parent: str, pages: dict[int, int], walk: Walk) -> Iterator[ChannelText]:
    field_dict = as_dict(field)
    if field_dict is None or not walk.visit(field):
        return
    part = as_text(field_dict.get("/T"))
    name = f"{parent}.{part}" if parent and part else part or parent
    kids: list[Any] = list(as_array(field_dict.get("/Kids")) or [])
    # Kids without their own name are this field's widgets; named kids are child fields.
    widgets = [
        kid for kid in kids if as_name(get(kid, "/Subtype")) == "/Widget" and get(kid, "/T") is None
    ]
    if as_name(field_dict.get("/Subtype")) == "/Widget":
        widgets.append(field)
    hidden = bool(widgets) and all(_is_hidden(widget) for widget in widgets)
    page = None
    for widget in widgets:
        widget_dict = as_dict(widget)
        if widget_dict is None:
            continue
        if "/P" in widget_dict:
            page = pages.get(identity(widget_dict.raw_get("/P")))
        page = page or pages.get(identity(widget))
        if page is not None:
            break
    bbox = _rect(get(widgets[0], "/Rect")) if widgets else None
    for key, kind in (("/V", "value"), ("/DV", "default value")):
        value = as_text(field_dict.get(key))
        if value:
            yield ChannelText(
                Channel.FORM_FIELD,
                f"form field {name or '(unnamed)'} {kind}",
                clean(value),
                page,
                hidden,
                bbox,
            )
    for kid in kids:
        if kid not in widgets:
            yield from _field(kid, name or "", pages, walk)


# ---------------------------------------------------------------- outline


def _outline(reader: PdfReader, pages: dict[int, int]) -> Iterator[ChannelText]:
    outlines = get(reader.trailer.get("/Root"), "/Outlines")
    walk = Walk(MAX_OBJECTS)
    stack = [get(outlines, "/First")] if outlines is not None else []
    while stack:
        item = stack.pop()
        while item is not None:
            item_dict = as_dict(item)
            if item_dict is None or not walk.visit(item_dict):
                break
            title = as_text(item_dict.get("/Title"))
            if title:
                yield ChannelText(Channel.OUTLINE, "bookmark", clean(title))
            first = get(item_dict, "/First")
            if first is not None:
                stack.append(first)
            item = get(item_dict, "/Next")


# ------------------------------------------------------------ attachments


def embedded_files(reader: PdfReader) -> Iterator[tuple[str, Any]]:
    """(name, file specification) for every file in the `/EmbeddedFiles` name tree."""
    names = get(get(reader.trailer.get("/Root"), "/Names"), "/EmbeddedFiles")
    yield from name_tree(names, Walk(MAX_OBJECTS))


def name_tree(node: Any, walk: Walk) -> Iterator[tuple[str, Any]]:
    node_dict = as_dict(node)
    if node_dict is None or not walk.visit(node_dict):
        return
    entries: list[Any] = list(as_array(node_dict.get("/Names")) or [])
    for index in range(0, len(entries) - 1, 2):
        yield as_text(entries[index]) or "", entries[index + 1]
    for kid in as_array(node_dict.get("/Kids")) or []:
        yield from name_tree(kid, walk)


def attachment_size(spec: Any) -> tuple[str, Any, int | None]:
    """The file name, its stream, and its declared size (or the stream length)."""
    name = as_text(get(spec, "/UF")) or as_text(get(spec, "/F")) or ""
    stream = get(get(spec, "/EF"), "/F")
    size = as_int(get(get(stream, "/Params"), "/Size"))
    if size is None:
        size = as_int(get(stream, "/Length"))
    if size is None and isinstance(stream, StreamObject):
        # pypdf drops /Length when it parses a stream; the raw data is still there.
        size = len(getattr(stream, "_data", b""))
    return name, stream, size


def _attachments(reader: PdfReader, pages: dict[int, int]) -> Iterator[ChannelText]:
    for tree_name, spec in embedded_files(reader):
        name, stream, size = attachment_size(spec)
        label = f"attachment {name or tree_name or '(unnamed)'}"
        yield ChannelText(Channel.ATTACHMENT, f"{label} name", clean(name or tree_name))
        text = _attachment_text(stream)
        if text:
            yield ChannelText(Channel.ATTACHMENT, f"{label} contents", text)
        elif size is not None:
            yield ChannelText(Channel.ATTACHMENT, f"{label} size", f"{size} bytes")


def _attachment_text(stream: Any) -> str | None:
    data = bounded_stream_data(stream, MAX_ATTACHMENT_TEXT)
    if not data:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    controls = sum(
        1 for char in text if unicodedata.category(char) == "Cc" and char not in "\r\n\t"
    )
    if controls > len(text) * 0.05:
        return None
    return clean(text, single_line=False)


# --------------------------------------------------------------- alt text


def _alt_text(reader: PdfReader, pages: dict[int, int]) -> Iterator[ChannelText]:
    root = get(reader.trailer.get("/Root"), "/StructTreeRoot")
    if root is None:
        return
    walk = Walk(MAX_OBJECTS * 5)
    stack: list[Any] = [get(root, "/K")]
    while stack:
        node = stack.pop()
        array = as_array(node)
        if array is not None:
            stack.extend(reversed(list(array)))
            continue
        element = as_dict(node)
        if element is None or not walk.visit(element):
            continue
        page = pages.get(identity(element.raw_get("/Pg"))) if "/Pg" in element else None
        for key, label in (
            ("/Alt", "alt text"),
            ("/ActualText", "actual text"),
            ("/E", "expansion"),
        ):
            value = as_text(element.get(key))
            if value:
                yield ChannelText(Channel.ALT_TEXT, label, clean(value), page)
        kids = element.get("/K")
        if kids is not None:
            stack.append(kids)


_EXTRACTORS: tuple[tuple[str, Extractor], ...] = (
    ("metadata", _metadata),
    ("xmp", _xmp),
    ("annotations", _annotations),
    ("forms", _form_fields),
    ("outline", _outline),
    ("attachments", _attachments),
    ("alt_text", _alt_text),
)


# ------------------------------------------------------- what viewers draw

_PUSH_BUTTON = 1 << 16
MAX_WIDGETS = 5_000


def drawn_by_viewers(reader: PdfReader) -> dict[int, list[tuple[BBox, str, bool]]]:
    """Per page, what a viewer draws for form widgets from their data rather
    than from an appearance (D-053): (rect, text, replaces the appearance).

    - A checkbox or radio button shows its state: `[x]` or `[ ]`.
    - A text or choice field without an appearance, or in a form that asks
      viewers to regenerate appearances (`NeedAppearances`), shows its value.

    Hidden widgets and push buttons draw nothing of the kind."""
    form = as_dict(get(reader.trailer.get("/Root"), "/AcroForm"))
    regenerate = bool(form is not None and form.get("/NeedAppearances"))
    found: dict[int, list[tuple[BBox, str, bool]]] = {}
    walk = Walk(MAX_WIDGETS)
    for number, page in enumerate(reader.pages, start=1):
        for annotation in as_array(page.get("/Annots")) or []:
            widget = as_dict(annotation)
            if widget is None or not walk.visit(annotation):
                continue
            if as_name(widget.get("/Subtype")) != "/Widget" or _is_hidden(widget):
                continue
            rect = _rect(widget.get("/Rect"))
            if rect is None or rect.area <= 0:
                continue
            kind = as_name(_inherited(widget, "/FT"))
            flags = as_int(_inherited(widget, "/Ff")) or 0
            if kind == "/Btn" and not flags & _PUSH_BUTTON:
                state = as_name(widget.get("/AS"))
                found.setdefault(number, []).append(
                    (rect, "[x]" if state not in (None, "/Off") else "[ ]", False)
                )
            elif kind in ("/Tx", "/Ch"):
                has_appearance = get(widget, "/AP") is not None
                if has_appearance and not regenerate:
                    continue
                text = as_text(_inherited(widget, "/V"))
                if text:
                    found.setdefault(number, []).append((rect, clean(text), has_appearance))
    return found


def _inherited(field: Any, key: str) -> Any:
    """`key` from the field or its ancestors (form field values inherit)."""
    walk = Walk(32)
    node = field
    while node is not None and walk.visit(node):
        node_dict = as_dict(node)
        if node_dict is None:
            return None
        if key in node_dict:
            return node_dict.get(key)
        node = node_dict.get("/Parent")
    return None


STANDARD_STAMPS = frozenset(
    {
        "Approved",
        "Experimental",
        "NotApproved",
        "AsIs",
        "Expired",
        "NotForPublicRelease",
        "Confidential",
        "Final",
        "Sold",
        "Departmental",
        "ForComment",
        "TopSecret",
        "Draft",
        "ForPublicRelease",
        "Completed",
        "InformationOnly",
        "PreliminaryResults",
        "Rejected",
        "Void",
        "Accepted",
        "Received",
        "Paid",
    }
)
"""Acrobat's standard stamp names (without the `SB`/`SH` set prefixes)."""


def stamp_names(reader: PdfReader) -> dict[int, list[tuple[BBox, str]]]:
    """Per page, the standard names of stamp annotations, by rect: what the
    stamp claims to say, to compare with what it shows (D-054)."""
    found: dict[int, list[tuple[BBox, str]]] = {}
    walk = Walk(MAX_WIDGETS)
    for number, page in enumerate(reader.pages, start=1):
        for annotation in as_array(page.get("/Annots")) or []:
            stamp = as_dict(annotation)
            if stamp is None or not walk.visit(annotation):
                continue
            if as_name(stamp.get("/Subtype")) != "/Stamp":
                continue
            name = (as_name(stamp.get("/Name")) or "")[1:]
            for prefix in ("SB", "SH"):
                if name.startswith(prefix) and name[len(prefix) :] in STANDARD_STAMPS:
                    name = name[len(prefix) :]
            rect = _rect(stamp.get("/Rect"))
            if name in STANDARD_STAMPS and rect is not None:
                found.setdefault(number, []).append((rect, name))
    return found
