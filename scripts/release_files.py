"""Checksums for a release, and the check that two builds are identical.

`nox -s package` (and so the release workflow) builds the sdist and wheel
twice and runs `compare` on the two: a difference means the build isn't
reproducible and the release stops. `checksums` writes the
`SHA256SUMS` published with every GitHub Release, in the format
`sha256sum -c` reads. `serial` gives the CycloneDX SBOM its serial
number: `cyclonedx-py --output-reproducible` leaves the random one out,
but SBOM attestation (actions/attest) only accepts a CycloneDX document
that has one, so it is derived from what the SBOM describes instead.

Usage:
    python scripts/release_files.py compare DIR DIR
    python scripts/release_files.py checksums FILE... -o SHA256SUMS
    python scripts/release_files.py serial SBOM WHEEL
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from collections.abc import Iterable
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def checksums(paths: Iterable[Path]) -> str:
    """One `<hash>  <file name>` line per file, sorted by name."""
    return "".join(f"{sha256(path)}  {path.name}\n" for path in sorted(paths, key=lambda p: p.name))


def differences(first: Path, second: Path) -> list[str]:
    """Files that are in only one of the folders, or differ between them."""
    one = {path.name: path for path in first.iterdir() if path.is_file()}
    two = {path.name: path for path in second.iterdir() if path.is_file()}
    return sorted(
        name
        for name in one.keys() | two.keys()
        if name not in one or name not in two or sha256(one[name]) != sha256(two[name])
    )


def serial_number(wheel: Path) -> str:
    """A CycloneDX serial number for the SBOM of `wheel`: the same for the
    same wheel, and different for any other (a name-based UUID of its name
    and SHA-256)."""
    return f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, f'{wheel.name}#{sha256(wheel)}')}"


def add_serial_number(sbom: Path, wheel: Path) -> str:
    """Write `serial_number(wheel)` into the CycloneDX SBOM at `sbom`."""
    document = json.loads(sbom.read_text(encoding="utf-8"))
    document["serialNumber"] = serial_number(wheel)
    sbom.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return str(document["serialNumber"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    compare = commands.add_parser("compare", help="check two build folders are identical")
    compare.add_argument("first", type=Path)
    compare.add_argument("second", type=Path)
    write = commands.add_parser("checksums", help="write SHA256SUMS for the given files")
    write.add_argument("files", type=Path, nargs="+")
    write.add_argument("-o", "--output", type=Path, required=True)
    serial = commands.add_parser("serial", help="give a CycloneDX SBOM its serial number")
    serial.add_argument("sbom", type=Path)
    serial.add_argument("wheel", type=Path)
    args = parser.parse_args(argv)

    if args.command == "serial":
        print(f"SBOM serial number: {add_serial_number(args.sbom, args.wheel)}")
        return 0

    if args.command == "compare":
        names = differences(args.first, args.second)
        if names:
            print(
                f"Two builds of the same commit differ: {', '.join(names)}. "
                'The build isn\'t reproducible: see "Reproducible builds" in CONTRIBUTING.md.',
                file=sys.stderr,
            )
            return 1
        print(
            f"Two builds are identical: {', '.join(sorted(p.name for p in args.first.iterdir()))}"
        )
        return 0
    args.output.write_text(checksums(args.files), encoding="utf-8")
    print(args.output.read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
