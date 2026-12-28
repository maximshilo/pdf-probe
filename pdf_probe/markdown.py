"""Escaping untrusted text so it renders as itself and creates no Markdown structure.

Everything pdf-probe writes from a PDF is untrusted (D-009). If page text
reached the Markdown unescaped, a document could write its own headings,
quotes, lists, links or a fake verdict into what an agent reads. These
functions escape exactly the characters that can start structure, and
replace control characters with U+FFFD, while leaving ordinary text
(citations like `[10]`, `snake_case`, `C#`) as compact as it was.

Bare URLs are a special case. CommonMark doesn't link them, but
GitHub-flavoured renderers autolink them, and an agent's own renderer may
fetch them. `escape_inline_links` puts each one in a code span, which no
renderer links or loads (D-012), and escapes the rest as usual.
"""

from __future__ import annotations

import re

from pdf_probe.text import neutralise_controls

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


def escape_line_start(text: str) -> str:
    """Escape a marker that would start block structure if `text` began a line.

    For escaped text that may end up at a line start after all, such as the
    text right after a tag that a sanitiser might strip."""
    if text[:1] in _LINE_START_MARKERS:
        return "\\" + text
    text = _TASK_LIST_MARKER.sub(r"\\[", text)
    return _ORDERED_LIST_MARKER.sub(r"\1\\\2", text)


# A URL, `mailto:`/`javascript:`/`data:` reference or `www.` host, without
# the punctuation that usually ends a sentence after it. Linear: no nested
# quantifiers. Pipes and backticks end it (they would break a table or the
# code span), and so do the noncharacters that mark hidden passages while
# the content is laid out (`content._Labels`): a URL must never swallow one.
_URL = re.compile(
    r"(?:(?:https?|ftp|file)://|mailto:|javascript:|data:|www\.)"
    r"[^\s<>\"'`|\ufdd0-\ufdef]*[^\s<>\"'`|.,;:!?)\]}\ufdd0-\ufdef]",
    re.IGNORECASE,
)


def escape_inline_links(text: str) -> str:
    """`escape_inline`, with every URL in a code span instead (inert: no
    renderer links, previews or loads it)."""
    text = " ".join(text.split())
    out: list[str] = []
    position = 0
    for match in _URL.finditer(text):
        if match.start() < position:
            continue
        end = match.end()
        url = match.group()
        # A closing parenthesis that balances one inside the URL is part of it.
        while end < len(text) and text[end] == ")" and url.count("(") > url.count(")"):
            url += ")"
            end += 1
        out.append(_escape_line(text[position : match.start()]))
        # A code span shows its text as it is, so controls must go here too.
        out.append(f"`{neutralise_controls(url)}`")
        position = end
    out.append(_escape_line(text[position:]))
    return "".join(out)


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
