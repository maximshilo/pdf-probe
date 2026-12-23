"""Unified logging used by the application and the pipeline.

``Logger`` is a thin, injectable wrapper around the standard library's
``logging`` module rather than a from-scratch implementation: components
depend on an explicit ``Logger`` instance (constructor-injected), while the
actual formatting/level/stream handling is centrally configured once via
``Logger.configure()``.
"""

from __future__ import annotations

import logging
import sys
from enum import Enum
from typing import TextIO

from pdf_probe.text import for_terminal

_ROOT_NAME = "pdf_probe"
# pypdf logs a warning for every malformed structure it recovers from. Those
# are useful when investigating a file (--verbose) but noise otherwise, and
# without a handler Python would print them to stderr unformatted.
_PYPDF_LOGGER = "pypdf"


class _TerminalSafeFormatter(logging.Formatter):
    """Log lines can quote PDF content (pypdf warnings, tool errors), so they're
    made terminal-safe like every other diagnostic."""

    def format(self, record: logging.LogRecord) -> str:
        return for_terminal(super().format(record))


class LogLevel(Enum):
    """Verbosity levels supported by :class:`Logger`."""

    DEBUG = logging.DEBUG
    INFO = logging.INFO
    WARNING = logging.WARNING
    ERROR = logging.ERROR


class Logger:
    """A named logger bound to the shared ``pdf_probe`` logging configuration."""

    def __init__(self, name: str) -> None:
        self._logger = logging.getLogger(name)

    @classmethod
    def configure(cls, level: LogLevel = LogLevel.INFO, stream: TextIO | None = None) -> None:
        """Configure the shared handler/formatter/level once for the whole run.

        Verbose output must never touch stdout: pdf-probe's CLI contract is
        that stdout carries only the final report path on success. `stream`
        resolves `sys.stderr` at call time rather than as a default-argument
        value, so it still targets the current stream when that's been
        swapped out (e.g. by pytest's `capsys`).
        """
        handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
        handler.setFormatter(_TerminalSafeFormatter("[%(levelname)s] %(name)s: %(message)s"))
        quiet_level = level.value if level == LogLevel.DEBUG else logging.ERROR
        for name, logger_level in ((_ROOT_NAME, level.value), (_PYPDF_LOGGER, quiet_level)):
            logger = logging.getLogger(name)
            logger.handlers.clear()
            logger.addHandler(handler)
            logger.setLevel(logger_level)
            logger.propagate = False

    @classmethod
    def get(cls, name: str) -> Logger:
        """Return a `Logger` for `name`, nested under the shared root."""
        return cls(f"{_ROOT_NAME}.{name}")

    def debug(self, message: str, *args: object) -> None:
        self._logger.debug(message, *args)

    def info(self, message: str, *args: object) -> None:
        self._logger.info(message, *args)

    def warning(self, message: str, *args: object) -> None:
        self._logger.warning(message, *args)

    def error(self, message: str, *args: object) -> None:
        self._logger.error(message, *args)
