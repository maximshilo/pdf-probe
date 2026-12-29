"""Check that the repository's public-facing facts agree with each other (D-015).

Many facts are restated in several places: the version (pyproject, the
package, CITATION.cff, SECURITY.md, CHANGELOG), the description and topics
(pyproject, .github/repository.toml, CITATION.cff), supported Python
versions (pyproject, CI), labels (issue forms, Dependabot, settings), brand
images (SVG sources vs generated PNGs), and the wiki's navigation. Each
check below compares one such fact and reports exactly what to edit when
copies drift apart.

Run with ``nox -s consistency`` (part of the default ``nox`` run and CI).
Add a check whenever a change introduces a new fact that is restated in more
than one place: write a function returning a list of problems and decorate
it with ``@check``.

Requires Python 3.11+ (tomllib) and PyYAML.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

COMMUNITY_FILES = [
    "README.md",
    "LICENSE",
    "NOTICE",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "SUPPORT.md",
    "CITATION.cff",
    "CHANGELOG.md",
    ".github/CODEOWNERS",
    ".github/pull_request_template.md",
    ".github/ISSUE_TEMPLATE/config.yml",
]


@dataclass(frozen=True)
class Check:
    name: str
    summary: str
    run: Callable[[Repo], list[str]]


CHECKS: list[Check] = []


def check(name: str, summary: str) -> Callable[[Callable[[Repo], list[str]]], Any]:
    def register(func: Callable[[Repo], list[str]]) -> Callable[[Repo], list[str]]:
        CHECKS.append(Check(name, summary, func))
        return func

    return register


class Repo:
    """Lazy, cached access to the files the checks compare."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, relative: str) -> Path:
        return self.root / relative

    def text(self, relative: str) -> str:
        return self.path(relative).read_text(encoding="utf-8")

    def toml(self, relative: str) -> dict[str, Any]:
        import tomllib

        return tomllib.loads(self.text(relative))

    def yaml(self, relative: str) -> Any:
        import yaml

        return yaml.safe_load(self.text(relative))

    @cached_property
    def pyproject(self) -> dict[str, Any]:
        return self.toml("pyproject.toml")["project"]

    @cached_property
    def settings(self) -> dict[str, Any]:
        return self.toml(".github/repository.toml")

    @cached_property
    def citation(self) -> dict[str, Any]:
        return self.yaml("CITATION.cff")

    @cached_property
    def version(self) -> str:
        return str(self.pyproject["version"])

    @cached_property
    def workflows(self) -> dict[str, str]:
        directory = self.path(".github/workflows")
        return {p.name: p.read_text(encoding="utf-8") for p in sorted(directory.glob("*.yml"))}


def _changelog_module() -> Any:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import changelog_section
    finally:
        sys.path.pop(0)
    return changelog_section


# ------------------------------------------------------------------------ checks


@check("version", "the version lives only in pyproject; CITATION.cff agrees")
def check_version(repo: Repo) -> list[str]:
    problems = []
    init = repo.text("pdf_probe/__init__.py")
    literal = re.search(r'^__version__\s*=\s*["\']([^"\']+)', init, re.MULTILINE)
    if literal:
        problems.append(
            f"pdf_probe/__init__.py hard-codes __version__ = {literal.group(1)!r}; read it with "
            "importlib.metadata so pyproject.toml stays the only source"
        )
    elif f'version("{repo.pyproject["name"]}")' not in init:
        problems.append(
            "pdf_probe/__init__.py must set __version__ from "
            f'importlib.metadata.version("{repo.pyproject["name"]}")'
        )
    cited = str(repo.citation.get("version"))
    if cited != repo.version:
        problems.append(f"CITATION.cff version is {cited!r}, pyproject.toml is {repo.version!r}")
    return problems


@check("changelog", "CHANGELOG has [Unreleased], the current version, and compare links")
def check_changelog(repo: Repo) -> list[str]:
    changelog = _changelog_module()
    text = repo.text("CHANGELOG.md")
    versions = changelog.versions(text)
    links = changelog.link_definitions(text)
    problems = []
    if "Unreleased" not in versions:
        problems.append("CHANGELOG.md has no '## [Unreleased]' section")
    if repo.version not in versions:
        problems.append(
            f"CHANGELOG.md has no '## [{repo.version}]' section for the current version"
        )
    elif not changelog.section(text, repo.version):
        problems.append(f"CHANGELOG.md section for {repo.version} is empty")
    for version in versions:
        if version not in links:
            problems.append(f"CHANGELOG.md is missing a link definition '[{version}]: ...'")
    return problems


