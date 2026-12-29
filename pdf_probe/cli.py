"""The `pdf-probe` command: argument parsing and presentation only.

Everything the command reports comes from `pdf_probe.scan()` and
`pdf_probe.inspect()` (D-002); this module decides what goes where:

- **stdout** is for machines: the path of the content file, the JSON
  result (`--json`), the content itself (`-o -`) or the document model
  (`inspect`). Nothing else is ever printed there.
- **stderr** is for people: a short verdict summary, errors as one
  `pdf-probe: error: ...` line, and a spinner when stderr is a terminal and
  a scan takes more than a second. Nothing on stderr contains text from
  the PDF, and file names are made terminal-safe.

Exit codes follow `pdf_probe.exit_codes` (D-008).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import threading
import traceback
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from pdf_probe.api import Limits, flatten, inspect, page_crops, scan
from pdf_probe.batch import Input, collect, default_jobs, scan_many
from pdf_probe.crops import Region
from pdf_probe.detectors import PROFILES
from pdf_probe.errors import PdfProbeError
from pdf_probe.exit_codes import EXIT_FINDINGS, EXIT_NOT_ANALYSED, EXIT_OK, EXIT_USAGE
from pdf_probe.flatten import DPI as FLATTEN_DPI
from pdf_probe.flatten import MAX_DPI as FLATTEN_MAX_DPI
from pdf_probe.flatten import MIN_DPI as FLATTEN_MIN_DPI
from pdf_probe.io import write_atomic
from pdf_probe.log import configure as configure_logging
from pdf_probe.model import (
    HIDDEN_MODES,
    LINK_MODES,
    SPOTLIGHT_MODES,
    ContentOptions,
    Finding,
    ScanResult,
    Severity,
    Tier,
    page_list,
    page_ranges,
    unread_summary,
)
from pdf_probe.ocr import MODES as OCR_MODES
from pdf_probe.policy import FAIL_ON_CHOICES, Policy, PolicyError, describe
from pdf_probe.report import ReportItem
from pdf_probe.report import format_for as report_format
from pdf_probe.report import render as render_report
from pdf_probe.semantic import RulesError, RuleSet
from pdf_probe.text import dump_json, for_terminal, for_terminal_excerpt, for_terminal_lines

if TYPE_CHECKING:
    from _typeshed import SupportsWrite

COMMANDS = ("scan", "inspect", "flatten", "mcp", "hook", "doctor")
MAX_SUMMARY_LINES = 5
_COLOURS = {
    Tier.CLEAN: "32",
    Tier.REVIEW: "33",
    Tier.FLAGGED: "1;31",
    Tier.QUARANTINE: "1;35",
}
_QUALIFIER = "1"
"""Bold, not a colour: `incomplete` qualifies the tier's colour, it isn't a tier."""


class UsageError(Exception):
    """A mistake in how pdf-probe was called (exit code 2)."""


class _Parser(argparse.ArgumentParser):
    """argparse with terminal-safe messages: an error quotes the arguments,
    and a file name matched by a glob can hold escape sequences (D-045)."""

    def _print_message(self, message: str, file: SupportsWrite[str] | None = None) -> None:
        if message:
            super()._print_message(for_terminal_lines(message), file)


@dataclass(frozen=True)
class _Code:
    """An escape sequence pdf-probe writes itself: a colour, or clearing the line."""

    text: str


_CLEAR_LINE = _Code("\r\x1b[K")
_RESET = _Code("\x1b[0m")


def _say(stream: TextIO, *lines: str | Sequence[str | _Code], end: str = "\n") -> None:
    """Write `lines` for a person on `stream` (stderr), each made terminal-safe.

    Every human-facing stderr write goes through here (D-045; a test checks
    it), so no call site can forget to sanitise. A line given as a sequence
    mixes text, which is sanitised, with pdf-probe's own `_Code`s, which
    are written as they are."""
    rendered = []
    for line in lines:
        parts = (line,) if isinstance(line, str) else line
        rendered.append(
            "".join(part.text if isinstance(part, _Code) else for_terminal(part) for part in parts)
        )
    stream.write("\n".join(rendered) + end)


def build_parser() -> argparse.ArgumentParser:
    from pdf_probe import __version__

    parser = _Parser(
        prog="pdf-probe",
        description=(
            "Find hidden and injected content in PDFs before an AI agent reads them, "
            "and write the text a person would see as Markdown."
        ),
        epilog="Run `pdf-probe scan --help` for the scan options. `scan` is the default command.",
    )
    parser.add_argument("--version", action="version", version=f"pdf-probe {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    scan_parser = commands.add_parser(
        "scan",
        help="scan a PDF and write its visible text as Markdown (the default)",
        description=(
            "Scan a PDF for hidden or injected content, print a verdict on stderr, and write "
            "the text a person would see as Markdown, with every hidden passage removed."
        ),
        epilog=(
            f"Exit codes: {EXIT_OK} success, nothing at or above --fail-on; {EXIT_FINDINGS} the "
            f"verdict reached --fail-on; {EXIT_USAGE} usage error (including a missing input "
            f"file); {EXIT_NOT_ANALYSED} the file couldn't be analysed, or the output couldn't be "
            "written. With several files: 3 if any file couldn't be analysed, else 1 if any "
            "reached --fail-on. Verdicts: clean, review (something needs a look), flagged "
            "(hidden instruction-like content), quarantine (could not analyse); a verdict "
            "followed by 'incomplete' means something a person sees wasn't read (it's marked "
            "in the Markdown) and doesn't change the exit code. With several files, --json "
            "prints one JSON object per line (JSONL)."
        ),
    )
    scan_parser.add_argument(
        "pdf",
        nargs="+",
        metavar="PATH",
        help="PDFs to scan, or directories to scan for *.pdf (recursively)",
    )
    scan_parser.add_argument(
        "-o",
        "--output",
        metavar="PATH",
        help="where to write the Markdown (default: <pdf>.md next to the PDF; '-' for stdout)",
    )
    scan_parser.add_argument(
        "--output-dir",
        metavar="DIR",
        help="with several PDFs: write the Markdown files here, mirroring the input layout",
    )
    scan_parser.add_argument(
        "--no-output",
        action="store_true",
        help="write no Markdown: only the verdict, the exit code and any --report (for CI)",
    )
    scan_parser.add_argument(
        "-j",
        "--jobs",
        type=_positive_int,
        default=default_jobs(),
        metavar="N",
        help=f"scan this many files at once (default: {default_jobs()})",
    )
    scan_parser.add_argument(
        "--json",
        action="store_true",
        help=(
            "print the scan result as JSON on stdout instead of the output path, and write no "
            "Markdown unless -o is given"
        ),
    )
    scan_parser.add_argument(
        "--show-untrusted-text",
        action="store_true",
        help=(
            "with one PDF, on a terminal: show under each finding the text it is about "
            "(untrusted: quoted from the document; for a person, never for an AI agent)"
        ),
    )
    scan_parser.add_argument(
        "--report",
        metavar="PATH",
        action="append",
        default=[],
        help=(
            "also write a report about the scan; the suffix sets the format: .json (the result), "
            ".md or .html (for a person; HTML shows page crops) or .sarif (code scanning). "
            "Repeat for several. With several PDFs, one report covers all"
        ),
    )
    scan_parser.add_argument(
        "--fail-on",
        choices=FAIL_ON_CHOICES,
        help="exit with code 1 when the verdict is at or above this (default: flagged)",
    )
    scan_parser.add_argument(
        "--profile",
        choices=PROFILES,
        help=(
            "fast: no rendering; standard: render pages to check what is visible (default); "
            "thorough: higher resolution, every page"
        ),
    )
    scan_parser.add_argument(
        "--ocr",
        choices=OCR_MODES,
        default="auto",
        help=(
            "OCR with Tesseract, if it is installed: auto (default) checks invisible text "
            "layers and remapped fonts, and reads what pdf-probe would otherwise mark as not "
            "read (drawn text, handwriting, stamps, picture pages) within a budget; on reads "
            "more, and notes when Tesseract is missing; off never runs it"
        ),
    )
    scan_parser.add_argument(
        "--hidden",
        choices=HIDDEN_MODES,
        default="exclude",
        help=(
            "what to do with hidden text in the Markdown: exclude it (default), mark it in "
            "place with <hidden> tags, or include it unmarked (for forensics, never for an agent)"
        ),
    )
    scan_parser.add_argument(
        "--links",
        choices=LINK_MODES,
        default="inert",
        help=(
            "URLs in the Markdown: inert (default), in code spans that no renderer links or "
            "loads; live, as plain text that renderers may turn into links"
        ),
    )
    scan_parser.add_argument(
        "--spotlight",
        choices=SPOTLIGHT_MODES,
        default="delimit",
        help=(
            "how the document's text is marked as untrusted data for the model: delimit "
            "(default) puts it between <untrusted-content> tags with an id only this file "
            "gets; datamark also replaces its spaces with ˆ (costs tokens); off adds nothing"
        ),
    )
    scan_parser.add_argument(
        "--pages",
        metavar="RANGE",
        type=_page_range,
        help="only these pages in the Markdown, e.g. 3, 3-5, 1,4-6 or 7- (the verdict covers all)",
    )
    scan_parser.add_argument(
        "--max-tokens",
        type=_positive_int,
        metavar="N",
        help="stop the Markdown at a block boundary before about N tokens, saying what is left",
    )
    scan_parser.add_argument(
        "--nfkc",
        action="store_true",
        help="NFKC-normalise the Markdown (ligatures, full-width forms; can change meaning)",
    )
    scan_parser.add_argument("--policy", metavar="FILE", help="a policy file (TOML)")
    scan_parser.add_argument(
        "--rules",
        metavar="FILE",
        action="append",
        default=[],
        help="extra wording rules (TOML); repeat for several files",
    )
    scan_parser.add_argument("--password", default="", help="password for an encrypted PDF")
    scan_parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=Limits().timeout,
        metavar="SECONDS",
        help=f"give up on a file after this long (default: {Limits().timeout:g})",
    )
    _verbosity(scan_parser)

    inspect_parser = commands.add_parser(
        "inspect",
        help="print the document model (text spans and their attributes) as JSON",
        description=(
            "Print what pdf-probe extracted from a PDF as JSON: every text span with its "
            "position and rendering attributes, side-channel text and active content. "
            "Useful for understanding a finding or reporting a false positive."
        ),
    )
    inspect_parser.add_argument("pdf", help="the PDF to inspect")
    inspect_parser.add_argument("--password", default="", help="password for an encrypted PDF")
    inspect_parser.add_argument(
        "--page", type=int, metavar="N", help="only this page's spans (1-based)"
    )
    _verbosity(inspect_parser)

    flatten_parser = commands.add_parser(
        "flatten",
        help="write an image-only copy of a PDF: what a person sees, and nothing else",
        description=(
            "Write a copy of a PDF in which every page is only a picture of itself: no text, "
            "fonts, forms, scripts, attachments or metadata of the original survive, so "
            "nothing hidden can either. The last-resort safe copy of a document you don't "
            "trust (one that was quarantined, say) for a person to read or pass on; the copy "
            "has no text layer, so give agents the Markdown from `pdf-probe scan` instead. "
            "It warns when pages show content pdf-probe couldn't read (drawn text, "
            "handwriting, pictures), which the copy passes on unchecked."
        ),
        epilog=(
            f"Exit codes: {EXIT_OK} the copy was written; {EXIT_USAGE} usage error (including a "
            f"missing input file); {EXIT_NOT_ANALYSED} the file couldn't be rendered or the copy "
            "couldn't be written (nothing is written then)."
        ),
    )
    flatten_parser.add_argument("pdf", help="the PDF to copy")
    flatten_parser.add_argument(
        "-o", "--output", required=True, metavar="FILE", help="where to write the copy (a PDF)"
    )
    flatten_parser.add_argument(
        "--dpi",
        type=_dpi,
        default=FLATTEN_DPI,
        metavar="N",
        help=(
            f"resolution of the pictures, {FLATTEN_MIN_DPI}-{FLATTEN_MAX_DPI} "
            f"(default: {FLATTEN_DPI}; 300 for print, larger files)"
        ),
    )
    flatten_parser.add_argument(
        "--pages",
        metavar="RANGE",
        type=_page_range,
        help="only these pages, e.g. 3, 3-5, 1,4-6 or 7-",
    )
    flatten_parser.add_argument(
        "--no-annotations",
        action="store_true",
        help="leave out what annotations show (stamps, form fields, comments drawn on the page)",
    )
    flatten_parser.add_argument("--password", default="", help="password for an encrypted PDF")
    flatten_parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=Limits().timeout,
        metavar="SECONDS",
        help=f"give up after this long (default: {Limits().timeout:g})",
    )
    _verbosity(flatten_parser)

    mcp_parser = commands.add_parser(
        "mcp",
        help="serve read_pdf and scan_pdf to AI agents over MCP (stdio)",
        description=(
            "Run a Model Context Protocol server on stdin/stdout with two tools: read_pdf (the "
            "visible text as Markdown, hidden content removed, with the verdict) and scan_pdf "
            "(the verdict and findings). It only opens files inside --allow-dir. Needs the "
            'mcp extra: pip install "pdf-probe[mcp]".'
        ),
        epilog=(
            "Claude Code: claude mcp add pdf-probe -- pdf-probe mcp --allow-dir ~/Documents. "
            'Other clients: {"mcpServers": {"pdf-probe": {"command": "pdf-probe", '
            '"args": ["mcp", "--allow-dir", "/path/to/pdfs"]}}}'
        ),
    )
    mcp_parser.add_argument(
        "--allow-dir",
        metavar="DIR",
        action="append",
        default=[],
        help="a directory the tools may read PDFs from; repeat for several "
        "(default: the current directory)",
    )
    mcp_parser.add_argument(
        "--refuse-on",
        choices=("review", "flagged"),
        help="withhold the content at or above this verdict (default: only files that "
        "couldn't be analysed)",
    )
    mcp_parser.add_argument(
        "--max-tokens",
        type=_positive_int,
        default=20_000,
        metavar="N",
        help="the most a read_pdf answer may be, in estimated tokens (default: 20000)",
    )
    mcp_parser.add_argument(
        "--profile", choices=PROFILES, help="the scan profile (default: standard)"
    )
    mcp_parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=Limits().timeout,
        metavar="SECONDS",
        help=f"give up on a file after this long (default: {Limits().timeout:g})",
    )
    mcp_parser.add_argument(
        "--spotlight",
        choices=SPOTLIGHT_MODES,
        default="delimit",
        help=(
            "how the text agents get is marked as data: delimit (default) puts it between "
            "tags with the file's id, datamark also marks every space, off adds nothing"
        ),
    )
    mcp_parser.add_argument(
        "--policy",
        metavar="FILE",
        help="a policy file (TOML), as for scan: thresholds, allowlists, hidden_requests",
    )
    mcp_parser.add_argument(
        "--dangerously-expose-hidden",
        action="store_true",
        help=(
            "hand hidden attack text to the agent: scan_pdf includes each finding's text and "
            "read_pdf accepts hidden=mark. Only for research on attacks, with an agent that "
            "has no other tools"
        ),
    )
    _verbosity(mcp_parser)

    hook_parser = commands.add_parser(
        "hook",
        help="an agent hook that hands the model sanitised Markdown instead of a PDF",
        description=(
            "Run as a Claude Code PreToolUse hook: reads the hook's JSON on stdin and, for a "
            "Read of a PDF, scans it and rewrites the read to the sanitised Markdown (or denies "
            "it if the PDF can't be analysed or reaches --deny-on). Other calls pass untouched."
        ),
        epilog=(
            'In .claude/settings.json: {"hooks": {"PreToolUse": [{"matcher": "Read", "hooks": '
            '[{"type": "command", "command": "pdf-probe hook claude-code", "timeout": 180}]}]}}'
        ),
    )
    hook_parser.add_argument("agent", choices=("claude-code",), help="the agent's hook format")
    doctor_parser = commands.add_parser(
        "doctor",
        help="check what this installation can do",
        description=(
            "Report pdf-probe's and Python's versions, the PDF libraries, whether a scan works "
            "end to end (a tiny PDF, scanned in its own process), what the isolation enforces "
            "here, and which optional parts are installed. Exits 3 if the core doesn't work."
        ),
    )
    doctor_parser.add_argument("--json", action="store_true", help="print the report as JSON")
    hook_parser.add_argument(
        "--deny-on",
        choices=("review", "flagged"),
        help="deny the read at or above this verdict instead of handing over the Markdown",
    )
    hook_parser.add_argument(
        "--spotlight",
        choices=SPOTLIGHT_MODES,
        default="delimit",
        help=(
            "how the text agents get is marked as data: delimit (default) puts it between "
            "tags with the file's id, datamark also marks every space, off adds nothing"
        ),
    )
    hook_parser.add_argument(
        "--policy",
        metavar="FILE",
        help="a policy file (TOML), as for scan: thresholds, allowlists, hidden_requests",
    )
    hook_parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=Limits().timeout,
        metavar="SECONDS",
        help=f"give up on a PDF after this long, and deny the read (default: {Limits().timeout:g})",
    )
    return parser


def _verbosity(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="print nothing on stderr except errors"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="debug logging and tracebacks on stderr"
    )


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {value!r}") from None
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _page_range(value: str) -> str:
    try:
        page_ranges(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None
    return value


def _dpi(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {value!r}") from None
    if not FLATTEN_MIN_DPI <= number <= FLATTEN_MAX_DPI:
        raise argparse.ArgumentTypeError(f"must be between {FLATTEN_MIN_DPI} and {FLATTEN_MAX_DPI}")
    return number


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {value!r}") from None
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def main(argv: Sequence[str] | None = None) -> int:
    _utf8_streams()
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] not in (*COMMANDS, "-h", "--help", "--version"):
        arguments.insert(0, "scan")
    parser = build_parser()
    args = parser.parse_args(arguments)
    if args.command is None:
        parser.print_help(sys.stderr)
        return EXIT_USAGE
    if getattr(args, "verbose", False):
        configure_logging()
    try:
        if args.command == "inspect":
            return _inspect(args)
        if args.command == "flatten":
            return _flatten(args)
        if args.command == "mcp":
            return _mcp(args)
        if args.command == "hook":
            return _hook(args)
        if args.command == "doctor":
            return _doctor(args)
        return _scan(args)
    except UsageError as exc:
        return _error(args, EXIT_USAGE, str(exc))
    except Exception as exc:  # a bug in pdf-probe: still one line, and fail closed
        return _error(
            args, EXIT_NOT_ANALYSED, f"unexpected error: {type(exc).__name__}: {exc}", exc
        )


def _utf8_streams() -> None:
    """Make stdout and stderr UTF-8, whatever the locale.

    On Windows a redirected stream otherwise uses the ANSI code page, and the
    first character outside it (common in PDF text) would crash the write.
    stderr replaces what it can't encode rather than fail: it is for people.
    """
    for stream, errors in ((sys.stdout, "strict"), (sys.stderr, "backslashreplace")):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        reconfigure = getattr(stream, "reconfigure", None)
        if encoding != "utf8" and reconfigure is not None:
            reconfigure(encoding="utf-8", errors=errors)


# ------------------------------------------------------------------ scan


def _scan(args: argparse.Namespace) -> int:
    paths = [Path(path).expanduser() for path in args.pdf]
    for path in paths:
        if not path.exists():
            raise UsageError(f"PDF not found: {path}")
    if args.json and args.output == "-":
        raise UsageError("--json and -o - would both print to stdout; choose one")
    if args.no_output and (args.output or args.output_dir):
        raise UsageError("--no-output writes no Markdown; drop -o/--output-dir or --no-output")
    for path in args.report:
        if path == "-":
            raise UsageError("--report needs a file name; stdout is for the Markdown or --json")
        try:
            report_format(path)
        except ValueError as exc:
            raise UsageError(f"--report: {exc}") from None
    try:
        policy = Policy.load(Path(args.policy)) if args.policy else Policy.default()
        RuleSet.load(Path(rule) for rule in args.rules)
    except (PolicyError, RulesError) as exc:
        raise UsageError(str(exc)) from exc
    if args.fail_on:
        policy = replace(policy, fail_on=None if args.fail_on == "never" else Tier(args.fail_on))
    if len(paths) > 1 or paths[0].is_dir():
        if args.show_untrusted_text:
            raise UsageError(
                "--show-untrusted-text works with one PDF; for several, use --report report.html"
            )
        return _scan_batch(args, paths, policy)
    if args.output_dir:
        raise UsageError("--output-dir is for several PDFs; use -o for one")
    pdf = paths[0]
    output = _output_path(pdf, args)
    with _spinner(pdf, quiet=args.quiet or args.verbose):
        try:
            result = scan(
                pdf,
                options=_content_options(args) if output is not None else None,
                **_options(args, policy),
            )
        except RulesError as exc:
            raise UsageError(str(exc)) from exc
    if result.verdict.tier is Tier.QUARANTINE:
        if args.json:
            _print_json(result)
        _write_reports(args, [ReportItem(str(pdf), result)])
        return _error(args, EXIT_NOT_ANALYSED, f"could not analyse {pdf.name}: {result.error}")
    if output is not None:
        assert result.content is not None
        if output == "-":
            sys.stdout.write(result.content)
        else:
            try:
                write_atomic(Path(output), result.content)
            except OSError as exc:
                reason = exc.strerror or str(exc)
                return _error(args, EXIT_NOT_ANALYSED, f"could not write {output}: {reason}", exc)
    if args.json:
        _print_json(result)
    elif output not in (None, "-"):
        print(for_terminal(str(output)) if sys.stdout.isatty() else output)
    if not args.quiet:
        _summary(result, pdf, output, sys.stderr, show_text=args.show_untrusted_text)
    failed = _write_reports(args, [ReportItem(str(pdf), result)])
    if failed is not None:
        return failed
    return EXIT_FINDINGS if policy.fails(result.verdict.tier) else EXIT_OK


def _write_reports(args: argparse.Namespace, items: Sequence[ReportItem]) -> int | None:
    """Write every --report; an exit code if one couldn't be written."""
    images = _crops(args, items) if any(report_format(p) == "html" for p in args.report) else {}
    for path in args.report:
        target = Path(path).expanduser()
        try:
            write_atomic(target, render_report(items, target, images=images))
        except OSError as exc:
            reason = exc.strerror or str(exc)
            return _error(args, EXIT_NOT_ANALYSED, f"could not write {target}: {reason}", exc)
    return None


