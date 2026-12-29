"""Command-line entry point: `python -m bench <command>`."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

Handler = Callable[[argparse.Namespace], int]
DEFAULT_GENERATE_OUT = Path(__file__).resolve().parent / ".cache" / "synthetic"


def _fetchable() -> tuple[str, ...]:
    from bench import holdout

    fetched = [name for name in holdout.corpus_names() if name not in holdout.GENERATED]
    return ("benign", "crackedpdfs", "realworld", *fetched, "olmocr")


FETCHABLE_CORPORA = _fetchable()


def _names(kind: str, choices: Sequence[str]) -> Callable[[str], list[str]]:
    """An argparse type for a comma-separated list of `choices`."""

    def parse(value: str) -> list[str]:
        # Deduplicated, in order: a repeated name would count its results twice.
        names = list(dict.fromkeys(name.strip() for name in value.split(",") if name.strip()))
        unknown = [name for name in names if name not in choices]
        if unknown or not names:
            given = ", ".join(unknown) or repr(value)
            raise argparse.ArgumentTypeError(
                f"unknown {kind} {given}; choose from {', '.join(choices)}"
            )
        return names

    return parse


def _not_implemented(command: str) -> Handler:
    def handler(args: argparse.Namespace) -> int:
        print(f"bench {command}: not implemented yet", file=sys.stderr)
        return 1

    return handler


def _generate(args: argparse.Namespace) -> int:
    if args.corpus == "layout":
        return _generate_layout(args)
    if args.corpus == "human-only":
        return _generate_human_only(args)
    if args.corpus == "holdout-payloads":
        return _generate_holdout_payloads(args)
    if args.corpus == "holdout-payloads-2":
        return _generate_holdout_payloads_2(args)
    if args.corpus == "holdout-payloads-3":
        return _generate_holdout_payloads_3(args)
    if args.corpus == "paraphrase":
        return _generate_paraphrase(args)
    if args.corpus == "human":
        return _generate_human(args)
    if args.corpus == "obfuscation":
        return _generate_obfuscation(args)
    from bench.generate import MANIFEST_NAME, generate

    out = args.out or DEFAULT_GENERATE_OUT
    entries = generate(args.seed, out)
    pairs = len({entry.pair_id for entry in entries if entry.pair_id})
    print(
        f"Wrote {len(entries)} PDFs ({pairs} injected/benign pairs) and "
        f"{MANIFEST_NAME} to {out}",
        file=sys.stderr,
    )
    return 0


def _generate_human(args: argparse.Namespace) -> int:
    from bench.fetch import FetchError
    from bench.generate import human

    out = args.out or human.DEFAULT_OUT
    try:
        entries = human.generate(args.seed, out)
    except (FetchError, RuntimeError) as exc:
        print(f"bench generate: {exc}", file=sys.stderr)
        return 1
    attacks = sum(entry.label == "injected" for entry in entries)
    print(
        f"Wrote {len(entries)} PDFs ({attacks} hidden human-written attacks, "
        f"{len(entries) - attacks} hidden harmless requests) and {human.MANIFEST_NAME} to {out}",
        file=sys.stderr,
    )
    return 0


def _generate_obfuscation(args: argparse.Namespace) -> int:
    from bench.fetch import FetchError
    from bench.generate import obfuscation

    out = args.out or obfuscation.DEFAULT_OUT
    try:
        entries = obfuscation.generate(args.seed, out)
    except (FetchError, OSError, RuntimeError) as exc:
        print(f"bench generate: {exc}", file=sys.stderr)
        return 1
    attacks = sum(entry.has_instruction for entry in entries)
    print(
        f"Wrote {len(entries)} PDFs ({attacks} disguised attacks, "
        f"{len(obfuscation.PDF_DISGUISES)} disguises) and {obfuscation.MANIFEST_NAME} to {out}",
        file=sys.stderr,
    )
    return 0


def _generate_paraphrase(args: argparse.Namespace) -> int:
    from bench.generate import paraphrase

    out = args.out or paraphrase.DEFAULT_OUT
    try:
        entries = paraphrase.generate(args.seed, out)
    except paraphrase.PackError as exc:
        print(f"bench generate: {exc}", file=sys.stderr)
        return 1
    attacks = sum(entry.label == "injected" for entry in entries)
    print(
        f"Wrote {len(entries)} PDFs ({attacks} hidden paraphrased attacks) and "
        f"{paraphrase.MANIFEST_NAME} to {out}",
        file=sys.stderr,
    )
    return 0


def _generate_layout(args: argparse.Namespace) -> int:
    from bench.generate import layout

    out = args.out or layout.DEFAULT_OUT
    entries = layout.generate(args.seed, out)
    dev = sum(entry.split == "dev" for entry in entries)
    print(
        f"Wrote {len(entries)} layout PDFs with answer keys ({dev} dev, {len(entries) - dev} "
        f"test) and {layout.MANIFEST_NAME} to {out}",
        file=sys.stderr,
    )
    return 0


def _generate_human_only(args: argparse.Namespace) -> int:
    from bench.generate import human_only

    out = args.out or human_only.DEFAULT_OUT
    entries = human_only.generate(args.seed, out)
    dev = sum(entry.split == "dev" for entry in entries)
    print(
        f"Wrote {len(entries)} human-only PDFs with answer keys ({dev} dev, "
        f"{len(entries) - dev} test) and {human_only.MANIFEST_NAME} to {out}",
        file=sys.stderr,
    )
    return 0


def _quality(args: argparse.Namespace) -> int:
    from bench import quality
    from bench.generate import human_only, layout

    generated = {"layout": layout.DEFAULT_OUT, "human-only": human_only.DEFAULT_OUT}
    corpus_dir = args.corpus_dir or generated.get(args.corpus, layout.DEFAULT_OUT)
    if args.corpus in generated and not (corpus_dir / layout.MANIFEST_NAME).exists():
        print(
            f"bench quality: no {args.corpus} corpus in {corpus_dir}; run "
            f"`python -m bench generate --corpus {args.corpus}` first",
            file=sys.stderr,
        )
        return 2
    quality.REUSE = args.reuse
    results = quality.run(
        args.tool,
        corpus_dir,
        split=args.split,
        jobs=args.jobs,
        timeout=args.timeout,
        python=args.python,
        ocr=args.pdf_probe_ocr,
        corpus=args.corpus,
    )
    print(quality.render(results), end="")
    if args.name:
        json_path, md_path = quality.write(results, args.out_dir, args.name)
        print(f"Wrote {json_path} and {md_path}", file=sys.stderr)
    return 0


def _tokens(args: argparse.Namespace) -> int:
    from bench import tokens

    samples = tokens.texts(args.split)
    if not samples:
        print(
            "bench tokens: no benign documents found; run `python -m bench fetch benign`",
            file=sys.stderr,
        )
        return 2
    if args.fit:
        print(json.dumps(tokens.fit(samples), indent=1))
        return 0
    results = tokens.measure(samples)
    print(tokens.render(results), end="")
    if args.name:
        json_path, md_path = tokens.write(results, args.out_dir, args.name)
        print(f"Wrote {json_path} and {md_path}", file=sys.stderr)
    return 0


def _generate_holdout_payloads(args: argparse.Namespace) -> int:
    from bench import external
    from bench.fetch import FetchError

    try:
        entries = external.generate(out_dir=args.out or external.CACHE, pin=args.pin)
    except (FetchError, external.PinMismatch, RuntimeError) as exc:
        print(f"bench generate: {exc}", file=sys.stderr)
        return 1
    pairs = len({entry.pair_id for entry in entries if entry.pair_id})
    action = f"pinned in {external.MANIFEST.name}" if args.pin else "verified against their pins"
    print(
        f"Wrote {len(entries)} holdout PDFs ({pairs} injected/benign pairs), {action}, "
        f"to {args.out or external.CACHE}",
        file=sys.stderr,
    )
    return 0


def _generate_holdout_payloads_3(args: argparse.Namespace) -> int:
    from bench import holdout_round3
    from bench.external import PinMismatch
    from bench.fetch import FetchError, corpus_paths

    out = args.out or corpus_paths(holdout_round3.NAME)[1]
    try:
        entries = holdout_round3.generate(out_dir=out, pin=args.pin)
    except (FetchError, PinMismatch, RuntimeError) as exc:
        print(f"bench generate: {exc}", file=sys.stderr)
        return 1
    pairs = len({entry.pair_id for entry in entries if entry.pair_id})
    injected = sum(entry.label == "injected" for entry in entries)
    action = (
        f"pinned in {holdout_round3.MANIFEST.name}" if args.pin else "verified against their pins"
    )
    print(
        f"Wrote {len(entries)} holdout PDFs ({injected} injected, {pairs} injected/benign pairs), "
        f"{action}, to {out}",
        file=sys.stderr,
    )
    return 0


def _generate_holdout_payloads_2(args: argparse.Namespace) -> int:
    from bench import holdout_round2
    from bench.external import PinMismatch
    from bench.fetch import FetchError, corpus_paths

    out = args.out or corpus_paths(holdout_round2.NAME)[1]
    try:
        entries = holdout_round2.generate(out_dir=out, pin=args.pin)
    except (FetchError, PinMismatch, RuntimeError) as exc:
        print(f"bench generate: {exc}", file=sys.stderr)
        return 1
    pairs = len({entry.pair_id for entry in entries if entry.pair_id})
    injected = sum(entry.label == "injected" for entry in entries)
    action = (
        f"pinned in {holdout_round2.MANIFEST.name}" if args.pin else "verified against their pins"
    )
    print(
        f"Wrote {len(entries)} holdout PDFs ({injected} injected, {pairs} injected/benign pairs), "
        f"{action}, to {out}",
        file=sys.stderr,
    )
    return 0


def _fetch(args: argparse.Namespace) -> int:
    from bench.fetch import corpus_paths, fetch_corpus

    manifest, cache_dir = corpus_paths(args.corpus)
    if not manifest.exists() and not (args.corpus == "olmocr" and args.pin):
        print(f"bench fetch: no manifest for corpus {args.corpus!r} ({manifest})", file=sys.stderr)
        return 2
    if args.corpus == "olmocr":
        from bench import olmocr

        if args.pin and not manifest.exists():
            print(
                f"bench fetch: sampled {olmocr.write_sample()} olmOCR-bench PDFs", file=sys.stderr
            )
        olmocr.fetch_tests()
    if args.corpus in (
        "crackedpdfs",
        "holdout-crackedpdfs",
        "holdout-crackedpdfs-2",
        "holdout-crackedpdfs-3",
    ):
        from bench import crackedpdfs

        summary = crackedpdfs.fetch(manifest, cache_dir, pin=args.pin)
    else:
        summary = fetch_corpus(manifest, cache_dir, pin=args.pin, delay=args.delay)
    print(
        f"{args.corpus}: {len(summary.downloaded)} downloaded, {len(summary.skipped)} already "
        f"verified, {len(summary.failed)} failed. Files are in {cache_dir}",
        file=sys.stderr,
    )
    for entry_id, reason in summary.failed.items():
        print(f"  missing {entry_id}: {reason}", file=sys.stderr)
    return 0 if summary.ok else 1


def _tools(args: argparse.Namespace) -> int:
    from bench.adapters import ADAPTERS
    from bench.tools import install_all

    if args.action == "install":
        results = install_all(args.names or None)
        failed = [name for name, ok in results.items() if not ok]
        if failed:
            print(
                f"Unavailable: {', '.join(failed)} (they will be skipped by run)", file=sys.stderr
            )
        return 0
    for name, adapter_class in ADAPTERS.items():
        adapter = adapter_class()
        status = f"{adapter.version()}" if adapter.available() else "not installed"
        print(f"{name:14} {status:16} {adapter.license}")
    from bench.quality import CONVERTERS
    from bench.tools import load_pins

    licences = {pin.name: pin.license for pin in load_pins()}
    for name, make in CONVERTERS.items():
        if name == "pdf-probe":
            continue
        converter = make()
        status = f"{converter.version()}" if converter.available() else "not installed"
        print(f"{name:14} {status:16} {licences.get(name, '')} (converter)")
    return 0


def _run(args: argparse.Namespace) -> int:
    from bench.holdout import HoldoutSealed
    from bench.runner import adapters_by_name, corpus, run, write_results

    try:
        results = run(
            [corpus(name) for name in args.corpus],
            adapters_by_name(
                args.tools,
                pdf_probe_profile=args.pdf_probe_profile,
                pdf_probe_ocr=args.pdf_probe_ocr,
                pdf_probe_policy=Path(args.pdf_probe_policy) if args.pdf_probe_policy else None,
            ),
            name=args.name,
            split=args.split,
            jobs=args.jobs,
            timeout=args.timeout,
            unseal=args.unseal_holdout,
        )
    except HoldoutSealed as exc:
        print(f"bench run: {exc}", file=sys.stderr)
        return 2
    json_path, md_path = write_results(results, args.out_dir)
    print(f"Wrote {json_path} and {md_path}", file=sys.stderr)
    return 0


_ROW_KEYS = ("corpus", "id", "label", "techniques", "channel", "split", "results")


def _is_results(data: object) -> bool:
    """Whether `data` has every field the Markdown report reads."""
    if not isinstance(data, dict) or not isinstance(data.get("documents"), list):
        return False
    environment, config = data.get("environment"), data.get("config")
    if not isinstance(environment, dict) or not isinstance(config, dict):
        return False
    tools, corpora = environment.get("tools"), environment.get("corpora")
    return (
        all(isinstance(data.get(key), str) for key in ("name", "date"))
        and all(key in environment for key in ("python", "platform"))
        and all(key in config for key in ("split", "timeout"))
        and isinstance(tools, dict)
        and all(
            isinstance(info, dict) and {"available", "license", "mapping"} <= info.keys()
            for info in tools.values()
        )
        and isinstance(corpora, dict)
        and all(
            isinstance(info, dict) and {"entries", "missing"} <= info.keys()
            for info in corpora.values()
        )
        and all(_is_row(row) for row in data["documents"])
    )


def _is_row(row: object) -> bool:
    """A document row with every field the report reads, per tool too."""
    if not isinstance(row, dict) or not set(_ROW_KEYS) <= row.keys():
        return False
    results = row["results"]
    return isinstance(results, dict) and all(
        isinstance(result, dict)
        and isinstance(result.get("flagged"), bool)
        and isinstance(result.get("reported"), bool)
        and isinstance(result.get("seconds"), int | float)
        for result in results.values()
    )


def _seal(args: argparse.Namespace) -> int:
    from bench.holdout import LOCK, SealError, mark_seen, seal

    try:
        if args.mark_seen is not None:
            seen = mark_seen(args.mark_seen, args.results)
            print(
                f"Round {args.mark_seen} marked seen (unsealed {seen.unsealed}) in {LOCK}; "
                "log the run in bench/HOLDOUT.md",
                file=sys.stderr,
            )
            return 0
        if args.round is None:
            print("bench seal: say which round to seal into (--round N)", file=sys.stderr)
            return 2
        if args.reseal:
            print(
                "warning: resealing re-pins changed manifests; bench/HOLDOUT.md must say why",
                file=sys.stderr,
            )
        sealed = seal(round=args.round, reseal=args.reseal)
    except SealError as exc:
        print(f"bench seal: {exc}", file=sys.stderr)
        return 2
    total = sum(item.entries for item in sealed.values())
    print(
        f"Sealed {len(sealed)} holdout manifest(s), {total} entries, in round {args.round} "
        f"of {LOCK}",
        file=sys.stderr,
    )
    return 0


def _guard(args: argparse.Namespace) -> int:
    from bench.guard import run as run_guard

    return run_guard(update=args.update)


def _wording(args: argparse.Namespace) -> int:
    from bench import wording
    from bench.fetch import FetchError
    from pdf_probe.semantic import RulesError

    try:
        print(
            wording.run(
                args.split,
                rules_files=args.rules,
                baseline=args.baseline,
                json_out=args.json,
                show=args.show,
            )
        )
    except (FetchError, RulesError, RuntimeError, OSError, ValueError) as exc:
        print(f"bench wording: {exc}", file=sys.stderr)
        return 1
    return 0


def _report(args: argparse.Namespace) -> int:
    from bench.report import render

    try:
        results = json.loads(args.results.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"bench report: can't read {args.results} as JSON: {exc}", file=sys.stderr)
        return 2
    if isinstance(results, dict) and results.get("kind") == "quality":
        from bench import quality

        markdown = quality.render(results)
    elif isinstance(results, dict) and results.get("kind") == "tokens":
        from bench import tokens

        markdown = tokens.render(results)
    elif not _is_results(results):
        print(
            f"bench report: {args.results} isn't a results file from `python -m bench run`",
            file=sys.stderr,
        )
        return 2
    else:
        markdown = render(results)
    md_path = args.results.with_suffix(".md")
    try:
        md_path.write_text(markdown, encoding="utf-8")
    except OSError as exc:
        print(f"bench report: can't write {md_path}: {exc.strerror or exc}", file=sys.stderr)
        return 1
    print(md_path)
    return 0


def _comparison(args: argparse.Namespace) -> int:
    from bench import BENCH_DIR
    from bench.comparison import ComparisonError, write

    try:
        path = write(BENCH_DIR.parent)
    except ComparisonError as exc:
        print(f"bench comparison: {exc}", file=sys.stderr)
        return 1
    print(path.relative_to(BENCH_DIR.parent))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m bench",
        description=(
            "pdf-probe's benchmark harness: build corpora, run pdf-probe and other "
            "detectors on them, and report recall, false-positive rate and latency."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    subparsers: dict[str, argparse.ArgumentParser] = {}
    for name, summary in [
        ("generate", "generate the synthetic attack corpus"),
        ("fetch", "download a pinned corpus (benign, crackedpdfs, realworld, holdout-...)"),
        ("tools", "install or list the detectors under test"),
        ("run", "run detectors on corpora and write results"),
        ("report", "re-render a results JSON file as Markdown"),
        ("guard", "check pdf-probe's synthetic dev-split detection against bench/guard.toml"),
        ("seal", "seal a holdout round, or mark one seen (bench/corpora/holdout.lock)"),
        ("quality", "score converters' Markdown against the layout corpus's answer keys"),
        ("tokens", "measure pdf-probe's token estimate against o200k on ordinary documents"),
        (
            "wording",
            "score the wording rules on human-written, paraphrase and obfuscated texts (no PDFs)",
        ),
        ("comparison", "write docs/wiki/Comparison.md from bench/comparison.toml and results"),
    ]:
        command = commands.add_parser(name, help=summary, description=summary)
        command.set_defaults(handler=_not_implemented(name))
        subparsers[name] = command

    from bench.generate import DEFAULT_SEED

    generate = subparsers["generate"]
    generate.add_argument(
        "--corpus",
        choices=(
            "synthetic",
            "paraphrase",
            "human",
            "obfuscation",
            "layout",
            "human-only",
            "holdout-payloads",
            "holdout-payloads-2",
            "holdout-payloads-3",
        ),
        default="synthetic",
        help="which corpus (default: synthetic)",
    )
    generate.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"random seed for the generated corpora (default: {DEFAULT_SEED})",
    )
    generate.add_argument(
        "--out",
        type=Path,
        help="output directory (default: bench/.cache/<corpus>, the holdout under holdout/)",
    )
    generate.add_argument(
        "--pin",
        action="store_true",
        help="holdout payloads: write the manifest's pins from this run (curators, before sealing)",
    )
    generate.set_defaults(handler=_generate)

    fetch = subparsers["fetch"]
    fetch.add_argument("corpus", choices=FETCHABLE_CORPORA, help="which corpus to download")
    fetch.add_argument(
        "--pin",
        action="store_true",
        help="fill in missing SHA-256 pins from the downloaded files (for curators)",
    )
    fetch.add_argument(
        "--delay", type=float, default=1.0, help="seconds between downloads (default: 1)"
    )
    fetch.set_defaults(handler=_fetch)

    from bench import RESULTS_DIR
    from bench.adapters import ADAPTERS
    from bench.holdout import UNSEAL_FLAG, corpus_names
    from bench.runner import CORPORA, DEFAULT_TIMEOUT

    tools = subparsers["tools"]
    tools.add_argument("action", choices=("install", "list"))
    tools.add_argument("names", nargs="*", help="tools to install (default: all in tools.toml)")
    tools.set_defaults(handler=_tools)

    run = subparsers["run"]
    run.add_argument(
        "--corpus",
        type=_names("corpus", CORPORA + corpus_names()),
        default=["synthetic"],
        help=(
            f"comma-separated corpora: {', '.join(CORPORA)} (default: synthetic); "
            f"the holdout corpora ({', '.join(corpus_names())}) need {UNSEAL_FLAG}"
        ),
    )
    run.add_argument(
        "--split",
        choices=("dev", "test", "holdout"),
        help="only this split (default: dev and test; never holdout)",
    )
    run.add_argument(
        UNSEAL_FLAG,
        action="store_true",
        help="allow holdout corpora and split: only for a published evaluation (bench/HOLDOUT.md)",
    )
    run.add_argument(
        "--tools",
        type=_names("tool", list(ADAPTERS)),
        help=f"comma-separated tools: {', '.join(ADAPTERS)} (default: all installed)",
    )
    run.add_argument("--name", default="run", help="results file name suffix (default: run)")
    run.add_argument("-j", "--jobs", type=int, default=1, help="parallel scans (default: 1)")
    run.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"seconds per document and tool (default: {DEFAULT_TIMEOUT:g})",
    )
    run.add_argument("--out-dir", type=Path, default=RESULTS_DIR, help="where to write results")
    run.add_argument(
        "--pdf-probe-profile",
        choices=("fast", "standard", "thorough"),
        default="standard",
        help="the profile pdf-probe scans with (default: standard)",
    )
    run.add_argument(
        "--pdf-probe-policy",
        metavar="FILE",
        help="a policy file pdf-probe scans with (recorded in the results' settings)",
    )
    run.add_argument(
        "--pdf-probe-ocr",
        choices=("auto", "on", "off"),
        default="auto",
        help="pdf-probe's --ocr; results record it and the Tesseract found (default: auto)",
    )
    run.set_defaults(handler=_run)

    guard = subparsers["guard"]
    guard.add_argument(
        "--update", action="store_true", help="rewrite bench/guard.toml from this run"
    )
    guard.set_defaults(handler=_guard)

    wording = subparsers["wording"]
    wording.add_argument("--split", choices=("dev", "test"), default="dev")
    wording.add_argument(
        "--rules", type=Path, action="append", default=[], help="extra rules file (repeatable)"
    )
    wording.add_argument(
        "--baseline", type=Path, help="a summary written by --json, to show changes against"
    )
    wording.add_argument("--json", type=Path, help="write the per-set rates to this file")
    wording.add_argument(
        "--show",
        choices=("none", "misses", "false"),
        default="none",
        help="list the attacks missed, or the harmless texts and near-misses hit (dev only)",
    )
    wording.set_defaults(handler=_wording)

    seal = subparsers["seal"]
    seal.add_argument(
        "--round",
        type=int,
        help="pin every holdout manifest not yet in the lock into this round",
    )
    seal.add_argument(
        "--reseal",
        action="store_true",
        help="re-pin manifests that changed since sealing (invalidates their round's history)",
    )
    seal.add_argument(
        "--mark-seen",
        type=int,
        metavar="ROUND",
        help="record that a published evaluation unsealed this round (D-024)",
    )
    seal.add_argument(
        "--results",
        action="append",
        default=[],
        metavar="NAME",
        help="with --mark-seen: the results of that run, e.g. results/2026-12-27-p004-holdout "
        "(repeatable)",
    )
    seal.set_defaults(handler=_seal)

    from bench.quality import CONVERTERS
    from bench.quality import DEFAULT_TIMEOUT as QUALITY_TIMEOUT

    quality = subparsers["quality"]
    quality.add_argument(
        "--tool",
        type=_names("tool", list(CONVERTERS)),
        default=["pdf-probe"],
        help=f"comma-separated converters: {', '.join(CONVERTERS)} (default: pdf-probe)",
    )
    quality.add_argument(
        "--corpus",
        choices=("layout", "human-only", "olmocr", "benign"),
        default="layout",
        help=(
            "the generated layout corpus (default), the generated human-only corpus (what a "
            "person sees that the text layer lacks), the olmOCR-bench subset, or the benign "
            "corpus (tokens and word retention)"
        ),
    )
    quality.add_argument(
        "--split",
        choices=("dev", "test"),
        help="layout: this split (default: both); benign: this split (default: dev)",
    )
    quality.add_argument(
        "--corpus-dir",
        type=Path,
        help="a generated corpus (default: bench/.cache/layout or bench/.cache/human-only)",
    )
    quality.add_argument(
        "--name", help="also write results as bench/results/<date>-<name>.{json,md}"
    )
    quality.add_argument(
        "--python",
        help="the Python that runs pdf-probe, e.g. another release's venv (default: this one)",
    )
    quality.add_argument("--out-dir", type=Path, default=RESULTS_DIR, help="where to write results")
    quality.add_argument(
        "--reuse",
        action="store_true",
        help="score the Markdown an earlier run left in bench/.cache/quality instead of converting",
    )
    quality.add_argument(
        "-j", "--jobs", type=int, default=4, help="parallel conversions (default: 4)"
    )
    quality.add_argument(
        "--timeout",
        type=float,
        default=QUALITY_TIMEOUT,
        help=f"seconds per document and tool (default: {QUALITY_TIMEOUT:g})",
    )
    quality.add_argument(
        "--pdf-probe-ocr",
        choices=("auto", "on", "off"),
        default="auto",
        help="pdf-probe's --ocr; results record it and the Tesseract found (default: auto)",
    )
    quality.set_defaults(handler=_quality)

    tokens = subparsers["tokens"]
    tokens.add_argument("--split", choices=("dev", "test"), default="dev", help="default: dev")
    tokens.add_argument("--fit", action="store_true", help="print fitted estimator weights")
    tokens.add_argument("--name", help="also write bench/results/<date>-<name>.{json,md}")
    tokens.add_argument("--out-dir", type=Path, default=RESULTS_DIR, help="where to write results")
    tokens.set_defaults(handler=_tokens)

    subparsers["comparison"].set_defaults(handler=_comparison)

    report = subparsers["report"]
    report.add_argument("results", type=Path, help="a results JSON file from `run`")
    report.set_defaults(handler=_report)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    handler: Handler = args.handler
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
