"""Fuzz pdf-probe's analysis with mutated PDFs: `python scripts/fuzz.py --seconds 120`.

Seeds come from the benchmark's generators (the synthetic attack corpus and
the layout corpus), built in a temporary directory; no binary PDF is
committed. Each round takes a seed and mutates it, structurally (numbers
pushed to extremes, names swapped, nesting deepened, objects truncated or
duplicated, the cross-reference table damaged) or byte by byte, and hands
the result to a worker process that runs the whole analysis in-process
(extraction, rendering, detectors, policy, content), as the analysis
child does.

What counts as a finding:

- **python:** an exception other than pdf-probe's own `PdfProbeError`
  (whose messages are written for users) escapes the analysis, or a
  detector fails and leaves an analysis gap: a bug in pdf-probe's code.
  `scan()` would still fail closed (the file would be `quarantine`), but
  for the wrong reason.
- **invariant:** the result doesn't survive a round trip through its
  JSON form.
- **crash** or **hang:** the worker dies or doesn't answer in time, which
  is pdfium (C++) failing; with `isolate=True` this is `quarantine` with a
  one-line reason, so these are recorded but not fixed here.

Failing inputs are written to the output directory (git-ignored
`scratch/fuzz/` by default) with a JSON line describing each. The same
`--seed` gives the same sequence of inputs. With atheris installed
(Linux), `--atheris` drives the same target with coverage guidance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import random
import re
import sys
import tempfile
import time
import traceback
from collections import Counter
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEFAULT_OUT = ROOT / "scratch" / "fuzz"
TIMEOUT = 30.0
_NUMBER = re.compile(rb"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])")
_NAME = re.compile(rb"/[A-Za-z][A-Za-z0-9]*")
_EXTREMES = [
    b"0",
    b"-1",
    b"2147483648",
    b"-2147483649",
    b"99999999999",
    b"1e308",
    b"0.000001",
    b"65535",
    b"-0",
    b"4294967296",
]
_NAMES = [
    b"/Type",
    b"/Font",
    b"/XObject",
    b"/Page",
    b"/Pages",
    b"/Kids",
    b"/Parent",
    b"/Length",
    b"/Filter",
    b"/FlateDecode",
    b"/Contents",
    b"/Resources",
    b"/ToUnicode",
    b"/Annots",
    b"/OCProperties",
    b"/Encoding",
    b"/Differences",
    b"/MediaBox",
    b"/CropBox",
    b"/SMask",
]


# ----------------------------------------------------------------- seeds


def seeds(folder: Path, limit: int = 80) -> list[bytes]:
    """PDFs from the synthetic and layout generators, a spread of each."""
    from bench.generate import generate as generate_synthetic
    from bench.generate.layout import generate as generate_layout

    synthetic = generate_synthetic(out_dir=folder / "synthetic")
    layout = generate_layout(1234, folder / "layout")
    paths = [folder / "synthetic" / e.path for e in synthetic[:: max(1, len(synthetic) // limit)]]
    paths += [folder / "layout" / e.file for e in layout[:: max(1, len(layout) // 20)]]
    return [path.read_bytes() for path in paths]


# ------------------------------------------------------------- mutations


def mutate(data: bytes, rng: random.Random) -> bytes:
    """One to three mutations of `data`, chosen and placed by `rng`."""
    for _ in range(rng.randint(1, 3)):
        data = rng.choice(_MUTATIONS)(data, rng)
    return data


def _numbers(data: bytes, rng: random.Random) -> bytes:
    matches = list(_NUMBER.finditer(data))
    if not matches:
        return data
    for match in rng.sample(matches, min(len(matches), rng.randint(1, 8))):
        start, end = match.span()
        data = data[:start] + rng.choice(_EXTREMES) + data[end:]
        break  # offsets shift after one replacement; one per call
    return data


def _names(data: bytes, rng: random.Random) -> bytes:
    matches = list(_NAME.finditer(data))
    if not matches:
        return data
    match = rng.choice(matches)
    return data[: match.start()] + rng.choice(_NAMES) + data[match.end() :]


def _bytes(data: bytes, rng: random.Random) -> bytes:
    out = bytearray(data)
    for _ in range(rng.randint(1, 16)):
        out[rng.randrange(len(out))] = rng.randrange(256)
    return bytes(out)


def _truncate(data: bytes, rng: random.Random) -> bytes:
    return data[: rng.randint(len(data) // 4, len(data) - 1)]


def _duplicate(data: bytes, rng: random.Random) -> bytes:
    start = rng.randrange(len(data))
    end = min(len(data), start + rng.randint(1, 4096))
    at = rng.randrange(len(data))
    return data[:at] + data[start:end] * rng.randint(1, 4) + data[at:]


def _delete(data: bytes, rng: random.Random) -> bytes:
    keyword = rng.choice(
        [
            b"endobj",
            b"endstream",
            b"stream",
            b"xref",
            b"trailer",
            b"startxref",
            b"obj",
            b"R",
            b">>",
            b"]",
            b"ET",
            b"Q",
        ]
    )
    positions = [m.start() for m in re.finditer(re.escape(keyword), data)]
    if not positions:
        return data
    at = rng.choice(positions)
    return data[:at] + data[at + len(keyword) :]


def _nest(data: bytes, rng: random.Random) -> bytes:
    opener, closer = rng.choice([(b"[", b"]"), (b"<<", b">>"), (b"q ", b"Q ")])
    depth = rng.choice([100, 1000, 20000])
    at = rng.randrange(len(data))
    return data[:at] + opener * depth + closer * rng.choice([0, depth]) + data[at:]


def _self_reference(data: bytes, rng: random.Random) -> bytes:
    matches = list(re.finditer(rb"(\d+) 0 R", data))
    objects = list(re.finditer(rb"(\d+) 0 obj", data))
    if not matches or not objects:
        return data
    match, target = rng.choice(matches), rng.choice(objects)
    return data[: match.start()] + target.group(1) + b" 0 R" + data[match.end() :]


def _xref(data: bytes, rng: random.Random) -> bytes:
    at = data.rfind(b"startxref")
    if at < 0:
        return data
    return data[:at] + b"startxref\n" + str(rng.randint(0, len(data) * 2)).encode() + b"\n%%EOF\n"


_MUTATIONS = [
    _numbers,
    _names,
    _bytes,
    _truncate,
    _duplicate,
    _delete,
    _nest,
    _self_reference,
    _xref,
]


# ----------------------------------------------------------------- target


def analyse(data: bytes, folder: Path) -> dict[str, Any]:
    """Run the whole analysis of `data` in this process; the outcome as a dict.

    `{"ok": ...}` normally; `{"python": traceback}` when an unexpected
    exception escapes or a detector failed; `{"invariant": reason}` when the
    result breaks an invariant."""
    from pdf_probe import api
    from pdf_probe.errors import PdfProbeError
    from pdf_probe.model import ScanResult
    from pdf_probe.policy import Policy
    from pdf_probe.sandbox import AnalysisFailed
    from pdf_probe.semantic import RuleSet

    path = folder / "input.pdf"
    path.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    try:
        raw = api._analyse(
            str(path), "", "standard", Policy.default(), RuleSet.builtin(), 5000, True, None, sha
        )
    except (PdfProbeError, AnalysisFailed, MemoryError, RecursionError):
        return {"ok": "rejected"}
    except Exception:
        return {"python": traceback.format_exc(limit=12)}
    result = ScanResult.from_json(raw)
    failed = [gap for gap in result.gaps if gap.step.startswith("detector.")]
    if failed:
        return {"python": f"{failed[0].step}: {failed[0].reason}"}
    if ScanResult.from_json(result.to_json()) != result:
        return {"invariant": "the result changes in a JSON round trip"}
    return {"ok": result.verdict.tier.value}


def _worker(connection: Connection, folder: str) -> None:
    import logging

    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    while True:
        data = connection.recv_bytes()
        connection.send(analyse(data, Path(folder)))


class Worker:
    """A process that runs `analyse()` on each input, restarted when it dies."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._start()

    def _start(self) -> None:
        context = multiprocessing.get_context("spawn")
        self._connection, child = context.Pipe()
        self._process = context.Process(
            target=_worker, args=(child, str(self._folder)), daemon=True
        )
        self._process.start()

    def run(self, data: bytes, timeout: float = TIMEOUT) -> dict[str, Any]:
        try:
            self._connection.send_bytes(data)
            if self._connection.poll(timeout):
                answer: dict[str, Any] = self._connection.recv()
                return answer
            outcome: dict[str, Any] = {"hang": f"no answer in {timeout:g} s"}
        except (EOFError, BrokenPipeError, ConnectionResetError, OSError):
            outcome = {"crash": f"the worker died (exit code {self._process.exitcode})"}
        self._process.kill()
        self._process.join()
        if "hang" not in outcome:
            outcome = {"crash": f"the worker died (exit code {self._process.exitcode})"}
        self._start()
        return outcome

    def close(self) -> None:
        self._process.kill()
        self._process.join()


