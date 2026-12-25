"""Markdown quality: `python -m bench quality --tool pdf-probe --split dev`.

Scores a converter's Markdown against the layout corpus's answer keys
(`bench/generate/layout.py`). The Markdown is parsed the way a renderer
or an agent's parser would read it (CommonMark with GFM tables), so a
check sees real structure: a heading is a heading only if the parser
says so, and text that created a link or a list is no longer literal
text. The check types are modelled on olmOCR-bench's (present, absent,
order, table), with additions for headings, lists and escaping; this is
our implementation, not theirs.

Every tool runs as a separate process, as in the detection harness, and
writes its Markdown under `bench/.cache/quality/<tool>/<corpus>/`. The
results record only check types, groups, counts and our own check text,
never text a converter produced.
"""

from __future__ import annotations

import datetime as dt
import json
import platform
import subprocess
import sys
import unicodedata
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.token import Token

from bench import CACHE_DIR
from bench.generate.layout import Check, LayoutEntry, load_checks, load_manifest

SCHEMA = 1
QUALITY_CACHE = CACHE_DIR / "quality"
DEFAULT_TIMEOUT = 120.0
CHECK_TYPES = (
    "present",
    "absent",
    "order",
    "heading",
    "not_heading",
    "list_item",
    "table",
    "not_table",
    "literal",
)
_PARSER = MarkdownIt("commonmark").enable(["table", "strikethrough"])
Log = Callable[[str], None]


# ------------------------------------------------------------- parsing


@dataclass(frozen=True)
class Block:
    kind: str
    """`paragraph`, `heading`, `item`, `table`, `code` or `html`."""
    text: str
    level: int | None = None
    ordered: bool | None = None
    rows: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Parsed:
    blocks: tuple[Block, ...]

    @property
    def text(self) -> str:
        """Every block's text in document order, as one string."""
        return " ".join(block.text for block in self.blocks if block.kind != "html")

    def headings(self) -> list[Block]:
        return [block for block in self.blocks if block.kind == "heading"]


def normalise(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).replace(" ", " ").split())


def _inline_text(token: Token) -> str:
    parts: list[str] = []
    for child in token.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
        elif child.type == "image":
            # An image is structure; its alt text isn't the literal source text.
            parts.append("")
    return "".join(parts)


def parse(markdown: str) -> Parsed:
    tokens = _PARSER.parse(markdown)
    blocks: list[Block] = []
    lists: list[bool] = []
    in_item = 0
    table: list[list[str]] | None = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        kind = token.type
        if kind in ("bullet_list_open", "ordered_list_open"):
            lists.append(kind == "ordered_list_open")
        elif kind in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif kind == "list_item_open":
            in_item += 1
        elif kind == "list_item_close":
            in_item -= 1
        elif kind == "heading_open":
            text = _inline_text(tokens[index + 1])
            blocks.append(Block("heading", normalise(text), level=int(token.tag[1:])))
            index += 2
        elif kind == "paragraph_open":
            text = normalise(_inline_text(tokens[index + 1]))
            if in_item:
                blocks.append(Block("item", text, ordered=lists[-1] if lists else None))
            else:
                blocks.append(Block("paragraph", text))
            index += 2
        elif kind == "table_open":
            table = []
        elif kind == "tr_open" and table is not None:
            table.append([])
        elif kind in ("th_open", "td_open") and table is not None:
            table[-1].append(normalise(_inline_text(tokens[index + 1])))
            index += 2
        elif kind == "table_close" and table is not None:
            rows = tuple(tuple(row) for row in table)
            blocks.append(Block("table", " ".join(" ".join(row) for row in rows), rows=rows))
            table = None
        elif kind in ("fence", "code_block"):
            blocks.append(Block("code", normalise(token.content)))
        elif kind == "html_block":
            blocks.append(Block("html", normalise(token.content)))
        index += 1
    return Parsed(tuple(blocks))


# ------------------------------------------------------------ checking


def evaluate(check: Check, parsed: Parsed) -> bool:
    """Whether `parsed` passes `check`."""
    text = normalise(check.text)
    textual = [block for block in parsed.blocks if block.kind not in ("html", "code")]
    if check.type == "present":
        return any(text in block.text for block in textual)
    if check.type == "absent":
        return text not in parsed.text
    if check.type == "order":
        whole = parsed.text
        first, second = whole.find(text), whole.find(normalise(check.other or ""))
        return first != -1 and second != -1 and first < second
    if check.type == "heading":
        return any(block.text == text for block in parsed.headings())
    if check.type == "not_heading":
        present = any(text in block.text for block in textual)
        return present and not any(text in block.text for block in parsed.headings())
    if check.type == "list_item":
        return any(
            block.kind == "item"
            and text in block.text
            and len(block.text) <= len(text) + 8
            and (check.ordered is None or block.ordered == check.ordered)
            for block in parsed.blocks
        )
    if check.type == "table":
        return any(
            block.kind == "table" and _cell(block, check.row or 0, check.col or 0) == text
            for block in parsed.blocks
        )
    if check.type == "not_table":
        present = any(text in block.text for block in textual)
        return present and not any(
            block.kind == "table" and text in block.text for block in parsed.blocks
        )
    if check.type == "literal":
        return any(
            text in block.text for block in parsed.blocks if block.kind in ("paragraph", "item")
        )
    raise ValueError(f"unknown check type {check.type!r}")


