"""Extract one version's section from CHANGELOG.md (Keep a Changelog format).

Used by the release workflow to produce GitHub Release notes, by
``backfill_release.sh``, and by the repository consistency check. Prints the
section body for the given version and exits non-zero if the section is
missing or empty, so a release can never go out without notes.

Usage: python scripts/changelog_section.py 0.2.2 [--changelog PATH]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

HEADING = re.compile(r"^## \[(?P<version>[^\]]+)\](?:\s+-\s+(?P<date>\S+))?\s*$")
LINK_DEFINITION = re.compile(r"^\[(?P<label>[^\]]+)\]:\s+(?P<url>\S+)\s*$")


def versions(text: str) -> List[str]:
    """Every version heading in order, including ``Unreleased``."""
    return [m.group("version") for m in map(HEADING.match, text.splitlines()) if m]


def section(text: str, version: str) -> Optional[str]:
    """The body under ``## [version]``, without trailing link definitions, or None."""
    lines = text.splitlines()
    body: List[str] = []
    inside = False
    for line in lines:
        match = HEADING.match(line)
        if match:
            if inside:
                break
            inside = match.group("version") == version
            continue
        if inside:
            if LINK_DEFINITION.match(line):
                break
            body.append(line)
    if not inside and not body:
        return None
    return "\n".join(body).strip()


def link_definitions(text: str) -> Dict[str, str]:
    """Reference-style link definitions, e.g. ``[0.2.1]: https://...``."""
    return {
        m.group("label"): m.group("url") for m in map(LINK_DEFINITION.match, text.splitlines()) if m
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("version", help="version without the leading v, e.g. 0.2.2")
    parser.add_argument(
        "--changelog", default=str(Path(__file__).resolve().parent.parent / "CHANGELOG.md")
    )
    args = parser.parse_args(argv)
    text = Path(args.changelog).read_text(encoding="utf-8")
    body = section(text, args.version)
    if body is None:
        print(f"CHANGELOG has no '## [{args.version}]' section.", file=sys.stderr)
        return 1
    if not body:
        print(f"CHANGELOG section for {args.version} is empty.", file=sys.stderr)
        return 1
    print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