def _signature(outcome: dict[str, Any]) -> str:
    """A short key for a finding: its kind and where it happened."""
    kind, detail = next(iter(outcome.items()))
    frames = re.findall(r'File "([^"]+)", line (\d+), in (\w+)', str(detail))
    ours = [f for f in frames if "pdf_probe" in f[0]]
    last = (ours or frames or [("", "", "")])[-1]
    error = str(detail).strip().splitlines()[-1][:80] if detail else ""
    return f"{kind} {Path(last[0]).name}:{last[1]} {last[2]} | {error.split(':')[0]}"


def run(seconds: float, seed: int, out: Path, log: Any = print) -> Counter[str]:
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    found: Counter[str] = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        corpus = seeds(folder / "seeds")
        work = folder / "work"
        work.mkdir()
        worker = Worker(work)
        start = time.monotonic()
        rounds = 0
        try:
            while time.monotonic() - start < seconds:
                rounds += 1
                data = mutate(rng.choice(corpus), rng)
                outcome = worker.run(data)
                if "ok" in outcome:
                    continue
                key = _signature(outcome)
                found[key] += 1
                if found[key] == 1:
                    name = hashlib.sha256(data).hexdigest()[:16]
                    (out / f"{name}.pdf").write_bytes(data)
                    with (out / "findings.jsonl").open("a", encoding="utf-8") as handle:
                        record = {"file": f"{name}.pdf", "key": key, "seed": seed, "round": rounds}
                        handle.write(json.dumps({**record, **outcome}) + "\n")
                    log(f"new: {key} ({name}.pdf)")
        finally:
            worker.close()
    log(f"{rounds} inputs in {seconds:g} s; {sum(found.values())} failing, {len(found)} distinct")
    return found


def _atheris(seed: int) -> None:  # pragma: no cover - Linux only
    import atheris

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)

        def target(data: bytes) -> None:
            outcome = analyse(data, folder)
            if "python" in outcome or "invariant" in outcome:
                raise AssertionError(outcome)

        atheris.Setup([sys.argv[0], f"-seed={seed}"], target)
        atheris.Fuzz()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=120.0, help="how long to fuzz")
    parser.add_argument("--seed", type=int, default=1, help="random seed (same seed, same inputs)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where failing inputs go")
    parser.add_argument("--atheris", action="store_true", help="coverage-guided, with atheris")
    parser.add_argument(
        "--fail-on",
        default="python,invariant",
        help="finding kinds that make the exit code 1 (default: python,invariant)",
    )
    args = parser.parse_args(argv)
    if args.atheris:
        _atheris(args.seed)
        return 0
    found = run(args.seconds, args.seed, args.out)
    failing = {kind.strip() for kind in args.fail_on.split(",") if kind.strip()}
    return 1 if any(key.split()[0] in failing for key in found) else 0


if __name__ == "__main__":
    sys.exit(main())
