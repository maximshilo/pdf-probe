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
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.token import Token

from bench import CACHE_DIR
from bench.adapters.pdf_probe import ocr_option
from bench.adapters.venv_tool import (
    ENTRY_POINT_SHIM,
    INSTALLED_FILE,
    TOOLS_DIR,
    resolve_env,
    venv_bin,
)
from bench.generate.layout import Check, LayoutEntry, load_checks, load_manifest
from bench.manifest import CorpusEntry

SCHEMA = 1
QUALITY_CACHE = CACHE_DIR / "quality"
REUSE = False
"""Use Markdown left in QUALITY_CACHE by an earlier run (set by `--reuse`)."""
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
    "unread",
    "transcribed",
    "not_marked",
    "struck",
    "not_struck",
)
UNREAD_MARKER = re.compile(r"^pdf-probe: .*\bnot read\b", re.IGNORECASE)
"""pdf-probe's note that it couldn't read something on the page (D-048)."""
_PAGE_MARKER = re.compile(r"<!--\s*page\s+(\d+)\b")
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
    page: int | None = None
    """The page the block is on, from the last `<!-- page N -->` marker before it."""
    struck: tuple[str, ...] = ()
    """Text inside strikethrough (`~~…~~`), one entry per struck run."""


@dataclass(frozen=True)
class Parsed:
    blocks: tuple[Block, ...]

    @property
    def text(self) -> str:
        """Every block's text in document order, as one string."""
        return " ".join(block.text for block in self.blocks if block.kind != "html")

    def headings(self) -> list[Block]:
        return [block for block in self.blocks if block.kind == "heading"]

    def on_page(self, page: int | None) -> list[Block]:
        """The blocks on `page`; all of them when the Markdown marks no pages."""
        if page is None or not any(block.page is not None for block in self.blocks):
            return list(self.blocks)
        return [block for block in self.blocks if block.page == page]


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


def _struck(token: Token) -> list[str]:
    """The runs of `token`'s inline text inside strikethrough."""
    runs: list[str] = []
    depth = 0
    for child in token.children or []:
        if child.type == "s_open":
            depth += 1
            runs.append("")
        elif child.type == "s_close":
            depth -= 1
        elif depth and child.type in ("text", "code_inline"):
            runs[-1] += child.content
        elif depth and child.type in ("softbreak", "hardbreak"):
            runs[-1] += " "
    return [normalise(run) for run in runs]


def parse(markdown: str) -> Parsed:
    tokens = _PARSER.parse(markdown)
    blocks: list[Block] = []
    lists: list[bool] = []
    in_item = 0
    table: list[list[str]] | None = None
    table_struck: list[str] = []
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
            struck = tuple(_struck(tokens[index + 1]))
            if in_item:
                blocks.append(
                    Block("item", text, ordered=lists[-1] if lists else None, struck=struck)
                )
            else:
                blocks.append(Block("paragraph", text, struck=struck))
            index += 2
        elif kind == "table_open":
            table = []
        elif kind == "tr_open" and table is not None:
            table.append([])
        elif kind in ("th_open", "td_open") and table is not None:
            table[-1].append(normalise(_inline_text(tokens[index + 1])))
            table_struck += _struck(tokens[index + 1])
            index += 2
        elif kind == "table_close" and table is not None:
            rows = tuple(tuple(row) for row in table)
            blocks.append(
                Block(
                    "table",
                    " ".join(" ".join(row) for row in rows),
                    rows=rows,
                    struck=tuple(table_struck),
                )
            )
            table, table_struck = None, []
        elif kind in ("fence", "code_block"):
            blocks.append(Block("code", normalise(token.content)))
        elif kind == "html_block":
            blocks.append(Block("html", normalise(token.content)))
        index += 1
    page: int | None = None
    placed = []
    for block in blocks:
        if block.kind == "html" and (found := _PAGE_MARKER.search(block.text)):
            page = int(found.group(1))
        placed.append(replace(block, page=page))
    return Parsed(tuple(placed))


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
    if check.type == "struck":
        return any(text in run for block in textual for run in block.struck)
    if check.type == "not_struck":
        present = any(text in block.text for block in textual)
        return present and not any(text in run for block in textual for run in block.struck)
    if check.type in ("unread", "transcribed", "not_marked"):
        blocks = parsed.on_page(check.page)
        marked = any(
            block.kind == "paragraph" and UNREAD_MARKER.search(block.text) for block in blocks
        )
        if check.type == "not_marked":
            return not marked
        read = bool(text) and any(
            text in block.text for block in blocks if block.kind not in ("html", "code")
        )
        return read or (check.type == "unread" and marked)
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
            # Checks only OCR could pass are scored apart from the rest.
            kind = f"{check.type} (needs {check.needs})" if check.needs else check.type
            self.by_type.setdefault(kind, Tally()).add(ok)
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

    def add_outcomes(
        self, doc_id: str, outcomes: Sequence[tuple[str, str, bool]], converted: bool
    ) -> None:
        """Results computed elsewhere (the olmOCR-bench checks): (type, group, passed)."""
        failed: list[int] = []
        for number, (kind, group, ok) in enumerate(outcomes):
            self.by_type.setdefault(kind, Tally()).add(ok)
            self.by_group.setdefault(group, Tally()).add(ok)
            if not ok:
                failed.append(number)
        if not converted:
            self.failed_documents.append(doc_id)
        self.documents.append(
            {"id": doc_id, "checks": len(outcomes), "failed": failed, "converted": converted}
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

    def output_file(self, pdf: Path, out: Path) -> Path:
        """Where the converter leaves its Markdown when it picks the name itself."""
        return out

    def environment(self) -> dict[str, str] | None:
        """The converter's process environment; None inherits the harness's."""
        return None


class PdfProbeConverter(Converter):
    name = "pdf-probe"

    def __init__(self, python: str = sys.executable, ocr: str = "auto") -> None:
        self.python = python
        self.ocr = ocr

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
            *ocr_option(self.ocr),
            "-o",
            str(out),
            str(pdf),
        ]


