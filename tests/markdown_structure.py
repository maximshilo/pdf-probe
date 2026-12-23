"""Parse rendered reports with a CommonMark parser to inspect their real structure.

String matching can't prove that PDF text didn't create a heading or a link;
only parsing the report the way a renderer (or an agent's Markdown parser)
would can. Tables and strikethrough are enabled because GitHub renders them.
"""

from __future__ import annotations

from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.token import Token

_PARSER = MarkdownIt("commonmark").enable(["table", "strikethrough"])

# Token types the slim report never emits itself. Seeing one means some text
# turned into structure.
FORBIDDEN_TOKENS = frozenset(
    {
        "link_open",
        "image",
        "html_block",
        "html_inline",
        "table_open",
        "blockquote_open",
        "fence",
        "code_block",
        "hr",
        "ordered_list_open",
        "em_open",
        "strong_open",
        "s_open",
    }
)


@dataclass(frozen=True)
class ReportStructure:
    headings: list[tuple[str, str]]
    bullets: dict[str, list[str]]
    block_skeleton: list[tuple[str, str, int]]
    token_types: set[str]

    def bullet_labels(self, *, skip: frozenset[str] = frozenset()) -> list[str]:
        """The `Label` of every `- Label: value` bullet, outside the `skip` sections."""
        return [
            item.split(":", 1)[0]
            for section, items in self.bullets.items()
            if section not in skip
            for item in items
        ]


def parse(markdown: str) -> list[Token]:
    return _PARSER.parse(markdown)


def plain_text(inline: Token) -> str:
    """What a reader sees for an inline token: text and code, with breaks as newlines."""
    parts = []
    for child in inline.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append("\n")
    return "".join(parts)


def structure(markdown: str) -> ReportStructure:
    tokens = parse(markdown)
    headings = [
        (token.tag, plain_text(tokens[index + 1]))
        for index, token in enumerate(tokens)
        if token.type == "heading_open"
    ]
    bullets: dict[str, list[str]] = {}
    section = ""
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            section = plain_text(tokens[index + 1])
        elif token.type == "list_item_open" and token.level == 1:
            bullets.setdefault(section, []).append(plain_text(tokens[index + 2]))
    token_types = {token.type for token in tokens}
    for token in tokens:
        token_types.update(child.type for child in token.children or [])
    skeleton = [(token.type, token.tag, token.level) for token in tokens if token.type != "inline"]
    return ReportStructure(headings, bullets, skeleton, token_types)
