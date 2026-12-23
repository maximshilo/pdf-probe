"""Fail if any runtime dependency of pdf-probe has a disallowed licence.

Walks the installed dependency closure of the ``pdf-probe`` distribution
(including every extra not excluded in ``licenses.toml``) in the *current*
environment, resolves each distribution's licence to SPDX identifiers, and
checks them against the allowlist. Run it via ``nox -s licenses``, which
builds a fresh environment with the right extras first.

Licence resolution prefers the PEP 639 ``License-Expression`` field, then
well-known trove classifiers, then the free-form ``License`` field. A
distribution whose licence can't be resolved fails the check: unknown is
treated as disallowed, in the same fail-closed spirit as the product.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

ROOT_DISTRIBUTION = "pdf-probe"

CLASSIFIER_TO_SPDX: Dict[str, str] = {
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: MIT No Attribution License (MIT-0)": "MIT-0",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: The Unlicense (Unlicense)": "Unlicense",
    "License :: OSI Approved :: zlib/libpng License": "Zlib",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: GNU General Public License v2 (GPLv2)": "GPL-2.0-only",
    "License :: OSI Approved :: GNU General Public License v3 (GPLv3)": "GPL-3.0-only",
    "License :: OSI Approved :: GNU Lesser General Public License v3 (LGPLv3)": "LGPL-3.0-only",
    "License :: OSI Approved :: GNU Affero General Public License v3": "AGPL-3.0-only",
}

FREEFORM_TO_SPDX: Dict[str, str] = {
    "mit": "MIT",
    "mit license": "MIT",
    "bsd": "BSD-3-Clause",
    "bsd license": "BSD-3-Clause",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd-2-clause": "BSD-2-Clause",
    "apache 2.0": "Apache-2.0",
    "apache-2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "isc": "ISC",
    "psf": "PSF-2.0",
    "mpl-2.0": "MPL-2.0",
}


@dataclass(frozen=True)
class LicenceVerdict:
    distribution: str
    licence: Optional[str]
    allowed: bool
    reason: str


def expression_allowed(expression: str, allowed: Set[str]) -> bool:
    """Evaluate a simple SPDX expression: OR needs one allowed term, AND needs all."""
    expression = expression.strip()
    while expression.startswith("(") and expression.endswith(")"):
        expression = expression[1:-1].strip()
    or_terms = [term for term in re.split(r"\s+OR\s+", expression) if term]
    if len(or_terms) > 1:
        return any(expression_allowed(term, allowed) for term in or_terms)
    and_terms = [term for term in re.split(r"\s+AND\s+", expression) if term]
    if len(and_terms) > 1:
        return all(expression_allowed(term, allowed) for term in and_terms)
    licence_id = re.split(r"\s+WITH\s+", expression)[0].strip()
    return licence_id in allowed


def resolve_licence(dist_metadata: metadata.PackageMetadata) -> Optional[str]:
    expression = dist_metadata.get("License-Expression")
    if expression:
        return expression.strip()
    for classifier in dist_metadata.get_all("Classifier") or []:
        if classifier in CLASSIFIER_TO_SPDX:
            return CLASSIFIER_TO_SPDX[classifier]
    freeform = (dist_metadata.get("License") or "").strip().lower()
    return FREEFORM_TO_SPDX.get(freeform)


def evaluate(
    name: str,
    dist_metadata: metadata.PackageMetadata,
    allowed: Set[str],
    exceptions: Dict[str, str],
) -> LicenceVerdict:
    licence = resolve_licence(dist_metadata)
    if canonical(name) in exceptions:
        return LicenceVerdict(name, licence, True, f"exception: {exceptions[canonical(name)]}")
    if licence is None:
        return LicenceVerdict(name, None, False, "licence could not be determined")
    if expression_allowed(licence, allowed):
        return LicenceVerdict(name, licence, True, "allowed")
    return LicenceVerdict(name, licence, False, "not in the allowlist")


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def dependency_closure(root: str, extras: Iterable[str]) -> List[str]:
    """Names of installed distributions reachable from `root` with `extras`."""
    from packaging.requirements import Requirement

    seen: Set[str] = set()
    order: List[str] = []
    queue = [(root, set(extras))]
    while queue:
        name, active_extras = queue.pop(0)
        key = canonical(name)
        if key in seen:
            continue
        seen.add(key)
        order.append(name)
        try:
            specs = metadata.requires(name) or []
        except metadata.PackageNotFoundError:
            continue
        for spec in specs:
            requirement = Requirement(spec)
            environments = [{"extra": extra} for extra in active_extras] or [{"extra": ""}]
            if requirement.marker and not any(
                requirement.marker.evaluate(env) for env in environments
            ):
                continue
            queue.append((requirement.name, set(requirement.extras)))
    return order


def load_policy(path: Path) -> tuple[Set[str], Dict[str, str], Set[str]]:
    import tomllib

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    policy = data.get("policy", {})
    exceptions = {canonical(k): v for k, v in data.get("exceptions", {}).items()}
    return set(policy.get("allowed", [])), exceptions, set(policy.get("excluded_extras", []))


def main(argv: Optional[List[str]] = None) -> int:
    repo = Path(__file__).resolve().parent.parent
    allowed, exceptions, excluded = load_policy(repo / "licenses.toml")
    root_extras = set(metadata.metadata(ROOT_DISTRIBUTION).get_all("Provides-Extra") or [])
    extras = root_extras - excluded
    verdicts = []
    for name in dependency_closure(ROOT_DISTRIBUTION, extras):
        try:
            dist_metadata = metadata.metadata(name)
        except metadata.PackageNotFoundError:
            verdicts.append(
                LicenceVerdict(name, None, False, "not installed; run via `nox -s licenses`")
            )
            continue
        verdicts.append(evaluate(name, dist_metadata, allowed, exceptions))
    failures = [v for v in verdicts if not v.allowed]
    for verdict in verdicts:
        mark = "ok " if verdict.allowed else "BAD"
        print(f"{mark} {verdict.distribution}: {verdict.licence or 'unknown'} ({verdict.reason})")
    if failures:
        print(
            f"\n{len(failures)} distribution(s) fail the licence policy in licenses.toml "
            "(see D-003). Replace the dependency, or add a reviewed [exceptions] entry.",
            file=sys.stderr,
        )
        return 1
    print(f"\nAll {len(verdicts)} distributions comply with licenses.toml.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
