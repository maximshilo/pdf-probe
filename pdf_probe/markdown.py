"""Building a Markdown report document, one section at a time.

Every pipeline stage that contributes to the final report writes through this
class instead of assembling and joining raw string lists by hand.

Most of what goes into a report comes from the PDF: page text, metadata,
bookmark titles, attachment and form-field names, even the file name. That
text is untrusted (D-009). If it reached the report unescaped, a document
could write its own headings, list items, Markdown links or verdicts into
the report an agent reads. So every section builder escapes the strings it is given by
default. Only strings explicitly wrapped in :class:`Markdown` (the report's
own markup, such as code spans built by :meth:`MarkdownReport.code`) pass
through unchanged. Control characters in untrusted text are replaced with
U+FFFD wherever it lands, code blocks included.

Bare URLs are left as text: CommonMark doesn't link them, but GitHub-flavoured
renderers autolink them. Neutralising URLs is planned with the agent-facing
output (D-012).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from pdf_probe.text import neutralise_controls


class Markdown(str):
    """A string that is already safe, trusted Markdown and must not be escaped again.

    Section builders escape plain ``str`` values; wrapping a value in
    ``Markdown`` is the explicit opt-out, reserved for markup the report
    itself generates.
    """


# Characters that start inline structure anywhere in a line: code spans,
# emphasis, raw HTML and autolinks (`<`), table cells, and GFM strikethrough.
# `!` and `>` are harmless mid-line once links and `<` are neutralised, so
# they are left alone to keep the output compact.
_INLINE_SPECIALS = re.compile(r"[\\`*<|~]")
# Brackets only form structure as `](` (inline link or image), `][` (full or
# collapsed reference link), `]:` (link reference definition), `[^` (GFM
# footnote), or a GFM task-list checkbox at the start of a list item
# (`_TASK_LIST_MARKER`). A bare `[x]` can only link through a definition,
# and none can be written, so citations such as `[10]` stay unescaped:
# papers have hundreds of them.
_LINK_BRACKETS = re.compile(r"\](?=[(\[:])|\[(?=\^)")
# `_` only opens emphasis at a word boundary; inside `snake_case` it is inert.
_UNDERSCORE_AT_BOUNDARY = re.compile(r"(?<![0-9A-Za-z])_|_(?![0-9A-Za-z])")
# Characters that start block structure at the beginning of a line: ATX
# headings, block quotes, bullet lists, thematic breaks and setext underlines.
_LINE_START_MARKERS = frozenset("#>-+=")
_ORDERED_LIST_MARKER = re.compile(r"^(\d{1,9})([.)])(?=\s|$)")
_TASK_LIST_MARKER = re.compile(r"^\[(?=[ xX]\](?:\s|$))")
# In a heading, a run of `#` at the end that follows whitespace is the ATX
# closing sequence and would be dropped. Escaping its first `#` keeps it as
# text; a `#` inside a word (`C#`) is never a closing sequence.
_CLOSING_HASHES = re.compile(r"(^|\s)(#+)$")


def _escape_line(line: str) -> str:
    escaped = _INLINE_SPECIALS.sub(lambda m: "\\" + m.group(0), neutralise_controls(line))
    escaped = _LINK_BRACKETS.sub(lambda m: "\\" + m.group(0), escaped)
    escaped = _UNDERSCORE_AT_BOUNDARY.sub(r"\\_", escaped)
    if escaped[:1] in _LINE_START_MARKERS:
        escaped = "\\" + escaped
    else:
        escaped = _TASK_LIST_MARKER.sub(r"\\[", escaped)
        escaped = _ORDERED_LIST_MARKER.sub(r"\1\\\2", escaped)
    return _CLOSING_HASHES.sub(r"\1\\\2", escaped)


def escape_inline(text: str) -> str:
    """Escape untrusted text for a single-line context, such as a bullet value.

    Whitespace runs, including newlines, collapse to single spaces so the
    text can't end the line it is placed on. The result renders as the
    original (collapsed) text and creates no Markdown structure.
    """
    return _escape_line(" ".join(text.split()))


def escape_block(text: str) -> str:
    """Escape untrusted multi-line text, such as a page of extracted text.

    Line breaks are kept. Leading indentation is dropped, since it carries no
    meaning in extracted text and four spaces would start a code block.
    Every line is escaped so it can't start a heading, list, quote, fence,
    table, HTML block or link reference definition.
    """
    return "\n".join(_escape_line(line.strip()) for line in text.splitlines())


def _as_markdown(text: str) -> str:
    return text if isinstance(text, Markdown) else escape_inline(text)


class MarkdownReport:
    """An in-progress Markdown document, built up section by section."""

    def __init__(self) -> None:
        self._lines: list[str] = []

    @staticmethod
    def code(value: object) -> Markdown:
        """`value` as an inline code span that no backtick inside it can close early."""
        text = neutralise_controls(" ".join(str(value).split()))
        if not text:
            return Markdown("")
        longest_run = max((len(run) for run in re.findall(r"`+", text)), default=0)
        fence = "`" * (longest_run + 1)
        pad = " " if text.startswith("`") or text.endswith("`") else ""
        return Markdown(f"{fence}{pad}{text}{pad}{fence}")

    @staticmethod
    def format_code_block(content: str | None, language: str = "") -> str:
        content = neutralise_controls(content or "")
        fence = "```"
        while fence in content:
            fence += "`"
        if language:
            return f"{fence}{language}\n{content.rstrip()}\n{fence}"
        return f"{fence}\n{content.rstrip()}\n{fence}"

    def title(self, text: str) -> MarkdownReport:
        self._lines.append(f"# {_as_markdown(text)}")
        self._lines.append("")
        return self

    def heading(self, text: str, level: int = 2) -> MarkdownReport:
        self._lines.append(f"{'#' * level} {_as_markdown(text)}")
        self._lines.append("")
        return self

    def paragraph(self, text: str) -> MarkdownReport:
        """Append a paragraph of the report's own prose. Not for PDF-derived text."""
        self._lines.append(text)
        self._lines.append("")
        return self

    def raw(self, text: str) -> MarkdownReport:
        """Append `text` verbatim. The caller guarantees it is already escaped."""
        self._lines.append(text)
        self._lines.append("")
        return self

    def code_block(self, content: str | None, language: str = "") -> MarkdownReport:
        self._lines.append(self.format_code_block(content, language))
        self._lines.append("")
        return self

    def bullets(
        self,
        title: str,
        items: Sequence[tuple[str, str | None]],
        empty_message: str,
        *,
        level: int = 2,
    ) -> MarkdownReport:
        self.heading(title, level=level)
        rendered = [
            f"- {_as_markdown(label)}: {_as_markdown(value)}" for label, value in items if value
        ]
        if rendered:
            self._lines.extend(rendered)
        else:
            self._lines.append(empty_message)
        self._lines.append("")
        return self

    def list_section(
        self,
        title: str,
        items: Iterable[str],
        empty_message: str,
        *,
        level: int = 2,
        intro: str | None = None,
    ) -> MarkdownReport:
        self.heading(title, level=level)
        if intro:
            self.paragraph(intro)
        items = list(items)
        if items:
            self._lines.extend(f"- {_as_markdown(item)}" for item in items)
        else:
            self._lines.append(empty_message)
        self._lines.append("")
        return self

    def render(self) -> str:
        return "\n".join(self._lines).rstrip() + "\n"