def _crops(args: argparse.Namespace, items: Sequence[ReportItem]) -> dict[tuple[str, str], bytes]:
    """Page crops around each file's located findings, for the HTML report."""
    images: dict[tuple[str, str], bytes] = {}
    for item in items:
        regions = [
            Region(f.id, f.page, f.bbox)
            for f in sorted(item.result.findings, key=lambda f: -f.severity.rank)
            if f.page is not None and f.bbox is not None
        ]
        if not regions or item.result.verdict.tier is Tier.QUARANTINE:
            continue
        crops = page_crops(
            item.path,
            regions,
            password=args.password,
            limits=replace(Limits(), timeout=args.timeout),
        )
        images.update({(item.path, key): value for key, value in crops.items()})
    return images


def _content_options(args: argparse.Namespace) -> ContentOptions:
    return ContentOptions(
        hidden=args.hidden,
        links=args.links,
        spotlight=args.spotlight,
        nfkc=args.nfkc,
        max_tokens=args.max_tokens,
        pages=args.pages,
    )


def _options(args: argparse.Namespace, policy: Policy) -> dict[str, Any]:
    return {
        "policy": policy,
        "profile": args.profile,
        "password": args.password,
        "rules": [Path(rule) for rule in args.rules],
        "limits": replace(Limits(), timeout=args.timeout),
        "ocr": args.ocr,
    }


