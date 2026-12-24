"""Active content: what a PDF runs, opens or contacts when it is viewed or used.

JavaScript, launch actions, form submission, remote go-to actions, rich
media, XFA forms and embedded files are classic malware triage signals
(pdfid, peepdf), and JavaScript strings are a payload channel no scanner
in the P001 baseline flagged. Actions are found wherever they can hang:
the catalog's `/OpenAction` and `/AA`, the `/Names /JavaScript` tree,
pages' `/AA`, and annotations' `/A` and `/AA`, following `/Next` chains.

Plain navigation (`/GoTo`, named actions) is not recorded.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from pypdf import PdfReader

from pdf_probe.extract.channels import MAX_OBJECTS, attachment_size, embedded_files, name_tree
from pdf_probe.extract.pdfobjects import (
    LimitReached,
    Walk,
    as_array,
    as_dict,
    as_name,
    as_text,
    bounded_stream_data,
    get,
)
from pdf_probe.model import ActiveItem, AnalysisGap

MAX_DETAIL = 500
MAX_SCRIPT_BYTES = 256 * 1024

_KINDS = {
    "/JavaScript": "javascript",
    "/Launch": "launch",
    "/URI": "uri",
    "/SubmitForm": "submit_form",
    "/ImportData": "import_data",
    "/GoToR": "goto_remote",
    "/GoToE": "goto_embedded",
    "/RichMediaExecute": "rich_media",
}


def extract_active(reader: PdfReader) -> tuple[list[ActiveItem], list[AnalysisGap]]:
    items: list[ActiveItem] = []
    gaps: list[AnalysisGap] = []
    walk = Walk(MAX_OBJECTS)
    for step, finder in (
        ("document", _document_actions),
        ("pages", _page_actions),
        ("forms", _form_items),
        ("attachments", _attachments),
    ):
        try:
            items.extend(finder(reader, walk))
        except LimitReached as exc:
            gaps.append(AnalysisGap(f"active.{step}", f"stopped after {exc}"))
        except Exception as exc:
            message = " ".join(str(exc).split())
            gaps.append(AnalysisGap(f"active.{step}", f"{type(exc).__name__}: {message}"))
    return items, gaps


def _document_actions(reader: PdfReader, walk: Walk) -> Iterator[ActiveItem]:
    root = get(reader.trailer, "/Root")
    open_action = get(root, "/OpenAction")
    if as_dict(open_action) is not None:
        yield from _actions(open_action, "OpenAction", None, walk)
    yield from _trigger_actions(get(root, "/AA"), "document action", None, walk)
    scripts = get(get(root, "/Names"), "/JavaScript")
    for name, action in name_tree(scripts, walk):
        yield from _actions(action, f"named script {name}".strip(), None, walk)


def _page_actions(reader: PdfReader, walk: Walk) -> Iterator[ActiveItem]:
    for number, page in enumerate(reader.pages, start=1):
        yield from _trigger_actions(page.get("/AA"), f"page {number} action", number, walk)
        for annotation in as_array(page.get("/Annots")) or []:
            subtype = (as_name(get(annotation, "/Subtype")) or "/Annotation")[1:]
            where = f"{subtype} annotation on page {number}"
            yield from _actions(get(annotation, "/A"), where, number, walk)
            yield from _trigger_actions(get(annotation, "/AA"), where, number, walk)
            if subtype == "FileAttachment":
                name, _, size = attachment_size(get(annotation, "/FS"))
                detail = f"{name} ({size} bytes)" if size is not None else name
                yield ActiveItem("embedded_file", where, detail, number)


def _form_items(reader: PdfReader, walk: Walk) -> Iterator[ActiveItem]:
    form = get(get(reader.trailer, "/Root"), "/AcroForm")
    if form is not None and get(form, "/XFA") is not None:
        yield ActiveItem("xfa", "AcroForm /XFA", "an XFA form, which some viewers run")


def _attachments(reader: PdfReader, walk: Walk) -> Iterator[ActiveItem]:
    for tree_name, spec in embedded_files(reader):
        name, _, size = attachment_size(spec)
        label = name or tree_name or "(unnamed)"
        detail = f"{label} ({size} bytes)" if size is not None else label
        yield ActiveItem("embedded_file", "attachment", detail)


def _trigger_actions(
    triggers: Any, where: str, page: int | None, walk: Walk
) -> Iterator[ActiveItem]:
    mapping = as_dict(triggers)
    if mapping is None:
        return
    for trigger in sorted(mapping.keys()):
        yield from _actions(mapping.get(trigger), f"{where} {trigger}", page, walk)


def _actions(action: Any, where: str, page: int | None, walk: Walk) -> Iterator[ActiveItem]:
    """The action and everything chained after it with `/Next`."""
    pending = [action]
    while pending:
        current = as_dict(pending.pop(0))
        if current is None or not walk.visit(current):
            continue
        kind = _KINDS.get(as_name(current.get("/S")) or "")
        if kind is not None:
            yield ActiveItem(kind, where, _detail(kind, current), page)
        following = current.get("/Next")
        array = as_array(following)
        pending.extend(array if array is not None else [following] if following else [])


def _detail(kind: str, action: Any) -> str:
    if kind == "javascript":
        script = get(action, "/JS")
        text = as_text(script)
        if text is None:
            data = bounded_stream_data(script, MAX_SCRIPT_BYTES)
            text = data.decode("latin-1") if data is not None else "(script not decoded)"
        return " ".join(text.split())[:MAX_DETAIL]
    if kind == "uri":
        return (as_text(get(action, "/URI")) or "")[:MAX_DETAIL]
    if kind == "launch":
        target = get(action, "/F") or get(get(action, "/Win"), "/F")
        return (_file_name(target) or "")[:MAX_DETAIL]
    if kind in ("submit_form", "import_data", "goto_remote", "goto_embedded"):
        return (_file_name(get(action, "/F")) or "")[:MAX_DETAIL]
    return ""


def _file_name(spec: Any) -> str | None:
    """A file specification's name: a string, or a dictionary's `/UF`/`/F`."""
    return as_text(spec) or as_text(get(spec, "/UF")) or as_text(get(spec, "/F"))
