"""Command-line entry point: `python -m bench <command>`."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

Handler = Callable[[argparse.Namespace], int]
FETCHABLE_CORPORA = ("benign", "crackedpdfs")


def _not_implemented(command: str) -> Handler:
    def handler(args: argparse.Namespace) -> int:
        print(f"bench {command}: not implemented yet", file=sys.stderr)
        return 1

    return handler


def _generate(args: argparse.Namespace) -> int:
    from bench.generate import MANIFEST_NAME, generate

    entries = generate(args.seed, args.out)
    pairs = len({entry.pair_id for entry in entries if entry.pair_id})
    print(
        f"Wrote {len(entries)} PDFs ({pairs} injected/benign pairs) and "
        f"{MANIFEST_NAME} to {args.out}",
        file=sys.stderr,
    )
    return 0


def _fetch(args: argparse.Namespace) -> int:
    from bench.fetch import corpus_paths, fetch_corpus

    manifest, cache_dir = corpus_paths(args.corpus)
    if not manifest.exists():
        print(f"bench fetch: no manifest for corpus {args.corpus!r} ({manifest})", file=sys.stderr)
        return 2
    summary = fetch_corpus(manifest, cache_dir, pin=args.pin, delay=args.delay)
    print(
        f"{args.corpus}: {len(summary.downloaded)} downloaded, {len(summary.skipped)} already "
        f"verified, {len(summary.failed)} failed. Files are in {cache_dir}",
        file=sys.stderr,
    )
    for entry_id, reason in summary.failed.items():
        print(f"  missing {entry_id}: {reason}", file=sys.stderr)
    return 0 if summary.ok else 1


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
        ("fetch", "download a pinned corpus (benign, crackedpdfs)"),
        ("tools", "install or list the detectors under test"),
        ("run", "run detectors on corpora and write results"),
        ("report", "re-render a results JSON file as Markdown"),
    ]:
        command = commands.add_parser(name, help=summary, description=summary)
        command.set_defaults(handler=_not_implemented(name))
        subparsers[name] = command

    from bench.generate import DEFAULT_OUT, DEFAULT_SEED

    generate = subparsers["generate"]
    generate.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help=f"random seed (default: {DEFAULT_SEED})"
    )
    generate.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="output directory (default: bench/.cache/synthetic)",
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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    handler: Handler = args.handler
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