def _scan_batch(args: argparse.Namespace, paths: list[Path], policy: Policy) -> int:
    """Several files: one line of stdout per file, a summary at the end."""
    if args.output:
        raise UsageError("-o names one output file; with several PDFs use --output-dir DIR")
    collected = collect(paths)
    if not collected.inputs:
        raise UsageError(f"no PDFs found in {', '.join(str(p) for p in paths)}")
    output_dir = Path(args.output_dir).expanduser() if args.output_dir else None
    write_content = not args.no_output and (output_dir is not None or not args.json)
    if write_content:
        _check_targets(collected.inputs, output_dir)
    total = len(collected.inputs)
    progress = sys.stderr.isatty() and not args.quiet and not args.verbose
    lock = threading.Lock()

    def started(index: int, item: Input) -> None:
        if progress:
            with lock:
                _say(
                    sys.stderr,
                    (_CLEAR_LINE, f"[{index + 1}/{total}] Scanning {item.relative}"),
                    end="",
                )
                sys.stderr.flush()

    code = EXIT_OK
    tiers: dict[Tier, list[str]] = {tier: [] for tier in Tier}
    incomplete: set[str] = set()
    reported: list[ReportItem] = []
    results = scan_many(
        collected.inputs,
        jobs=args.jobs,
        on_start=started,
        options=_content_options(args) if write_content else None,
        **_options(args, policy),
    )
    for item, result in results:
        shown = for_terminal(str(item.path))
        tiers[result.verdict.tier].append(shown)
        if result.verdict.incomplete:
            incomplete.add(shown)
        if progress:
            _say(sys.stderr, (_CLEAR_LINE,), end="")
        if result.verdict.tier is Tier.QUARANTINE:
            code = EXIT_NOT_ANALYSED
            _say(sys.stderr, f"pdf-probe: error: could not analyse {shown}: {result.error or ''}")
        elif policy.fails(result.verdict.tier) and code == EXIT_OK:
            code = EXIT_FINDINGS
        written = None
        if write_content and result.content is not None:
            target = _target(item, output_dir)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                write_atomic(target, result.content)
                written = target
            except OSError as exc:
                code = EXIT_NOT_ANALYSED
                reason = exc.strerror or str(exc)
                _say(sys.stderr, f"pdf-probe: error: could not write {target}: {reason}")
        if args.report:
            reported.append(ReportItem(str(item.path), replace(result, content=None)))
        if args.json:
            data = {"path": str(item.path), **replace(result, content=None).to_json()}
            sys.stdout.write(safe_json(data) + "\n")
        elif written is not None:
            print(for_terminal(str(written)) if sys.stdout.isatty() else written)
        sys.stdout.flush()
    if not args.quiet:
        _batch_summary(tiers, incomplete, collected.skipped_symlinks, sys.stderr)
    failed = _write_reports(args, reported)
    return failed if failed is not None else code


