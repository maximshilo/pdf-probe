"""pdf-probe: find hidden and injected content in PDFs before an AI agent reads them.

`scan()` returns a `ScanResult` (findings, a verdict tier, analysis gaps)
with a versioned JSON form; `inspect()` returns the document model.
"""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _installed_version

from pdf_probe.api import Limits, inspect, scan
from pdf_probe.cli import main
from pdf_probe.detectors import PROFILES
from pdf_probe.model import (
    ContentOptions,
    Document,
    Finding,
    Omission,
    OmissionKind,
    ScanResult,
    Severity,
    Tier,
    Verdict,
)
from pdf_probe.policy import Policy, PolicyError
from pdf_probe.semantic import RulesError

# pyproject.toml is the only place the version is written down.
try:
    __version__ = _installed_version("pdf-probe")
except PackageNotFoundError:  # pragma: no cover - a source tree that was never installed
    __version__ = "0+unknown"

__author__ = "Maxim Shilo"
__email__ = "maximshilo.dev@gmail.com"

__all__ = [
    "PROFILES",
    "ContentOptions",
    "Document",
    "Finding",
    "Limits",
    "Omission",
    "OmissionKind",
    "Policy",
    "PolicyError",
    "RulesError",
    "ScanResult",
    "Severity",
    "Tier",
    "Verdict",
    "__version__",
    "inspect",
    "main",
    "scan",
]