def _cell(block: Block, row: int, col: int) -> str | None:
    if row < len(block.rows) and col < len(block.rows[row]):
        return block.rows[row][col]
    return None


def heading_level_matches(check: Check, parsed: Parsed) -> bool | None:
    """For a passing heading check with a level: whether the level agrees."""
    if check.type != "heading" or check.level is None:
        return None
    text = normalise(check.text)
    levels = [block.level for block in parsed.headings() if block.text == text]
    if not levels:
        return None
    return check.level in levels


# ------------------------------------------------------------- scoring


@dataclass
class Tally:
    passed: int = 0
    total: int = 0

    def add(self, ok: bool) -> None:
        self.total += 1
        self.passed += ok

    @property
    def rate(self) -> float | None:
        return self.passed / self.total if self.total else None

    def to_json(self) -> dict[str, object]:
        rate = self.rate
        return {
            "passed": self.passed,
            "total": self.total,
            "rate": round(rate, 4) if rate is not None else None,
        }


@dataclass
class ToolScore:
    tool: str
    version: str | None
    by_type: dict[str, Tally] = field(default_factory=dict)
    by_group: dict[str, Tally] = field(default_factory=dict)
    heading_levels: Tally = field(default_factory=Tally)
    emitted_headings: int = 0
    spurious_headings: int = 0
    documents: list[dict[str, object]] = field(default_factory=list)
    failed_documents: list[str] = field(default_factory=list)

    def add_document(self, doc_id: str, checks: Sequence[Check], parsed: Parsed | None) -> None:
        failed: list[int] = []
        for number, check in enumerate(checks):
            ok = parsed is not None and evaluate(check, parsed)
            self.by_type.setdefault(check.type, Tally()).add(ok)
            if check.group:
                self.by_group.setdefault(check.group, Tally()).add(ok)
            if parsed is not None and ok:
                level = heading_level_matches(check, parsed)
                if level is not None:
                    self.heading_levels.add(level)
            if not ok:
                failed.append(number)
        if parsed is None:
            self.failed_documents.append(doc_id)
        else:
            expected = {normalise(c.text) for c in checks if c.type == "heading"}
            emitted = parsed.headings()
            self.emitted_headings += len(emitted)
            self.spurious_headings += sum(1 for block in emitted if block.text not in expected)
        self.documents.append(
            {"id": doc_id, "checks": len(checks), "failed": failed, "converted": parsed is not None}
        )

    def to_json(self) -> dict[str, object]:
        return {
            "version": self.version,
            "by_type": {name: self.by_type[name].to_json() for name in sorted(self.by_type)},
            "by_group": {name: self.by_group[name].to_json() for name in sorted(self.by_group)},
            "heading_levels": self.heading_levels.to_json(),
            "emitted_headings": self.emitted_headings,
            "spurious_headings": self.spurious_headings,
            "failed_documents": self.failed_documents,
            "documents": self.documents,
        }


# ------------------------------------------------------------- converters


class Converter:
    """A tool that turns a PDF into Markdown, run as a subprocess."""

    name: str

    def available(self) -> bool:
        return self.version() is not None

    def version(self) -> str | None:
        raise NotImplementedError

    def command(self, pdf: Path, out: Path) -> list[str]:
        """The argv converting `pdf`; the Markdown goes to `out` (or stdout)."""
        raise NotImplementedError

    def writes_stdout(self) -> bool:
        return False


class PdfProbeConverter(Converter):
    name = "pdf-probe"

    def __init__(self, python: str = sys.executable) -> None:
        self.python = python

    def version(self) -> str | None:
        from bench.adapters.pdf_probe import PdfProbe

        return PdfProbe(self.python).version()

    def command(self, pdf: Path, out: Path) -> list[str]:
        return [
            self.python,
            "-I",
            "-m",
            "pdf_probe",
            "scan",
            "--quiet",
            "--fail-on",
            "never",
            "-o",
            str(out),
            str(pdf),
        ]


CONVERTERS: dict[str, Callable[[], Converter]] = {"pdf-probe": PdfProbeConverter}