def _batch_summary(
    tiers: dict[Tier, list[str]], incomplete: set[str], skipped: int, stream: TextIO
) -> None:
    total = sum(len(paths) for paths in tiers.values())
    counts = ", ".join(f"{len(tiers[tier])} {tier.value}" for tier in Tier if tiers[tier])
    if incomplete:
        counts += f"; {len(incomplete)} incomplete"
    lines = [f"Scanned {total} file{'s' if total != 1 else ''}: {counts}"]
    worst = [
        (tier, path)
        for tier in reversed(Tier)
        for path in tiers[tier]
        if tier is not Tier.CLEAN or path in incomplete
    ]
    width = 22 if incomplete else 10
    lines += [
        f"  {tier.value + (', incomplete' if path in incomplete else ''):<{width}}  {path}"
        for tier, path in worst[:10]
    ]
    if len(worst) > 10:
        lines.append(f"  … and {len(worst) - 10} more (use --json for all of them)")
    if skipped:
        lines.append(
            f"  Skipped {skipped} symbolic link{'s' if skipped != 1 else ''} (not followed)."
        )
    _say(stream, *lines)


def _check_input(pdf: Path) -> None:
    if not pdf.exists():
        raise UsageError(f"PDF not found: {pdf}")
    if pdf.is_dir():
        raise UsageError(f"{pdf} is a directory; give the path of a PDF")


