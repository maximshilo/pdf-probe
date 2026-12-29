"""Unit tests for scripts/check_repo_consistency.py (D-015 drift detection)."""

from __future__ import annotations

import hashlib
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

pytest.importorskip("tomllib")
pytest.importorskip("yaml")

SHA = "0123456789abcdef0123456789abcdef01234567"


def write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip(), encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A minimal repository where every fact agrees."""
    write(
        tmp_path,
        "pyproject.toml",
        """
        [project]
        name = "demo"
        version = "1.2.3"
        description = "A demo."
        keywords = ["pdf"]
        requires-python = ">=3.11"
        classifiers = [
            "Programming Language :: Python :: 3.11",
            "Programming Language :: Python :: 3.12",
        ]
    """,
    )
    write(
        tmp_path,
        "pdf_probe/exit_codes.py",
        "EXIT_OK = 0\nEXIT_FINDINGS = 1\nEXIT_USAGE = 2\nEXIT_NOT_ANALYSED = 3\n",
    )
    write(
        tmp_path,
        "docs/wiki/Exit-Codes.md",
        """
        | Code | Meaning |
        |---|---|
        | `0` | Success. |
        | `1` | The verdict reached `--fail-on`. |
        | `2` | Usage error. |
        | `3` | The file couldn't be analysed. |
        """,
    )
    write(
        tmp_path,
        "pdf_probe/__init__.py",
        'from importlib.metadata import version\n__version__ = version("demo")\n',
    )
    write(
        tmp_path,
        "CITATION.cff",
        """
        cff-version: 1.2.0
        title: demo
        version: 1.2.3
        abstract: "A demo."
        keywords: [pdf]
    """,
    )
    write(
        tmp_path,
        "CHANGELOG.md",
        """
        # Changelog

        ## [Unreleased]

        ## [1.2.3] - 2026-01-01

        - Something.

        [Unreleased]: https://example.com/compare/v1.2.3...HEAD
        [1.2.3]: https://example.com/releases/tag/v1.2.3
    """,
    )
    write(tmp_path, "SECURITY.md", "| Version | Supported |\n|---|---|\n| 1.2.x   | ✅ |\n")
    write(
        tmp_path,
        ".github/repository.toml",
        """
        repository = "o/r"
        [about]
        description = "A demo."
        topics = ["pdf", "python"]
        [[labels]]
        name = "bug"
        color = "ffffff"
        [[labels]]
        name = "dependencies"
        color = "ffffff"
    """,
    )
    write(
        tmp_path,
        ".github/workflows/tests.yml",
        f"""
        name: Tests
        on: push
        permissions:
          contents: read
        jobs:
          test:
            runs-on: ubuntu-latest
            strategy:
              matrix:
                python-version: ['3.11', '3.12']
            steps:
              - uses: actions/checkout@{SHA} # v1
    """,
    )
    write(
        tmp_path,
        "README.md",
        "![Tests](https://github.com/o/r/actions/workflows/tests.yml/badge.svg)\n"
        "Exit codes: `0` success, `2` usage error,\n`3` the file couldn't be analysed.\n"
        "`1` the verdict reached `--fail-on`.\n",
    )
    write(tmp_path, "docs/brand/logo.svg", "<svg/>\n")
    write(tmp_path, "docs/brand/logo.png", "png")
    digest = hashlib.sha256((tmp_path / "docs/brand/logo.svg").read_bytes()).hexdigest()
    write(tmp_path, "docs/brand/assets.lock", f"# header\nlogo.png logo.svg {digest}\n")
    write(tmp_path, "docs/wiki/Home.md", "See [[Usage]].\n")
    write(
        tmp_path,
        "docs/wiki/Usage.md",
        "Back to [[Start|Home]].\n\n"
        "| Option | Meaning |\n|---|---|\n| `-o`, `--output PATH` | Where. |\n",
    )
    write(
        tmp_path,
        "pdf_probe/cli.py",
        'parser.add_argument("-o", "--output", metavar="PATH")\n',
    )
    write(
        tmp_path,
        "docs/wiki/_Sidebar.md",
        "- [[Home]]\n- [[Usage]]\n- [[Exit-Codes]]\n- [[Coverage]]\n",
    )
    write(
        tmp_path,
        "pdf_probe/taxonomy.py",
        """
        class Technique(StrEnum):
            WHITE_TEXT = "white_text"
            NONE = "none"


        class Channel(StrEnum):
            BODY = "body"
        """,
    )
    write(
        tmp_path,
        "docs/wiki/Coverage.md",
        """
        ## Techniques

        | Technique | How |
        |---|---|
        | `white_text` | Rendering. |

        ## Channels

        | `body` | Page text. |
        """,
    )
    write(tmp_path, ".github/ISSUE_TEMPLATE/bug.yml", "name: Bug\nlabels: [bug]\nbody: []\n")
    write(tmp_path, ".github/ISSUE_TEMPLATE/config.yml", "blank_issues_enabled: false\n")
    write(tmp_path, ".github/dependabot.yml", "version: 2\nupdates:\n  - labels: [dependencies]\n")
    for name in [
        "LICENSE",
        "NOTICE",
        "CODE_OF_CONDUCT.md",
        "CONTRIBUTING.md",
        "SUPPORT.md",
        ".github/CODEOWNERS",
        ".github/pull_request_template.md",
    ]:
        write(tmp_path, name, "x\n")
    return tmp_path


@pytest.fixture
def consistency(load_script):
    return load_script("check_repo_consistency")


def failing(consistency, root: Path) -> set:
    return {name for name, problems in consistency.run_checks(root).items() if problems}


def replace(root: Path, relative: str, old: str, new: str) -> None:
    path = root / relative
    text = path.read_text(encoding="utf-8")
    assert old in text, f"fixture text {old!r} not found in {relative}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_consistent_repository_passes(consistency, repo):
    assert failing(consistency, repo) == set()


def _append(repo: Path, relative: str, text: str) -> None:
    path = repo / relative
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda r: _append(r, "README.md", "\nSee [the licence](LICENSE).\n"), "readme-links"),
        (
            lambda r: _append(r, "pyproject.toml", "\n[project.optional-dependencies]\nmcp = []\n"),
            "extras",
        ),
        (
            lambda r: write(
                r, "action.yml", "runs:\n  steps:\n    - uses: actions/setup-python@v6\n"
            ),
            "workflows",
        ),
        (
            lambda r: replace(
                r, "pdf_probe/taxonomy.py", '    NONE = "none"', '    TINY_FONT = "tiny_font"'
            ),
            "coverage",
        ),
        (lambda r: replace(r, "docs/wiki/Coverage.md", "`white_text`", "`whit_text`"), "coverage"),
        (lambda r: replace(r, "docs/wiki/Coverage.md", "## Techniques", "## Methods"), "coverage"),
        (
            lambda r: replace(
                r,
                "docs/wiki/Coverage.md",
                "## Channels",
                "| `white_text` | Again. |\n\n## Channels",
            ),
            "coverage",
        ),
    ],
)
def test_newer_checks_report_their_drift(consistency, repo, mutate, expected):
    mutate(repo)
    assert expected in failing(consistency, repo)


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda r: replace(r, "CITATION.cff", "version: 1.2.3", "version: 1.2.2"), "version"),
        (
            lambda r: write(r, "pdf_probe/__init__.py", '__version__ = "1.2.3"\n'),
            "version",
        ),
        (
            lambda r: replace(r, "pdf_probe/__init__.py", 'version("demo")', 'version("other")'),
            "version",
        ),
        (
            lambda r: replace(
                r, "CHANGELOG.md", "## [1.2.3] - 2026-01-01", "## [1.2.2] - 2026-01-01"
            ),
            "changelog",
        ),
        (
            lambda r: replace(
                r, "CHANGELOG.md", "[1.2.3]: https://example.com/releases/tag/v1.2.3\n", ""
            ),
            "changelog",
        ),
        (lambda r: replace(r, "SECURITY.md", "1.2.x", "1.1.x"), "security-policy"),
        (
            lambda r: replace(
                r, ".github/repository.toml", 'description = "A demo."', 'description = "Old."'
            ),
            "description",
        ),
        (
            lambda r: replace(r, ".github/repository.toml", '["pdf", "python"]', '["python"]'),
            "topics",
        ),
        (lambda r: replace(r, ".github/repository.toml", '"python"]', '"Python Tools"]'), "topics"),
        (
            lambda r: replace(
                r, ".github/workflows/tests.yml", "['3.11', '3.12']", "['3.11', '3.12', '3.13']"
            ),
            "python-versions",
        ),
        (
            lambda r: replace(r, ".github/workflows/tests.yml", f"checkout@{SHA}", "checkout@v4"),
            "workflows",
        ),
        (
            lambda r: replace(
                r, ".github/workflows/tests.yml", "permissions:\n  contents: read\n", ""
            ),
            "workflows",
        ),
        (lambda r: replace(r, "README.md", "tests.yml", "missing.yml"), "readme-badges"),
        (lambda r: write(r, "docs/brand/logo.svg", "<svg>edited</svg>\n"), "brand-assets"),
        (lambda r: (r / "docs/brand/logo.png").unlink(), "brand-assets"),
        (lambda r: replace(r, "docs/wiki/_Sidebar.md", "- [[Usage]]\n", ""), "wiki"),
        (lambda r: replace(r, "docs/wiki/Home.md", "[[Usage]]", "[[Missing-Page]]"), "wiki"),
        (
            lambda r: replace(r, ".github/ISSUE_TEMPLATE/bug.yml", "[bug]", "[not-a-label]"),
            "labels",
        ),
        (lambda r: (r / "SUPPORT.md").unlink(), "community-files"),
        (
            lambda r: replace(
                r, "pdf_probe/exit_codes.py", "EXIT_NOT_ANALYSED = 3", "EXIT_NOT_ANALYSED = 4"
            ),
            "exit-codes",
        ),
        (lambda r: replace(r, "README.md", "`2` usage error", "`2` bad usage"), "exit-codes"),
        (
            lambda r: replace(r, "docs/wiki/Usage.md", "`--output PATH`", "`--out PATH`"),
            "cli-flags",
        ),
        (
            lambda r: replace(
                r, "docs/wiki/Exit-Codes.md", "| `1` | The verdict reached", "| `1` | Findings"
            ),
            "exit-codes",
        ),
    ],
)
def test_each_drift_is_reported_by_its_check(consistency, repo, mutate, expected):
    mutate(repo)
    assert failing(consistency, repo) == {expected}


def test_the_status_note_must_name_the_current_minor(consistency, repo):
    write(
        repo,
        "docs/wiki/Home.md",
        "See [[Usage]].\n> **Project status:** early development (1.2.x).\n",
    )
    assert failing(consistency, repo) == set()

    write(
        repo,
        "docs/wiki/Home.md",
        "See [[Usage]].\n> **Project status:** early development (1.1.x).\n",
    )
    assert failing(consistency, repo) == {"status-note"}


def test_the_holdout_size_and_date_must_match_the_lock(consistency, repo):
    write(
        repo,
        "bench/corpora/holdout.lock",
        '[round."1"]\nsealed = "2026-12-24"\nstatus = "seen"\n'
        '[round."2"]\nsealed = "2026-12-27"\nstatus = "sealed"\n'
        '[manifest."holdout-a.jsonl"]\nround = 1\nsha256 = "x"\nentries = 1000\n'
        '[manifest."holdout-b.jsonl"]\nround = 1\nsha256 = "y"\nentries = 184\n'
        '[manifest."holdout-c.jsonl"]\nround = 2\nsha256 = "z"\nentries = 760\n',
    )
    write(
        repo,
        "bench/README.md",
        "Round 1, sealed on 2026-12-24 (1,184 documents); round 2, sealed on\n"
        "2026-12-27 (760 documents).\n",
    )
    write(
        repo,
        "bench/HOLDOUT.md",
        "- **Sealed:** 2026-12-24, over three\nmanifests (1,184 entries).\n"
        "- **Sealed:** 2026-12-27, in round 2 (760 documents).\n",
    )
    assert failing(consistency, repo) == set()

    replace(repo, "bench/README.md", "1,184", "1,183")
    assert failing(consistency, repo) == {"holdout"}
    replace(repo, "bench/README.md", "1,183", "1,184")
    replace(repo, "bench/HOLDOUT.md", "760", "761")
    assert failing(consistency, repo) == {"holdout"}


def test_wiki_links_in_code_blocks_and_escaped_table_links_are_handled(consistency, repo):
    write(
        repo,
        "docs/wiki/Usage.md",
        "| a | [[Back\\|Home]] |\n\n```toml\n[[rule]]\nid = 'x'\n```\n",
    )
    assert failing(consistency, repo) == set()


def test_real_repository_is_consistent(consistency):
    results = consistency.run_checks(Path(__file__).resolve().parents[2])
    assert {name: p for name, p in results.items() if p} == {}


def _with_release_files(repo: Path) -> None:
    write(
        repo,
        ".github/workflows/release.yml",
        f"""
        name: Release
        on: push
        permissions: {{}}
        jobs:
          release:
            runs-on: ubuntu-latest
            steps:
              - uses: actions/setup-python@{SHA} # v1
                with:
                  python-version: '3.12'
              - run: nox -s package
              - uses: actions/attest-sbom@{SHA} # v1
                with:
                  subject-path: dist/*
                  sbom-path: release/pdf_probe-${{{{ steps.version.outputs.version }}}}.cdx.json
              - run: gh release create "$TAG" dist/* release/* --verify-tag
    """,
    )
    write(
        repo,
        "noxfile.py",
        """
        sbom = Path("release") / f"pdf_probe-{project['version']}.cdx.json"
        session.run("python", "checksums", "-o", "release/SHA256SUMS")
    """,
    )
    _append(
        repo,
        "SECURITY.md",
        "\nReleases carry `SHA256SUMS` and `pdf_probe-X.Y.Z.cdx.json`. Rebuild with\n"
        "Python 3.12.\n",
    )


def test_release_files_agree(consistency, repo):
    _with_release_files(repo)
    assert failing(consistency, repo) == set()


@pytest.mark.parametrize(
    "relative, old, new",
    [
        ("SECURITY.md", "`SHA256SUMS`", "checksums"),
        ("SECURITY.md", "`pdf_probe-X.Y.Z.cdx.json`", "an SBOM"),
        ("SECURITY.md", "Python 3.12", "Python 3.11"),
        (".github/workflows/release.yml", "dist/* release/*", "dist/*"),
        (".github/workflows/release.yml", "release/pdf_probe-", "release/sbom-"),
        ("noxfile.py", "release/SHA256SUMS", "release/sums.txt"),
        ("noxfile.py", 'f"pdf_probe-', 'f"sbom-'),
    ],
)
def test_release_file_drift_is_reported(consistency, repo, relative, old, new):
    _with_release_files(repo)
    replace(repo, relative, old, new)
    assert failing(consistency, repo) == {"release-files"}


def _with_container(repo: Path) -> None:
    write(
        repo,
        "Dockerfile",
        """
        ARG PYTHON=python:3.12-slim-trixie@sha256:abc
        FROM ${PYTHON}
        USER 10001:10001
        LABEL org.opencontainers.image.source="https://github.com/o/r" \\
              org.opencontainers.image.description="A demo."
        ENTRYPOINT ["demo"]
    """,
    )
    write(
        repo,
        ".github/workflows/release.yml",
        """
        name: Release
        on: push
        permissions: {}
        jobs:
          image:
            runs-on: ubuntu-latest
            env:
              IMAGE: ghcr.io/o/r
            steps: []
    """,
    )
    _append(repo, "README.md", "\nOr run the image `ghcr.io/o/r`.\n")
    write(repo, "docs/wiki/Installation.md", "Run `ghcr.io/o/r` (uid 10001).\n")
    _append(repo, "docs/wiki/_Sidebar.md", "- [[Installation]]\n")


def test_container_facts_agree(consistency, repo):
    _with_container(repo)
    assert failing(consistency, repo) == set()


@pytest.mark.parametrize(
    "relative, old, new",
    [
        ("Dockerfile", "github.com/o/r", "github.com/o/other"),
        ("Dockerfile", 'description="A demo."', 'description="Old."'),
        ("Dockerfile", "python:3.12", "python:3.14"),
        (".github/workflows/release.yml", "IMAGE: ghcr.io/o/r", "IMAGE: ghcr.io/o/other"),
        ("README.md", "`ghcr.io/o/r`", "the image"),
        ("docs/wiki/Installation.md", "`ghcr.io/o/r`", "`ghcr.io/o/old`"),
        ("docs/wiki/Installation.md", "uid 10001", "uid 1000"),
        (".github/workflows/tests.yml", "jobs:", "env:\n  IMAGE: ghcr.io/o/old\njobs:"),
    ],
)
def test_container_drift_is_reported(consistency, repo, relative, old, new):
    _with_container(repo)
    replace(repo, relative, old, new)
    assert failing(consistency, repo) == {"container"}


def test_a_hand_edited_comparison_page_is_reported(consistency, repo):
    import importlib.util
    import shutil
    import sys

    root = Path(__file__).resolve().parents[2]
    (repo / "bench").mkdir()
    shutil.copy(root / "bench/comparison.py", repo / "bench/comparison.py")
    write(repo, "bench/tools.toml", "[tools]\n")
    write(
        repo,
        "bench/comparison.toml",
        """
        intro = "Intro."
        behind_intro = "Behind:"

        [[tools]]
        name = "pdf-probe"
        what = "Ours."
        weaknesses = ["Weak."]
    """,
    )
    replace(repo, "pyproject.toml", 'name = "demo"\n', 'name = "demo"\nlicense = "Apache-2.0"\n')
    _append(repo, "docs/wiki/_Sidebar.md", "- [[Comparison]]\n")
    assert "comparison" in failing(consistency, repo)  # no page yet

    spec = importlib.util.spec_from_file_location("_generator", repo / "bench/comparison.py")
    generator = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = generator
    try:
        spec.loader.exec_module(generator)
        generator.write(repo)
    finally:
        sys.modules.pop(spec.name)
    assert failing(consistency, repo) == set()

    _append(repo, "docs/wiki/Comparison.md", "\nA hand-written claim.\n")
    assert failing(consistency, repo) == {"comparison"}


def _notes(repo: Path) -> None:
    write(
        repo,
        "pdf_probe/content.py",
        'UNREAD_NOTE = "drawn text or handwriting here, not read."\n'
        'UNREAD_PAGE_NOTE = "this page shows pictures or drawings, not read."\n',
    )
    write(repo, "pdf_probe/model.py", 'ANNOTATION_WORDS = {\n    "stamp": "stamp",\n}\n')
    write(
        repo,
        "pdf_probe/rules/common.toml",
        "[[rule]]\nid = \"note\"\npattern = '''pdf-probe\\s*:\\s*([\\w ,-]{1,60} here|this page "
        "shows pictures or drawings), not read'''\n",
    )


def test_quoted_unread_notes_agree(consistency, repo):
    _notes(repo)
    _append(repo, "docs/wiki/Home.md", "\n`> pdf-probe: a stamp here,\n  not read.`\n")
    assert "unread-notes" not in failing(consistency, repo)


def test_a_note_pdf_probe_doesnt_write_is_reported(consistency, repo):
    _notes(repo)
    _append(repo, "docs/wiki/Home.md", "\n`> pdf-probe: drawn text here, not read.`\n")
    problems = consistency.run_checks(repo)["unread-notes"]
    assert problems and "drawn text here, not read." in problems[0]


def test_a_note_no_imitation_rule_catches_is_reported(consistency, repo):
    _notes(repo)
    replace(repo, "pdf_probe/rules/common.toml", "[\\w ,-]{1,60} here|", "")
    problems = consistency.run_checks(repo)["unread-notes"]
    assert any("a stamp here" in problem for problem in problems)


def test_the_spotlight_default_must_match_the_docs(consistency, repo: Path) -> None:
    write(
        repo,
        "pdf_probe/cli.py",
        'parser.add_argument("-o", "--output", metavar="PATH")\n'
        'parser.add_argument(\n    "--spotlight",\n'
        '    choices=SPOTLIGHT_MODES,\n    default="delimit",\n)\n',
    )
    _append(
        repo,
        "docs/wiki/Usage.md",
        "| `--spotlight {off,delimit}` | Mark it. Default `delimit`. |\n",
    )
    _append(
        repo,
        "README.md",
        "\n| `--spotlight {delimit,off}` | Mark it (default `delimit`). |\n\n"
        '<untrusted-content id="x">\n',
    )
    assert "spotlight-default" not in failing(consistency, repo)
    replace(repo, "docs/wiki/Usage.md", "Default `delimit`", "Default `off`")
    assert "spotlight-default" in failing(consistency, repo)