@check("security-policy", "SECURITY.md lists the current minor version as supported")
def check_security_policy(repo: Repo) -> list[str]:
    minor = ".".join(repo.version.split(".")[:2])
    pattern = rf"^\|\s*{re.escape(minor)}\.x\s*\|\s*✅"
    if re.search(pattern, repo.text("SECURITY.md"), re.MULTILINE):
        return []
    return [f"SECURITY.md's supported-versions table has no '| {minor}.x | ✅ |' row"]


@check("description", "pyproject, repository.toml, and CITATION.cff share one description")
def check_description(repo: Repo) -> list[str]:
    description = repo.pyproject["description"]
    problems = []
    if repo.settings["about"]["description"] != description:
        problems.append(
            "the description in .github/repository.toml [about] differs from pyproject.toml"
        )
    if repo.citation.get("abstract") != description:
        problems.append("CITATION.cff 'abstract' differs from the pyproject.toml description")
    return problems


@check("topics", "pyproject keywords are GitHub topics, and topics are valid")
def check_topics(repo: Repo) -> list[str]:
    topics = repo.settings["about"]["topics"]
    keywords = repo.pyproject.get("keywords", [])
    problems = []
    missing = sorted(set(keywords) - set(topics))
    if missing:
        problems.append(
            f"pyproject keywords missing from .github/repository.toml topics: {missing}"
        )
    if len(topics) > 20:
        problems.append(f".github/repository.toml has {len(topics)} topics; GitHub allows 20")
    invalid = [t for t in topics if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", t)]
    if invalid:
        problems.append(f"invalid topics (lowercase letters, digits, hyphens only): {invalid}")
    if sorted(repo.citation.get("keywords") or []) != sorted(keywords):
        problems.append("CITATION.cff keywords differ from pyproject.toml keywords")
    return problems


@check(
    "exit-codes", "README and the wiki's Exit-Codes page state the codes in pdf_probe/exit_codes.py"
)
def check_exit_codes(repo: Repo) -> list[str]:
    source = "pdf_probe/exit_codes.py"
    codes = dict(re.findall(r"^(EXIT_[A-Z_]+) = (\d+)$", repo.text(source), re.MULTILINE))
    names = ("EXIT_OK", "EXIT_FINDINGS", "EXIT_USAGE", "EXIT_NOT_ANALYSED")
    missing = [name for name in names if name not in codes]
    if missing:
        return [f"{source} doesn't define {', '.join(missing)}"]
    ok, findings, usage, not_analysed = (codes[name] for name in names)
    expected = {
        "README.md": [
            f"`{ok}` success",
            f"`{usage}` usage error",
            f"`{not_analysed}` the file couldn't be analysed",
            f"`{findings}` the verdict reached `--fail-on`",
        ],
        "docs/wiki/Exit-Codes.md": [
            f"| `{ok}` | Success",
            f"| `{findings}` | The verdict reached `--fail-on`",
            f"| `{usage}` | Usage error",
            f"| `{not_analysed}` | The file couldn't be analysed",
        ],
    }
    problems = []
    for relative, phrases in expected.items():
        text = " ".join(repo.text(relative).split())
        for phrase in phrases:
            if phrase not in text:
                problems.append(f"{relative} should state {phrase!r} (codes from {source})")
    return problems


@check("python-versions", "requires-python, classifiers, and the CI test matrix agree")
def check_python_versions(repo: Repo) -> list[str]:
    floor_match = re.search(r">=\s*3\.(\d+)", repo.pyproject.get("requires-python", ""))
    floor = int(floor_match.group(1)) if floor_match else None
    classified = sorted(
        int(m.group(1))
        for c in repo.pyproject.get("classifiers", [])
        if (m := re.fullmatch(r"Programming Language :: Python :: 3\.(\d+)", c))
    )
    tests = repo.yaml(".github/workflows/tests.yml")
    matrix = tests["jobs"]["test"]["strategy"]["matrix"]["python-version"]
    tested = sorted(int(str(v).split(".")[1]) for v in matrix)
    problems = []
    if floor is None:
        problems.append("pyproject.toml requires-python has no '>=3.N' floor")
    elif classified and classified[0] != floor:
        problems.append(
            f"requires-python floor is 3.{floor} but the lowest classifier is 3.{classified[0]}"
        )
    if classified != tested:
        problems.append(
            "Python classifiers in pyproject.toml "
            f"({', '.join(f'3.{v}' for v in classified)}) differ from the tests.yml matrix "
            f"({', '.join(f'3.{v}' for v in tested)})"
        )
    return problems


@check(
    "workflows",
    "every action (workflows and action.yml) is pinned to a commit SHA; every workflow sets "
    "permissions",
)
def check_workflows(repo: Repo) -> list[str]:
    problems = []
    for name, text in repo.workflows.items():
        if not re.search(r"^permissions:", text, re.MULTILINE):
            problems.append(f".github/workflows/{name} has no top-level 'permissions:'")
        for number, line in enumerate(text.splitlines(), start=1):
            match = re.search(r"uses:\s*([^\s#]+)", line)
            if not match or match.group(1).startswith("./"):
                continue
            if not re.search(r"@[0-9a-f]{40}$", match.group(1)):
                problems.append(
                    f".github/workflows/{name}:{number}: '{match.group(1)}' is not pinned to a "
                    "full commit SHA"
                )
    action = repo.root / "action.yml"
    if action.exists():
        for number, line in enumerate(action.read_text(encoding="utf-8").splitlines(), start=1):
            match = re.search(r"uses:\s*([^\s#]+)", line)
            if match and not re.search(r"@[0-9a-f]{40}$", match.group(1)):
                problems.append(
                    f"action.yml:{number}: '{match.group(1)}' is not pinned to a full SHA"
                )
    return problems


# Extras for development and the benchmark, not for users.
_INTERNAL_EXTRAS = {"dev", "bench", "holdout"}


@check("extras", "every user-facing extra is documented in the README and the wiki")
def check_extras(repo: Repo) -> list[str]:
    extras = set(repo.toml("pyproject.toml")["project"].get("optional-dependencies", {}))
    problems = []
    for extra in sorted(extras - _INTERNAL_EXTRAS):
        for relative in ("README.md", "docs/wiki/Installation.md"):
            if f"pdf-probe[{extra}]" not in repo.text(relative):
                problems.append(f"{relative} doesn't mention the extra pdf-probe[{extra}]")
    return problems


@check("readme-links", "README links and images are absolute URLs (PyPI shows the README too)")
def check_readme_links(repo: Repo) -> list[str]:
    text = repo.text("README.md")
    return [
        f"README.md links to {target!r}, which breaks on PyPI; use an absolute URL"
        for target in re.findall(r'(?:\]\(|src="|srcset="|href=")([^)"\s]+)', text)
        if not target.startswith(("https://", "http://", "mailto:", "#"))
    ]


_OPTION_PAGES = ("README.md", "docs/wiki/Usage.md", "docs/wiki/MCP-Server.md")
_DEFINED_FLAG = re.compile(r'add_argument\(\s*(?:"-\w",\s*)?"(--[\w-]+)"')


@check(
    "cli-flags", "every flag in the options tables of the README and wiki is one the CLI defines"
)
def check_cli_flags(repo: Repo) -> list[str]:
    defined = set(_DEFINED_FLAG.findall(repo.text("pdf_probe/cli.py")))
    problems = []
    for page in _OPTION_PAGES:
        if not repo.path(page).exists():
            continue
        for line in repo.text(page).splitlines():
            if not line.startswith("| `-"):
                continue
            first_cell = line.split("|")[1]
            for flag in re.findall(r"(--[\w-]+)", first_cell):
                if flag not in defined and flag != "--help":
                    problems.append(
                        f"{page} documents {flag}, which pdf_probe/cli.py doesn't define"
                    )
    return problems


@check("spotlight-default", "the docs state the CLI's --spotlight default as cli.py sets it")
def check_spotlight_default(repo: Repo) -> list[str]:
    cli = repo.text("pdf_probe/cli.py")
    if '"--spotlight"' not in cli:
        return []
    found = re.search(r'"--spotlight",\s*choices=SPOTLIGHT_MODES,\s*default="(\w+)"', cli)
    if found is None:
        return ["pdf_probe/cli.py: can't find the scan command's --spotlight default"]
    default = found.group(1)
    problems = []
    usage = repo.text("docs/wiki/Usage.md")
    row = next((line for line in usage.splitlines() if line.startswith("| `--spotlight ")), "")
    if f"Default `{default}`" not in row:
        problems.append(f"docs/wiki/Usage.md's --spotlight row doesn't say Default `{default}`")
    readme = repo.text("README.md")
    row = next((line for line in readme.splitlines() if "`--spotlight {" in line), "")
    if f"default `{default}`" not in row:
        problems.append(f"README.md's --spotlight row doesn't say default `{default}`")
    if default != "off" and "<untrusted-content id=" not in readme:
        problems.append(
            "README.md's sample Markdown has no spotlight tags, but they are the default"
        )
    return problems


@check("hidden-requests-default", "the docs state the default hidden_requests as the code sets it")
def check_hidden_requests_default(repo: Repo) -> list[str]:
    source = "pdf_probe/detectors/semantic.py"
    if not (repo.root / source).exists():
        return []
    found = re.search(r'hidden_requests: str = "(\w+)"', repo.text(source))
    if found is None:
        return [f"{source}: can't find SemanticSettings.hidden_requests' default"]
    default = found.group(1)
    problems = []
    example = repo.text("docs/policy.example.toml")
    if f'hidden_requests = "{default}"' not in example:
        problems.append(f'docs/policy.example.toml doesn\'t set hidden_requests = "{default}"')
    usage = repo.text("docs/wiki/Usage.md")
    if f"`{default}`, the default" not in usage:
        problems.append(f"docs/wiki/Usage.md doesn't say hidden_requests' default is `{default}`")
    return problems


# `none` labels benign benchmark entries; findings never carry it.
_UNREPORTED_TECHNIQUES = {"none"}


@check("coverage", "the wiki's Coverage page has one row per technique in pdf_probe/taxonomy.py")
def check_coverage(repo: Repo) -> list[str]:
    source, page = "pdf_probe/taxonomy.py", "docs/wiki/Coverage.md"
    enum = repo.text(source).split("class Technique(", 1)[-1].split("\nclass ", 1)[0]
    techniques = set(re.findall(r'^    [A-Z_]+ = "([a-z_]+)"$', enum, re.MULTILINE))
    techniques -= _UNREPORTED_TECHNIQUES
    if not techniques:
        return [f"{source} has no Technique values"]
    found = re.search(r"^## Techniques\n(.*?)(?=^## |\Z)", repo.text(page), re.M | re.S)
    if found is None:
        return [f"{page} has no '## Techniques' section"]
    section = found.group(1)
    rows = re.findall(r"^\| `([a-z_]+)` \|", section, re.MULTILINE)
    problems = [
        f"{page} has no row for technique {name!r} ({source})"
        for name in sorted(techniques - set(rows))
    ]
    problems += [
        f"{page} has a row for unknown technique {name!r}"
        for name in sorted(set(rows) - techniques)
    ]
    problems += [
        f"{page} has more than one row for {name!r}"
        for name in sorted({r for r in rows if rows.count(r) > 1})
    ]
    return problems


@check("readme-badges", "README workflow badges point at existing workflows")
def check_readme_badges(repo: Repo) -> list[str]:
    referenced = set(
        re.findall(r"actions/workflows/([\w.-]+\.ya?ml)/badge\.svg", repo.text("README.md"))
    )
    return [
        f"README.md has a badge for .github/workflows/{name}, which doesn't exist"
        for name in sorted(referenced - set(repo.workflows))
    ]


@check("brand-assets", "generated brand PNGs are up to date with their SVG sources")
def check_brand_assets(repo: Repo) -> list[str]:
    brand = repo.path("docs/brand")
    lock = brand / "assets.lock"
    if not lock.exists():
        return ["docs/brand/assets.lock is missing; run scripts/render_brand_assets.sh"]
    problems = []
    for line in lock.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        png, svg, digest = line.split()
        if not (brand / png).exists():
            problems.append(f"docs/brand/{png} is missing; run scripts/render_brand_assets.sh")
        if not (brand / svg).exists():
            problems.append(f"docs/brand/{svg} (source of {png}) is missing")
            continue
        if hashlib.sha256((brand / svg).read_bytes()).hexdigest() != digest:
            problems.append(
                f"docs/brand/{svg} changed since {png} was rendered; "
                "run scripts/render_brand_assets.sh and commit the results"
            )
    return problems


@check("wiki", "the wiki sidebar links every page, and every link resolves")
def check_wiki(repo: Repo) -> list[str]:
    wiki = repo.path("docs/wiki")
    pages = {p.stem for p in wiki.glob("*.md") if not p.stem.startswith("_")}
    linked: set[str] = set()
    for target in re.findall(r"\[\[([^\]]+)\]\]", repo.text("docs/wiki/_Sidebar.md")):
        linked.add(target.split("|")[-1].strip().replace(" ", "-"))
    problems = [
        f"docs/wiki/_Sidebar.md links to missing page '{p}'" for p in sorted(linked - pages)
    ]
    problems += [f"docs/wiki/{p}.md isn't linked from _Sidebar.md" for p in sorted(pages - linked)]
    for page in sorted(wiki.glob("*.md")):
        # GitHub doesn't turn [[...]] in code blocks into links (TOML uses [[table]]).
        text = re.sub(r"^```.*?^```", "", page.read_text(encoding="utf-8"), flags=re.S | re.M)
        for target in re.findall(r"\[\[([^\]]+)\]\]", text):
            name = target.split("|")[-1].strip().replace("\\", "").replace(" ", "-")
            if name not in pages:
                problems.append(f"docs/wiki/{page.name} links to missing page '{name}'")
    return problems


@check("labels", "labels used by issue forms and Dependabot exist in repository.toml")
def check_labels(repo: Repo) -> list[str]:
    defined = {label["name"] for label in repo.settings.get("labels", [])}
    used: dict[str, str] = {}
    for form in sorted(repo.path(".github/ISSUE_TEMPLATE").glob("*.yml")):
        for label in (repo.yaml(f".github/ISSUE_TEMPLATE/{form.name}") or {}).get("labels") or []:
            used.setdefault(label, f".github/ISSUE_TEMPLATE/{form.name}")
    dependabot = repo.yaml(".github/dependabot.yml") or {}
    for update in dependabot.get("updates", []):
        for label in update.get("labels", []):
            used.setdefault(label, ".github/dependabot.yml")
    return [
        f"label '{label}' (used in {where}) isn't defined in .github/repository.toml"
        for label, where in sorted(used.items())
        if label not in defined
    ]


@check("community-files", "community health and project files exist")
def check_community_files(repo: Repo) -> list[str]:
    return [f"{name} is missing" for name in COMMUNITY_FILES if not repo.path(name).exists()]


# -------------------------------------------------------------------------- main


@check("status-note", "README and the wiki's Home page name the current minor version")
def check_status_note(repo: Repo) -> list[str]:
    minor = ".".join(repo.version.split(".")[:2])
    problems = []
    for relative in ("README.md", "docs/wiki/Home.md"):
        path = repo.path(relative)
        if not path.exists():
            continue
        found = re.findall(r"early development \((\d+\.\d+)\.x\)", repo.text(relative))
        if found and any(version != minor for version in found):
            problems.append(
                f"{relative}'s status note says {found[0]}.x, but the version is {minor}"
            )
    return problems


@check(
    "holdout",
    "bench/README.md and bench/HOLDOUT.md state each sealed holdout round's size and date",
)
def check_holdout(repo: Repo) -> list[str]:
    lock = repo.path("bench/corpora/holdout.lock")
    if not lock.exists():
        return []
    data = repo.toml("bench/corpora/holdout.lock")
    rounds = {str(number): item for number, item in data.get("round", {}).items()}
    problems = []
    for number, item in sorted(rounds.items()):
        entries = [
            int(pin["entries"])
            for pin in data.get("manifest", {}).values()
            if str(pin.get("round")) == number
        ]
        total = f"{sum(entries):,}"
        sealed = str(item.get("sealed", ""))
        for relative in ("bench/README.md", "bench/HOLDOUT.md"):
            text = " ".join(repo.text(relative).split())
            if f"sealed on {sealed}" not in text and f"Sealed:** {sealed}" not in text:
                problems.append(f"{relative} doesn't give round {number}'s seal date ({sealed})")
            if not re.search(rf"\b{re.escape(total)} (documents|entries)\b", text):
                problems.append(
                    f"{relative} doesn't give round {number}'s size ({total} documents)"
                )
    return problems


_SBOM = "pdf_probe-X.Y.Z.cdx.json"


@check(
    "release-files",
    "SECURITY.md names the files a release publishes and the Python that rebuilds them",
)
def check_release_files(repo: Repo) -> list[str]:
    release = repo.workflows.get("release.yml")
    if release is None or "release/" not in release:
        return []
    security = " ".join(repo.text("SECURITY.md").split())
    noxfile = repo.text("noxfile.py")
    problems = []
    if not re.search(r'release" ?\) ?/ ?f"pdf_probe-\{[^}]+\}\.cdx\.json"', noxfile):
        problems.append(f"noxfile.py's package session doesn't write release/{_SBOM}")
    if "release/SHA256SUMS" not in noxfile:
        problems.append("noxfile.py's package session doesn't write release/SHA256SUMS")
    if not re.search(r"sbom-path: release/pdf_probe-\$\{\{[^}]+\}\}\.cdx\.json", release):
        problems.append(f"release.yml doesn't attest release/{_SBOM}")
    if not re.search(r"gh release create .*\brelease/\*", release):
        problems.append("release.yml doesn't upload release/* to the GitHub Release")
    for name in ("SHA256SUMS", _SBOM):
        if f"`{name}`" not in security:
            problems.append(f"SECURITY.md doesn't name `{name}`, which every release publishes")
    python = re.search(r"python-version: '(\d+\.\d+)'", release)
    if python and f"Python {python.group(1)}" not in security:
        problems.append(
            f"SECURITY.md doesn't say a rebuild needs Python {python.group(1)}, "
            "which release.yml builds with"
        )
    return problems


_IMAGE_FILES = ("README.md", "SECURITY.md", "CHANGELOG.md", "CONTRIBUTING.md")


@check(
    "container",
    "the container image's name, labels, Python and user agree with the repository and docs",
)
def check_container(repo: Repo) -> list[str]:
    dockerfile = repo.path("Dockerfile")
    if not dockerfile.exists():
        return []
    text = dockerfile.read_text(encoding="utf-8")
    slug = str(repo.settings["repository"])
    image = f"ghcr.io/{slug.lower()}"
    problems = []
    source = re.search(r'org\.opencontainers\.image\.source="([^"]*)"', text)
    if not source or source.group(1) != f"https://github.com/{slug}":
        problems.append(f"Dockerfile's image.source label isn't https://github.com/{slug}")
    description = re.search(r'org\.opencontainers\.image\.description="([^"]*)"', text)
    if not description or description.group(1) != repo.pyproject["description"]:
        problems.append("Dockerfile's image.description label differs from pyproject's")
    python = re.search(r"python:3\.(\d+)-", text)
    classified = {
        m.group(1)
        for c in repo.pyproject.get("classifiers", [])
        if (m := re.fullmatch(r"Programming Language :: Python :: 3\.(\d+)", c))
    }
    if not python or python.group(1) not in classified:
        problems.append("Dockerfile's base image isn't a Python version pyproject classifies")
    release = repo.workflows.get("release.yml", "")
    if f"IMAGE: {image}\n" not in release:
        problems.append(f"release.yml doesn't publish {image}")
    for workflow, content in repo.workflows.items():
        for named in re.findall(r"IMAGE: (\S+)", content):
            if named != image:
                problems.append(f".github/workflows/{workflow} publishes {named}, not {image}")
    documents = [
        *_IMAGE_FILES,
        *(f"docs/wiki/{p.name}" for p in repo.path("docs/wiki").glob("*.md")),
    ]
    for relative in documents:
        if not repo.path(relative).exists():
            continue
        for named in set(re.findall(r"ghcr\.io/[\w.-]+/[\w.-]+", repo.text(relative))):
            if named != image:
                problems.append(f"{relative} names the image {named}, not {image}")
    if image not in repo.text("README.md"):
        problems.append(f"README.md doesn't mention the container image {image}")
    user = re.search(r"^USER (\d+)", text, re.MULTILINE)
    installation = repo.path("docs/wiki/Installation.md")
    if (
        user
        and installation.exists()
        and f"uid {user.group(1)}" not in repo.text("docs/wiki/Installation.md")
    ):
        problems.append(f"docs/wiki/Installation.md doesn't give the image's uid ({user.group(1)})")
    return problems


@check("unread-notes", "the 'not read' notes the docs quote are ones pdf-probe writes and detects")
def check_unread_notes(repo: Repo) -> list[str]:
    content, model = repo.path("pdf_probe/content.py"), repo.path("pdf_probe/model.py")
    if not content.exists() or not model.exists():
        return []
    notes = set(
        re.findall(r'^UNREAD(?:_PAGE)?_NOTE = "([^"]+)"', repo.text("pdf_probe/content.py"), re.M)
    )
    vocabulary = re.search(
        r"^ANNOTATION_WORDS = \{(.*?)^\}", repo.text("pdf_probe/model.py"), re.M | re.S
    )
    words = re.findall(r':\s*"([^"]+)"', vocabulary.group(1)) if vocabulary else []
    notes |= {
        f"{'an' if w[0] in 'aeiou' else 'a'} {w} here, not read." for w in [*words, "annotation"]
    }
    problems = []
    pages = [
        "README.md",
        *(f"docs/wiki/{p.name}" for p in sorted(repo.path("docs/wiki").glob("*.md"))),
    ]
    for relative in pages:
        text = " ".join(repo.text(relative).split())
        for quoted in re.findall(r"pdf-probe: ([a-z][^`>]*?not read\.)", text):
            if quoted not in notes:
                problems.append(
                    f"{relative} quotes the note 'pdf-probe: {quoted}', which pdf-probe doesn't "
                    "write (see UNREAD_NOTE, UNREAD_PAGE_NOTE and ANNOTATION_WORDS)"
                )
    rules = repo.path("pdf_probe/rules/common.toml")
    if rules.exists():
        patterns = [
            rule["pattern"]
            for rule in repo.toml("pdf_probe/rules/common.toml").get("rule", [])
            if "not read" in rule.get("pattern", "")
        ]
        for note in sorted(notes):
            if not any(re.search(pattern, f"pdf-probe: {note}", re.I) for pattern in patterns):
                problems.append(
                    "no imitation rule in pdf_probe/rules/common.toml matches "
                    f"'pdf-probe: {note}'; a document could forge it unnoticed"
                )
    return problems


@check("comparison", "docs/wiki/Comparison.md is what `python -m bench comparison` generates")
def check_comparison(repo: Repo) -> list[str]:
    generator = repo.path("bench/comparison.py")
    if not generator.exists():
        return []
    spec = importlib.util.spec_from_file_location("_comparison", generator)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    try:
        spec.loader.exec_module(module)
        expected = module.render(repo.root)
    except module.ComparisonError as exc:
        return [f"bench comparison can't render the page: {exc}"]
    finally:
        sys.modules.pop(spec.name, None)
    page = repo.path("docs/wiki/Comparison.md")
    if not page.exists():
        return ["docs/wiki/Comparison.md is missing; run `python -m bench comparison`"]
    if page.read_text(encoding="utf-8") != expected:
        return [
            "docs/wiki/Comparison.md differs from what its sources give; edit "
            "bench/comparison.toml (not the page) and run `python -m bench comparison`"
        ]
    return []


def run_checks(root: Path) -> dict[str, list[str]]:
    repo = Repo(root)
    results: dict[str, list[str]] = {}
    for item in CHECKS:
        try:
            results[item.name] = item.run(repo)
        except (FileNotFoundError, KeyError) as exc:
            results[item.name] = [f"couldn't run: {type(exc).__name__}: {exc}"]
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--list-checks", action="store_true", help="list checks and exit")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.list_checks:
        for item in CHECKS:
            print(f"{item.name:<16} {item.summary}")
        return 0

    results = run_checks(args.root)
    failed = 0
    for item in CHECKS:
        problems = results[item.name]
        print(f"{'✗' if problems else '✓'} {item.name}: {item.summary}")
        for problem in problems:
            print(f"    - {problem}")
        failed += bool(problems)
    if failed:
        print(f"\n{failed} check(s) failed. Fix the files named above (see D-015).")
        return 1
    print(f"\nAll {len(CHECKS)} consistency checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
