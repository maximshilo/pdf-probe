"""pdf-probe's benchmark harness (D-011).

Generates labelled attack PDFs, fetches pinned benign and public corpora,
runs pdf-probe and competing tools on them, and reports per-technique
recall, document-level false-positive rate, and latency.

The harness lives in the repository but is not part of the distributed
package. It treats pdf-probe like any other tool under test: it runs the
public command-line entry point and never imports pdf-probe's internals.
"""

from __future__ import annotations

from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
CORPORA_DIR = BENCH_DIR / "corpora"
RESULTS_DIR = BENCH_DIR / "results"
# Generated and downloaded PDFs, and the competitors' virtualenvs. Untrusted
# and git-ignored; see bench/README.md.
CACHE_DIR = BENCH_DIR / ".cache"
