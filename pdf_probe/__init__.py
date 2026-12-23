"""pdf-probe: Extract PDF metadata and text with Markdown reports."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _installed_version

from pdf_probe.application import Application, build_report, main
from pdf_probe.config import Config

# pyproject.toml is the only place the version is written down.
try:
    __version__ = _installed_version("pdf-probe")
except PackageNotFoundError:  # pragma: no cover - a source tree that was never installed
    __version__ = "0+unknown"

__author__ = "Maxim Shilo"
__email__ = "maximshilo.dev@gmail.com"

__all__ = ["Application", "Config", "build_report", "main", "__version__"]