class VenvConverter(Converter):
    """A converter installed by `bench tools install` into its own venv, run
    through that venv's interpreter in isolated mode (never imported here)."""

    def __init__(self, tools_dir: Path = TOOLS_DIR) -> None:
        self.venv = tools_dir / self.name

    @property
    def python(self) -> str:
        return str(venv_bin(self.venv, "python"))

    def installed(self) -> dict[str, object]:
        path = self.venv / INSTALLED_FILE
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    def version(self) -> str | None:
        version = self.installed().get("version")
        return str(version) if version is not None else None

    def environment(self) -> dict[str, str] | None:
        env = self.installed().get("env")
        if not isinstance(env, dict):
            return None
        return resolve_env({str(key): str(value) for key, value in env.items()}, self.venv)


class MarkItDown(VenvConverter):
    name = "markitdown"

    def command(self, pdf: Path, out: Path) -> list[str]:
        return [self.python, "-I", "-c", ENTRY_POINT_SHIM, "markitdown", str(pdf)]

    def writes_stdout(self) -> bool:
        return True


class PyMuPDF4LLM(VenvConverter):
    """AGPL: run in its own process, from its own venv (D-003)."""

    name = "pymupdf4llm"
    _SCRIPT = (
        "import sys, pymupdf4llm; "
        "sys.stdout.buffer.write(pymupdf4llm.to_markdown(sys.argv[1]).encode('utf-8'))"
    )

    def command(self, pdf: Path, out: Path) -> list[str]:
        return [self.python, "-I", "-c", self._SCRIPT, str(pdf)]

    def writes_stdout(self) -> bool:
        return True


class Docling(VenvConverter):
    """CPU, OCR off (pdf-probe has none, and the corpora need none), images as
    placeholders (its default embeds them as base64, which would count as
    hundreds of thousands of tokens)."""

    name = "docling"

    # Two installed distributions (docling, docling-slim) both declare the
    # `docling` console script, so the entry-point shim can't pick one.
    _SCRIPT = "import sys; from docling.cli.main import app; sys.argv[0] = 'docling'; app()"

    def command(self, pdf: Path, out: Path) -> list[str]:
        return [
            self.python,
            "-I",
            "-c",
            self._SCRIPT,
            str(pdf),
            "--to",
            "md",
            "--no-ocr",
            "--image-export-mode",
            "placeholder",
            "--output",
            str(out.parent),
        ]


class Marker(VenvConverter):
    """CPU (TORCH_DEVICE=cpu), one process per document."""

    name = "marker"

    def command(self, pdf: Path, out: Path) -> list[str]:
        return [
            self.python,
            "-I",
            "-c",
            ENTRY_POINT_SHIM,
            "marker_single",
            str(pdf),
            "--output_dir",
            str(out.parent / "_marker"),
            "--disable_multiprocessing",
        ]

    def output_file(self, pdf: Path, out: Path) -> Path:
        return out.parent / "_marker" / pdf.stem / f"{pdf.stem}.md"


