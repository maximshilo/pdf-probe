"""Logging for the command line.

Only the CLI configures logging, and only with `--verbose`; the library
never touches the host application's logging. pypdf, which warns about
every malformed structure it recovers from, runs in the analysis child,
whose output is discarded.

Log lines can quote PDF content (a file name, a reason from a parser), so
they are made terminal-safe like every other diagnostic: each message stays
on one line, tracebacks keep their line breaks. Logs go to stderr, never
stdout.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, TextIO

from pdf_probe.text import for_terminal, for_terminal_lines

ROOT = "pdf_probe"
_OWNED = "_pdf_probe_owned"


class TerminalSafeFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # logging caches a record's formatted traceback in `exc_text`; another
        # handler may have filled it unsanitised, so always format our own.
        cached, record.exc_text = record.exc_text, None
        try:
            return super().format(record)
        finally:
            record.exc_text = cached

    def formatMessage(self, record: logging.LogRecord) -> str:
        return for_terminal(super().formatMessage(record))

    def formatException(self, ei: Any) -> str:
        return for_terminal_lines(super().formatException(ei))

    def formatStack(self, stack_info: str) -> str:
        return for_terminal_lines(super().formatStack(stack_info))


def configure(level: int = logging.DEBUG, stream: TextIO | None = None) -> None:
    """Send pdf-probe's log records at `level` and above to `stream` (stderr)."""
    logger = logging.getLogger(ROOT)
    logger.handlers[:] = [h for h in logger.handlers if not getattr(h, _OWNED, False)]
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.setFormatter(TerminalSafeFormatter("[%(levelname)s] %(name)s: %(message)s"))
    setattr(handler, _OWNED, True)
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