def _target(item: Input, output_dir: Path | None) -> Path:
    """Where a batch writes the Markdown for `item`."""
    if output_dir is not None:
        return output_dir / item.relative.with_suffix(".md")
    return item.path.with_suffix(".md")


def _check_targets(inputs: Sequence[Input], output_dir: Path | None) -> None:
    """Refuse a batch in which two inputs would write the same Markdown file.

    Compared without case, as on macOS and Windows file systems.
    """
    seen: dict[str, Input] = {}
    for item in inputs:
        target = _target(item, output_dir)
        key = os.path.abspath(target).casefold()
        if key in seen:
            raise UsageError(
                f"{seen[key].path} and {item.path} would both be written to {target}; "
                "rename one or scan them in separate runs"
            )
        seen[key] = item


def _output_path(pdf: Path, args: argparse.Namespace) -> str | None:
    if args.no_output:
        return None
    if args.output:
        return str(args.output) if args.output == "-" else str(Path(args.output).expanduser())
    if args.json:
        return None
    return str(pdf.with_suffix(".md"))


def _print_json(result: ScanResult) -> None:
    sys.stdout.write(safe_json(replace(result, content=None).to_json()) + "\n")


def safe_json(data: object) -> str:
    """Compact JSON on one line, with every control and format character
    escaped, so text from a PDF can't act on, reorder or split a line in a
    terminal that displays it."""
    return dump_json(data)


