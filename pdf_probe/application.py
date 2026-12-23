"""Wires configuration, execution context, and the pipeline together."""

from __future__ import annotations

import sys
import traceback
from collections.abc import Sequence
from pathlib import Path

from pdf_probe.cli import parse_args
from pdf_probe.config import Config
from pdf_probe.context import ExecutionContext
from pdf_probe.errors import PdfProbeError, StageExecutionError
from pdf_probe.exit_codes import EXIT_NOT_ANALYSED, EXIT_OK, EXIT_USAGE
from pdf_probe.pipeline.data import PipelineData
from pdf_probe.pipeline.pipeline import Pipeline
from pdf_probe.text import for_terminal, for_terminal_lines


class Application:
    """Drives one pdf-probe run: validate input, run the pipeline, write output."""

    def __init__(self, config: Config, context: ExecutionContext | None = None) -> None:
        self._config = config
        self._context = context or ExecutionContext.create(config)

    def render_report(self) -> str:
        """Run the pipeline and return the rendered report, without writing it."""
        data = PipelineData()
        Pipeline.build(self._context).execute(data)
        return data.report.render()

    def run(self) -> int:
        """Validate the input, render the report, and write it to disk.

        Mirrors the CLI's contract exactly (exit codes per D-008): on
        success, prints only the output path to stdout and returns
        `EXIT_OK`. Otherwise prints a one-line diagnostic to stderr, writes
        no output file, and returns `EXIT_USAGE` for a missing or non-file
        input or `EXIT_NOT_ANALYSED` when the file couldn't be analysed or
        the report couldn't be written (fail closed, D-007). The traceback is
        shown only with `--verbose`.
        """
        pdf_path = self._config.pdf_path
        if not pdf_path.exists():
            return self._fail(EXIT_USAGE, f"PDF not found: {pdf_path}")
        if not pdf_path.is_file():
            return self._fail(EXIT_USAGE, f"not a file: {pdf_path}")

        try:
            report_text = self.render_report()
        except Exception as exc:
            return self._fail(
                EXIT_NOT_ANALYSED, f"could not analyse {pdf_path.name}: {_describe(exc)}", exc
            )

        output_path = self._config.output_path
        try:
            self._context.artifacts.save_report(report_text, output_path)
        except OSError as exc:
            return self._fail(
                EXIT_NOT_ANALYSED,
                f"could not write the report to {output_path}: {exc.strerror or exc}",
                exc,
            )
        # stdout carries the exact path for scripts; only a person's terminal
        # gets the sanitised form (the default output name comes from the PDF's).
        print(for_terminal(str(output_path)) if sys.stdout.isatty() else output_path)
        return EXIT_OK

    def _fail(self, code: int, message: str, exc: BaseException | None = None) -> int:
        if exc is not None and self._config.verbose:
            sys.stderr.write(for_terminal_lines("".join(traceback.format_exception(exc))))
        # A traceback only helps when something unexpected happened; pdf-probe's
        # own errors (a wrong password, say) already say what to do.
        explained = isinstance(exc, PdfProbeError) and exc.cause is None
        needs_hint = exc is not None and not explained and not self._config.verbose
        hint = " (run with --verbose for details)" if needs_hint else ""
        print(f"pdf-probe: error: {for_terminal(message)}{hint}", file=sys.stderr)
        return code


def _describe(exc: BaseException) -> str:
    """`exc` as a short, single-line reason.

    pdf-probe's own errors carry a message written for the user. Anything
    else (including an unexpected exception wrapped by the pipeline) is
    shown with its type, which is what makes it recognisable.
    """
    if isinstance(exc, StageExecutionError) and exc.cause is not None:
        exc = exc.cause
    message = " ".join(str(exc).split())
    if isinstance(exc, PdfProbeError):
        return message or type(exc).__name__
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


def build_report(pdf_path: Path, output_path: Path, password: str, full: bool) -> str:
    """Render a report for `pdf_path` without writing it to disk.

    A stable entry point for callers that want the rendered Markdown
    directly, without going through the CLI.
    """
    config = Config(pdf_path=pdf_path, output_path=output_path, password=password, full=full)
    return Application(config).render_report()


def main(argv: Sequence[str] | None = None) -> int:
    config = parse_args(argv)
    return Application(config).run()