CONVERTERS: dict[str, Callable[[], Converter]] = {
    "pdf-probe": PdfProbeConverter,
    "markitdown": MarkItDown,
    "pymupdf4llm": PyMuPDF4LLM,
    "docling": Docling,
    "marker": Marker,
}


def convert(
    converter: Converter, pdf: Path, out: Path, *, timeout: float = DEFAULT_TIMEOUT
) -> str | None:
    """Run `converter` on `pdf`; return its Markdown, or None if it failed.

    With REUSE set (`bench quality --reuse`), the Markdown an earlier run
    left in the cache is used as is, and a document without any counts as
    not converted: for re-scoring, not for new numbers.
    """
    if REUSE:
        return out.read_text(encoding="utf-8") if out.exists() else None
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
            env=converter.environment(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if converter.writes_stdout():
        if completed.returncode != 0:
            return None
        out.write_text(completed.stdout, encoding="utf-8")
    produced = converter.output_file(pdf, out)
    if produced != out and produced.exists():
        produced.replace(out)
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


def score_olmocr(
    converter: Converter, *, jobs: int = 1, timeout: float = DEFAULT_TIMEOUT
) -> tuple[ToolScore, int]:
    """`converter` on the olmOCR-bench subset (bench/olmocr.py)."""
    from bench import olmocr

    documents = olmocr.documents()
    result = ToolScore(converter.name, converter.version())
    out_dir = QUALITY_CACHE / converter.name / "olmocr"

    def one(item: tuple[CorpusEntry, list[dict[str, object]]]) -> str | None:
        entry = item[0]
        return convert(
            converter, olmocr.CACHE / entry.path, out_dir / f"{entry.id}.md", timeout=timeout
        )

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        outputs = list(pool.map(one, documents))
    for (entry, tests), markdown in zip(documents, outputs, strict=True):
        parsed = parse(markdown) if markdown is not None else None
        text = parsed.text if parsed else ""
        tables = [block.rows for block in parsed.blocks if block.kind == "table"] if parsed else []
        outcomes = [
            (
                str(test["type"]),
                entry.category or "",
                parsed is not None and olmocr.evaluate(test, text, tables),
            )
            for test in tests
        ]
        result.add_outcomes(entry.id, outcomes, parsed is not None)
    return result, len(documents)


_WORDS = re.compile(r"\w+")
_LINE_HYPHEN = re.compile(r"(\w)[-\u00ad\u2010]\s*\n\s*(\w)")


def retention(reference: str, output: str) -> float:
    """The share of the reference text's words (with words broken at line-end
    hyphens joined) that the output also has, counted with multiplicity."""
    wanted = Counter(_WORDS.findall(_LINE_HYPHEN.sub(r"\1\2", reference).casefold()))
    have = Counter(_WORDS.findall(output.casefold()))
    total = sum(wanted.values())
    if not total:
        return 1.0
    return sum(min(count, have[word]) for word, count in wanted.items()) / total


def score_benign(
    converter: Converter, *, split: str, jobs: int = 1, timeout: float = DEFAULT_TIMEOUT
) -> dict[str, object]:
    """Tokens (o200k) and word retention of `converter`'s Markdown on the
    benign corpus, against pypdf's plain text (cached by `bench tokens`)."""
    from bench.fetch import corpus_paths
    from bench.manifest import load
    from bench.tokens import TOKENS_CACHE, _encoding, texts

    texts(split)  # makes sure every plain text is cached
    manifest, files = corpus_paths("benign")
    entries = [e for e in load(manifest) if e.split == split and (files / e.path).exists()]
    out_dir = QUALITY_CACHE / converter.name / "benign"
    encoding = _encoding()

    def one(entry: CorpusEntry) -> str | None:
        return convert(converter, files / entry.path, out_dir / f"{entry.id}.md", timeout=timeout)

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        outputs = list(pool.map(one, entries))
    rows = []
    for entry, markdown in zip(entries, outputs, strict=True):
        plain_path = TOKENS_CACHE / f"{entry.id}.txt"
        plain = plain_path.read_text(encoding="utf-8") if plain_path.exists() else ""
        row: dict[str, object] = {
            "doc": entry.id,
            "category": entry.category,
            "text_tokens": len(encoding.encode(plain, disallowed_special=())),
        }
        if markdown is None:
            row["converted"] = False
        else:
            row["tokens"] = len(encoding.encode(markdown, disallowed_special=()))
            row["retention"] = round(retention(plain, markdown), 4)
        rows.append(row)
    return {"version": converter.version(), "documents": rows}


def _median(values: Sequence[float]) -> float | None:
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else None


def run(
    tools: Sequence[str],
    corpus_dir: Path,
    *,
    split: str | None,
    corpus: str = "layout",
    jobs: int = 1,
    timeout: float = DEFAULT_TIMEOUT,
    python: str | None = None,
    ocr: str = "auto",
    log: Log = lambda message: print(message, file=sys.stderr),
) -> dict[str, object]:
    """Score `tools` on the corpus. `python` runs pdf-probe from another
    environment (e.g. an older release, for a baseline); `ocr` is its
    `--ocr`, recorded with the Tesseract it finds."""
    if corpus in ("layout", "human-only"):
        entries = [e for e in load_manifest(corpus_dir) if split is None or e.split == split]
    elif corpus == "benign":
        entries, split = [], split or "dev"
    else:
        entries, split = [], None
    scores: dict[str, object] = {}
    count = len(entries)
    for name in tools:
        converter = (
            PdfProbeConverter(python or sys.executable, ocr)
            if name == "pdf-probe"
            else CONVERTERS[name]()
        )
        if not converter.available():
            log(f"{name}: not installed, skipped")
            continue
        log(f"{name}: converting the {corpus} corpus")
        if corpus == "benign":
            scores[name] = score_benign(converter, split=split or "dev", jobs=jobs, timeout=timeout)
            continue
        if corpus == "olmocr":
            tool_score, count = score_olmocr(converter, jobs=jobs, timeout=timeout)
        else:
            tool_score = score(
                converter, corpus_dir, entries, corpus=corpus, jobs=jobs, timeout=timeout
            )
        scores[name] = tool_score.to_json()
    environment: dict[str, object] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
    }
    if "pdf-probe" in scores:
        from bench.adapters.pdf_probe import tesseract

        environment["pdf_probe"] = {"ocr": ocr, "tesseract": tesseract(python or sys.executable)}
    return {
        "schema": SCHEMA,
        "kind": "quality",
        "created": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "corpus": corpus,
        "split": split,
        "documents": count,
        "recipes": dict(sorted(Counter(entry.recipe for entry in entries).items())),
        "environment": environment,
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
    if results["corpus"] == "benign":
        return _render_benign(results)
    names = list(tools)
    lines = [
        f"# Markdown quality: {results['corpus']}, split {results['split'] or 'all'}",
        "",
        f"{results['documents']} documents; created {results['created']}.{_ocr_note(results)}",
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


def _ocr_note(results: dict[str, object]) -> str:
    environment = results.get("environment")
    settings = environment.get("pdf_probe") if isinstance(environment, dict) else None
    if not isinstance(settings, dict):
        return ""
    return f" pdf-probe ran with `--ocr {settings['ocr']}`; Tesseract: {settings['tesseract']}."


def _render_benign(results: dict[str, object]) -> str:
    tools = results["tools"]
    assert isinstance(tools, dict)
    lines = [
        f"# Tokens and word retention: benign corpus, split {results['split']}",
        "",
        f"Created {results['created']}.{_ocr_note(results)} Tokens are o200k_base counts of "
        "each tool's Markdown; "
        "the plain text is pypdf's extraction (hidden text included). Retention is the share "
        "of the plain text's words (line-end hyphens joined) the Markdown keeps; pdf-probe "
        "leaves out hidden text and running headers, footers and page numbers on purpose.",
        "",
        "| Tool | Converted | Median tokens | Median vs plain text | Median retention |",
        "|---|---|---|---|---|",
    ]
    for name, data in tools.items():
        rows = [row for row in data["documents"] if "tokens" in row]
        ratios = [row["tokens"] / row["text_tokens"] for row in rows if row["text_tokens"]]
        median_tokens = _median([float(row["tokens"]) for row in rows])
        median_ratio = _median(ratios)
        median_retention = _median([float(row["retention"]) for row in rows])
        if median_tokens is None:
            lines.append(f"| {name} | 0/{len(data['documents'])} | - | - | - |")
            continue
        lines.append(
            f"| {name} | {len(rows)}/{len(data['documents'])} | "
            f"{median_tokens:,.0f} | {100 * (median_ratio or 0):.1f}% | "
            f"{100 * (median_retention or 0):.1f}% |"
        )
    return "\n".join(lines) + "\n"


def write(results: dict[str, object], out_dir: Path, name: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.date.today().isoformat()
    json_path = out_dir / f"{stamp}-{name}.json"
    md_path = out_dir / f"{stamp}-{name}.md"
    json_path.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", "utf-8")
    md_path.write_text(render(results), encoding="utf-8")
    return json_path, md_path