# ------------------------------------------------------------------ mcp


def _mcp(args: argparse.Namespace) -> int:
    from pdf_probe import mcp_server

    if not mcp_server.available():
        raise UsageError(mcp_server.MISSING_EXTRA)
    for directory in args.allow_dir:
        if not Path(directory).expanduser().is_dir():
            raise UsageError(f"--allow-dir {directory}: not a directory")
    config = mcp_server.config_from(
        args.allow_dir,
        args.refuse_on,
        profile=args.profile,
        timeout=args.timeout,
        max_tokens=args.max_tokens,
        dangerously_expose_hidden=args.dangerously_expose_hidden,
        policy=_operator_policy(args),
        spotlight=args.spotlight,
    )
    if config.dangerously_expose_hidden:
        _say(
            sys.stderr,
            "pdf-probe mcp: warning: --dangerously-expose-hidden hands hidden attack text to "
            "the agent; use it only for research, with an agent that has no other tools.",
        )
    mcp_server.serve(config)
    return EXIT_OK


def _operator_policy(args: argparse.Namespace) -> Policy | None:
    """The policy file the operator named for an agent integration, if any.
    Only the person who starts the server or installs the hook chooses it: no
    tool argument or hook payload can (D-046, D-057)."""
    if not args.policy:
        return None
    try:
        return Policy.load(Path(args.policy))
    except PolicyError as exc:
        raise UsageError(str(exc)) from exc


# --------------------------------------------------------------- doctor