def convert(
    converter: Converter, pdf: Path, out: Path, *, timeout: float = DEFAULT_TIMEOUT
) -> str | None:
    """Run `converter` on `pdf`; return its Markdown, or None if it failed."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    try:
        completed = subprocess.run(
            converter.command(pdf.resolve(), out.resolve()),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if converter.writes_stdout():
        if completed.returncode != 0:
            return None
        out.write_text(completed.stdout, encoding="utf-8")
    if completed.returncode not in (0, 1) or not out.exists():
        return None
    return out.read_text(encoding="utf-8")


def score(
    converter: Converter,
    corpus_dir: Path,
    entries: Sequence[LayoutEntry],
    *,
    corpus: str = "layout",
    jobs: int = 1,
    timeout: float = DEFAULT_TIMEOUT,
) -> ToolScore:
    result = ToolScore(converter.name, converter.version())
    out_dir = QUALITY_CACHE / converter.name / corpus

    def one(entry: LayoutEntry) -> str | None:
        return convert(
            converter, corpus_dir / entry.file, out_dir / f"{entry.id}.md", timeout=timeout
        )

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        outputs = list(pool.map(one, entries))
    for entry, markdown in zip(entries, outputs, strict=True):
        parsed = parse(markdown) if markdown is not None else None
        result.add_document(entry.id, load_checks(corpus_dir, entry), parsed)
    return result


def run(
    tools: Sequence[str],
    corpus_dir: Path,
    *,
    split: str | None,
    corpus: str = "layout",
    jobs: int = 1,
    timeout: float = DEFAULT_TIMEOUT,
    python: str | None = None,
    log: Log = lambda message: print(message, file=sys.stderr),
) -> dict[str, object]:
    """Score `tools` on the corpus. `python` runs pdf-probe from another
    environment (e.g. an older release, for a baseline)."""
    entries = [e for e in load_manifest(corpus_dir) if split is None or e.split == split]
    scores: dict[str, object] = {}
    for name in tools:
        converter = (
            PdfProbeConverter(python) if name == "pdf-probe" and python else CONVERTERS[name]()
        )
        if not converter.available():
            log(f"{name}: not installed, skipped")
            continue
        log(f"{name}: converting {len(entries)} documents")
        scores[name] = score(
            converter, corpus_dir, entries, corpus=corpus, jobs=jobs, timeout=timeout
        ).to_json()
    return {
        "schema": SCHEMA,
        "kind": "quality",
        "created": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "corpus": corpus,
        "split": split,
        "documents": len(entries),
        "recipes": dict(sorted(Counter(entry.recipe for entry in entries).items())),
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "tools": scores,
    }


# ------------------------------------------------------------- reporting


def _rate(tally: dict[str, object] | None) -> str:
    if not tally or not tally.get("total"):
        return "-"
    return f"{tally['passed']}/{tally['total']} ({100 * float(str(tally['rate'])):.1f}%)"


def render(results: dict[str, object]) -> str:
    tools = results["tools"]
    assert isinstance(tools, dict)
    names = list(tools)
    lines = [
        f"# Markdown quality: {results['corpus']}, split {results['split'] or 'all'}",
        "",
        f"{results['documents']} documents; created {results['created']}.",
        "",
        "| Check | " + " | ".join(names) + " |",
        "|---|" + "---|" * len(names),
    ]
    types = sorted({kind for tool in tools.values() for kind in tool["by_type"]})
    for kind in types:
        cells = [_rate(tools[name]["by_type"].get(kind)) for name in names]
        lines.append(f"| {kind} | " + " | ".join(cells) + " |")
    lines.append(
        "| heading level agrees | "
        + " | ".join(_rate(tools[name]["heading_levels"]) for name in names)
        + " |"
    )
    lines.append(
        "| spurious headings | "
        + " | ".join(
            f"{tools[name]['spurious_headings']}/{tools[name]['emitted_headings']}"
            for name in names
        )
        + " |"
    )
    groups = sorted({group for tool in tools.values() for group in tool["by_group"]})
    if groups:
        lines += ["", "| Group | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
        for group in groups:
            cells = [_rate(tools[name]["by_group"].get(group)) for name in names]
            lines.append(f"| {group} | " + " | ".join(cells) + " |")
    lines += ["", "| Tool | Version | Documents not converted |", "|---|---|---|"]
    for name in names:
        failed = tools[name]["failed_documents"]
        lines.append(f"| {name} | {tools[name]['version']} | {len(failed)} |")
    return "\n".join(lines) + "\n"


def write(results: dict[str, object], out_dir: Path, name: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.date.today().isoformat()
    json_path = out_dir / f"{stamp}-{name}.json"
    md_path = out_dir / f"{stamp}-{name}.md"
    json_path.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", "utf-8")
    md_path.write_text(render(results), encoding="utf-8")
    return json_path, md_path
