"""Token counts: `python -m bench tokens [--fit]`.

pdf-probe estimates tokens without a tokenizer (D-029, `pdf_probe/tokens.py`).
This command measures the estimate against OpenAI's `o200k_base` encoding
(`tiktoken`, in the `bench` extra) on the benchmark's ordinary documents:
for each one, pdf-probe's content Markdown and the document's plain text
as pypdf extracts it (from `pdf-probe inspect`). With `--fit` it also
fits the estimator's weights, to paste into `pdf_probe/tokens.py`.

Texts are cached under `bench/.cache/tokens/`; results hold counts only.
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from bench import CACHE_DIR
from bench.fetch import corpus_paths
from bench.manifest import load

TOKENS_CACHE = CACHE_DIR / "tokens"
TOLERANCE = 0.10


@dataclass(frozen=True)
class Sample:
    doc: str
    kind: str
    """`content` or `text`."""
    text: str


def texts(split: str, timeout: float = 120.0) -> list[Sample]:
    """The content and plain text of every benign document in `split`."""
    manifest, files = corpus_paths("benign")
    samples: list[Sample] = []
    TOKENS_CACHE.mkdir(parents=True, exist_ok=True)
    for entry in load(manifest):
        if entry.split != split:
            continue
        pdf = files / entry.path
        if not pdf.exists():
            continue
        content = TOKENS_CACHE / f"{entry.id}.md"
        plain = TOKENS_CACHE / f"{entry.id}.txt"
        if not content.exists():
            subprocess.run(
                [sys.executable, "-I", "-m", "pdf_probe", "scan", "-q", "--fail-on", "never"]
                + ["-o", str(content), str(pdf)],
                check=False,
                timeout=timeout,
                capture_output=True,
            )
        if not plain.exists():
            completed = subprocess.run(
                [sys.executable, "-I", "-m", "pdf_probe", "inspect", str(pdf)],
                check=False,
                timeout=timeout,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if completed.returncode == 0:
                model = json.loads(completed.stdout)
                plain.write_text(
                    "\n".join(page["pypdf_text"] for page in model["pages"]), encoding="utf-8"
                )
        for kind, path in (("content", content), ("text", plain)):
            if path.exists():
                samples.append(Sample(entry.id, kind, path.read_text(encoding="utf-8")))
    return samples


def _encoding():  # type: ignore[no-untyped-def]
    import tiktoken

    return tiktoken.get_encoding("o200k_base")


def measure(samples: Sequence[Sample]) -> dict[str, object]:
    from pdf_probe.tokens import estimate

    encoding = _encoding()
    rows = []
    for sample in samples:
        real = len(encoding.encode(sample.text, disallowed_special=()))
        if real == 0:
            continue
        guess = estimate(sample.text)
        rows.append(
            {
                "doc": sample.doc,
                "kind": sample.kind,
                "o200k": real,
                "estimate": guess,
                "error": round((guess - real) / real, 4),
            }
        )
    within = sum(1 for row in rows if abs(float(str(row["error"]))) <= TOLERANCE)
    return {
        "kind": "tokens",
        "created": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tolerance": TOLERANCE,
        "texts": len(rows),
        "within_tolerance": within,
        "rows": rows,
    }


# Scripts the ordinary documents barely use can't be fitted from them; their
# weights are set from o200k's behaviour on sample text instead (about 0.7
# tokens per CJK character, and one per three letters of other scripts).
FIXED = {"cjk": 0.7, "other_letters": 0.33}


def fit(samples: Sequence[Sample]) -> dict[str, float]:
    """Weights minimising the relative error of the estimate (least squares),
    with the weights in FIXED held."""
    from pdf_probe.tokens import features

    encoding = _encoding()
    names: list[str] = []
    matrix: list[list[float]] = []
    targets: list[float] = []
    for sample in samples:
        real = len(encoding.encode(sample.text, disallowed_special=()))
        if real == 0:
            continue
        counts = features(sample.text)
        names = [name for name in counts if name not in FIXED]
        fixed = sum(FIXED[name] * counts[name] for name in FIXED)
        matrix.append([counts[name] / real for name in names])
        targets.append(1.0 - fixed / real)
    size = len(names)
    normal = [[sum(row[i] * row[j] for row in matrix) for j in range(size)] for i in range(size)]
    right = [
        sum(row[i] * target for row, target in zip(matrix, targets, strict=True))
        for i in range(size)
    ]
    for i in range(size):  # a little ridge keeps unused features at zero instead of exploding
        normal[i][i] += 1e-6
    weights = _solve(normal, right)
    fitted = {name: round(weight, 3) for name, weight in zip(names, weights, strict=True)}
    return {**fitted, **FIXED}


def _solve(matrix: list[list[float]], right: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting."""
    size = len(right)
    rows = [row[:] + [value] for row, value in zip(matrix, right, strict=True)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda r: abs(rows[r][column]))
        rows[column], rows[pivot] = rows[pivot], rows[column]
        lead = rows[column][column] or 1e-12
        for r in range(size):
            if r != column:
                factor = rows[r][column] / lead
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[column], strict=True)]
    return [rows[i][size] / (rows[i][i] or 1e-12) for i in range(size)]


def render(results: dict[str, object]) -> str:
    rows = results["rows"]
    assert isinstance(rows, list)
    lines = [
        "# Token estimate vs o200k_base",
        "",
        f"{results['within_tolerance']}/{results['texts']} texts within "
        f"±{100 * float(str(results['tolerance'])):.0f}%; created {results['created']}.",
        "",
        "| Kind | Texts | Within ±10% | Median error | Worst error |",
        "|---|---|---|---|---|",
    ]
    for kind in ("content", "text"):
        errors = sorted(float(row["error"]) for row in rows if row["kind"] == kind)
        if not errors:
            continue
        within = sum(1 for error in errors if abs(error) <= TOLERANCE)
        median = errors[len(errors) // 2]
        worst = max(errors, key=abs)
        lines.append(
            f"| {kind} | {len(errors)} | {within} | {100 * median:+.1f}% | {100 * worst:+.1f}% |"
        )
    return "\n".join(lines) + "\n"


def write(results: dict[str, object], out_dir: Path, name: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.date.today().isoformat()
    json_path = out_dir / f"{stamp}-{name}.json"
    md_path = out_dir / f"{stamp}-{name}.md"
    json_path.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    md_path.write_text(render(results), encoding="utf-8")
    return json_path, md_path