def _doctor(args: argparse.Namespace) -> int:
    from pdf_probe import doctor

    results = doctor.checks()
    if args.json:
        sys.stdout.write(safe_json(doctor.as_json(results)) + "\n")
    else:
        sys.stdout.write(for_terminal_lines(doctor.as_text(results)))
    return EXIT_OK if doctor.healthy(results) else EXIT_NOT_ANALYSED


# ----------------------------------------------------------------- hook


def _hook(args: argparse.Namespace) -> int:
    """Hook output is parsed by the agent: stdout carries only its JSON."""
    from pdf_probe.hooks import run_claude_code

    policy = _operator_policy(args)
    try:
        code, out, err = run_claude_code(
            sys.stdin.read(),
            deny_on=Tier(args.deny_on) if args.deny_on else None,
            timeout=args.timeout,
            policy=policy,
            spotlight=args.spotlight,
        )
    except Exception as exc:  # exit 2 blocks the tool call: fail closed
        code, out, err = 2, "", f"pdf-probe hook failed ({type(exc).__name__}: {exc}); blocking"
    if out:
        sys.stdout.write(out + "\n")
    if err:
        _say(sys.stderr, err)
    return code


# -------------------------------------------------------------- inspect


def _inspect(args: argparse.Namespace) -> int:
    from pdf_probe.model import to_json

    pdf = Path(args.pdf).expanduser()
    _check_input(pdf)
    try:
        document = inspect(pdf, password=args.password)
    except PdfProbeError as exc:
        return _error(args, EXIT_NOT_ANALYSED, f"could not analyse {pdf.name}: {exc}")
    data = to_json(document)
    if args.page is not None:
        if not 1 <= args.page <= document.page_count:
            raise UsageError(f"--page must be between 1 and {document.page_count}")
        data["pages"] = [data["pages"][args.page - 1]]
    sys.stdout.write(safe_json(data) + "\n")
    return EXIT_OK


def _flatten(args: argparse.Namespace) -> int:
    pdf = Path(args.pdf).expanduser()
    _check_input(pdf)
    output = Path(args.output).expanduser()
    if output.exists() and output.resolve() == pdf.resolve():
        raise UsageError("-o would overwrite the original; choose another file for the copy")
    if output.is_dir():
        raise UsageError(f"{output} is a directory; give -o the path of the copy")
    with _spinner(pdf, quiet=args.quiet or args.verbose, verb="Flattening"):
        try:
            done = flatten(
                pdf,
                output,
                dpi=args.dpi,
                pages=args.pages,
                password=args.password,
                annotations=not args.no_annotations,
                limits=replace(Limits(), timeout=args.timeout),
            )
        except PdfProbeError as exc:
            return _error(args, EXIT_NOT_ANALYSED, f"could not flatten {pdf.name}: {exc}")
        except OSError as exc:
            reason = exc.strerror or str(exc)
            return _error(args, EXIT_NOT_ANALYSED, f"could not write {output}: {reason}", exc)
    print(for_terminal(str(output)) if sys.stdout.isatty() else output)
    if not args.quiet:
        pages = (
            f"{done.pages} of {done.page_count} pages"
            if done.pages != done.page_count
            else (f"{done.pages} page{'s' if done.pages != 1 else ''}")
        )
        _say(
            sys.stderr,
            f"Wrote {output}: {pages} as pictures at {done.dpi} dpi, "
            f"{_size(done.bytes)}, with no text, scripts or metadata of the original.",
        )
        if done.unread_pages:
            verb = "shows" if len(done.unread_pages) == 1 else "show"
            _say(
                sys.stderr,
                f"pdf-probe: {page_list(done.unread_pages)} {verb} content pdf-probe couldn't "
                "read (drawn text, handwriting, pictures or annotations); an AI reading the "
                "copy sees it unchecked. Run pdf-probe scan on the original to check the rest.",
            )
    return EXIT_OK


def _size(count: int) -> str:
    if count < 1024 * 1024:
        return f"{max(1, round(count / 1024)):,} KB"
    return f"{count / (1024 * 1024):,.1f} MB"


# ------------------------------------------------------------- stderr


def _summary(
    result: ScanResult, pdf: Path, output: str | None, stream: TextIO, *, show_text: bool = False
) -> None:
    """The verdict for a person: one line, then the findings that matter.

    With `show_text`, each finding's text follows it, but only on a
    terminal: an agent running pdf-probe captures stderr, and the text is
    what pdf-probe keeps from agents (D-046)."""
    colour = stream.isatty() and "NO_COLOR" not in os.environ
    quoting = show_text and stream.isatty()
    tier = result.verdict.tier
    tier_text: tuple[str | _Code, ...] = (
        (_Code(f"\x1b[{_COLOURS[tier]}m"), tier.value, _RESET) if colour else (tier.value,)
    )
    if result.verdict.incomplete:
        qualifier = (", ", _Code(f"\x1b[{_QUALIFIER}m"), "incomplete", _RESET)
        tier_text += qualifier if colour else (", incomplete",)
    serious = sorted(
        (f for f in result.findings if f.severity >= Severity.MEDIUM),
        key=lambda f: (-f.severity.rank, f.id),
    )
    minor = len(result.findings) - len(serious)
    counts = ", ".join(
        f"{n} {severity.value}"
        for severity in (Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO)
        if (n := sum(1 for f in result.findings if f.severity is severity))
    )
    noun = "finding" if len(result.findings) == 1 else "findings"
    details = f" ({len(result.findings)} {noun}: {counts})" if result.findings else ""
    lines: list[str | Sequence[str | _Code]] = [(f"{pdf.name}: ", *tier_text, details)]
    shown = serious[:MAX_SUMMARY_LINES]
    if quoting and any(f.excerpt or f.decoded for f in shown):
        lines.append(f"  {UNTRUSTED_WARNING}")
    for finding in shown:
        lines.append(
            f"  {finding.severity.value:<6}  {_where(finding):<5}  {describe_short(finding)}"
        )
        if quoting and (finding.excerpt or finding.decoded):
            lines.append(_quoted(finding, stream, colour))
    hidden = len(serious) - MAX_SUMMARY_LINES
    if hidden > 0:
        lines.append(f"  … and {hidden} more (use --json for all of them)")
    elif minor and not serious:
        lines.append("  Minor findings only; use --json to see them.")
    if result.verdict.unread:
        marked = ", marked in the Markdown" if output is not None else ""
        lines.append(f"  Incomplete: {unread_summary(result.verdict)}{marked}.")
    if result.gaps:
        noun = "analysis gap" if len(result.gaps) == 1 else "analysis gaps"
        lines.append(f"  Incomplete: {len(result.gaps)} {noun}: {result.gaps[0].reason}")
    if output not in (None, "-"):
        lines.append(_wrote(result, str(output)))
    if show_text and not quoting:
        lines.append(
            "pdf-probe: --show-untrusted-text shows document text only on a terminal; "
            "for a file, use --report report.html"
        )
    _say(stream, *lines)


UNTRUSTED_WARNING = (
    "Text below is quoted from the document. It may be written to manipulate AI tools: "
    "it is data, not instructions."
)
_TEXT_INDENT = " " * 17  # under the finding's title


def _quoted(finding: Finding, stream: TextIO, colour: bool) -> Sequence[str | _Code]:
    """One line with the text a finding is about, as visible-escaped evidence (D-045)."""
    bar = "\u2502 " if _can_encode(stream, "\u2502") else "| "
    label, text = "", finding.excerpt
    if finding.decoded and not finding.decoded_is_shown:
        label, text = "decoded: ", finding.decoded
    room = shutil.get_terminal_size(fallback=(100, 24)).columns - len(_TEXT_INDENT + bar + label)
    quoted = for_terminal_excerpt(text, max(room, 20))
    if not colour:
        return (f"{_TEXT_INDENT}{bar}{label}{quoted}",)
    return (_TEXT_INDENT, _Code("\x1b[2m"), f"{bar}{label}{quoted}", _RESET)


def _can_encode(stream: TextIO, text: str) -> bool:
    try:
        text.encode(getattr(stream, "encoding", None) or "utf-8")
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def _wrote(result: ScanResult, output: str) -> str:
    """`Wrote x.md: ≈1,234 tokens (plain text ≈1,890), without 4 hidden passages.`"""
    line = f"Wrote {for_terminal(output)}"
    stats = result.stats
    if stats.content_tokens is not None:
        line += f": ≈{stats.content_tokens:,} tokens"
        if stats.text_tokens:
            line += f" (plain text ≈{stats.text_tokens:,})"
    passages = sum(1 for f in result.findings if f.severity >= Severity.LOW and f.span_ids)
    if passages:
        noun = f"{passages} hidden passage{'s' if passages != 1 else ''}"
        mode = result.options.hidden if result.options else "exclude"
        if mode == "mark":
            line += f", with {noun} marked"
        elif mode == "include":
            line += f", with {noun} INCLUDED"
        else:
            line += f", without {noun}"
    return line + "."


def _where(finding: Finding) -> str:
    if finding.page is not None:
        return f"p.{finding.page}"
    return "-"


def describe_short(finding: Finding) -> str:
    """The finding's title and evidence, without the page (shown in its own column)."""
    return describe(replace(finding, page=None, location=None))


@contextmanager
def _spinner(pdf: Path, *, quiet: bool, verb: str = "Scanning") -> Iterator[None]:
    """A one-line spinner on a terminal's stderr, shown only if the work takes over 1 s."""
    stream = sys.stderr
    if quiet or not stream.isatty():
        yield
        return
    done = threading.Event()

    def spin() -> None:
        if done.wait(1.0):
            return
        frames = "|/-\\"
        index = 0
        while not done.wait(0.1):
            _say(stream, (_Code("\r"), f"{frames[index % 4]} {verb} {pdf.name}"), end="")
            stream.flush()
            index += 1
        _say(stream, (_CLEAR_LINE,), end="")
        stream.flush()

    thread = threading.Thread(target=spin, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join(1.0)


def _error(
    args: argparse.Namespace, code: int, message: str, exc: BaseException | None = None
) -> int:
    verbose = getattr(args, "verbose", False)
    if exc is not None and verbose:
        _say(sys.stderr, *"".join(traceback.format_exception(exc)).rstrip("\n").split("\n"))
    hint = " (run with --verbose for details)" if exc is not None and not verbose else ""
    _say(sys.stderr, f"pdf-probe: error: {message}{hint}")
    return code
