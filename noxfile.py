import tomllib
from pathlib import Path

import nox

nox.options.sessions = ["tests", "lint", "typecheck", "licenses", "consistency", "bench_guard"]


@nox.session
def tests(session):
    session.install("-e", ".[dev,bench]")
    session.env["PYTHONWARNDEFAULTENCODING"] = "1"
    session.run("pytest", "tests/", "--cov=pdf_probe", "--cov-report=term-missing")


@nox.session
def lint(session):
    """Run every pre-commit hook (formatting, linting, workflow checks) on all files."""
    session.install("pre-commit")
    session.run("pre-commit", "run", "--all-files", "--show-diff-on-failure")


@nox.session
def typecheck(session):
    """Run mypy over the packages listed in [tool.mypy] in pyproject."""
    session.install("-e", ".[dev,bench]")
    session.run("mypy")


@nox.session
def format(session):
    """Apply the auto-fixing hooks (black, ruff --fix, whitespace) to all files."""
    session.install("pre-commit")
    session.run("pre-commit", "run", "--all-files", success_codes=[0, 1])


@nox.session
def licenses(session):
    """Check the runtime dependency closure against licenses.toml (D-003)."""
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    policy = tomllib.loads(Path("licenses.toml").read_text(encoding="utf-8"))["policy"]
    extras = sorted(
        set(pyproject["project"].get("optional-dependencies", {}))
        - set(policy.get("excluded_extras", []))
    )
    target = f".[{','.join(extras)}]" if extras else "."
    session.install(target, "packaging")
    session.run("python", "scripts/check_licenses.py")


@nox.session
def consistency(session):
    """Check that public-facing facts agree across files (D-015)."""
    session.install("pyyaml")
    session.run("python", "scripts/check_repo_consistency.py")


@nox.session
def bench_guard(session):
    """Check synthetic dev-split detection against bench/guard.toml (D-011)."""
    session.install("-e", ".[dev,bench]")
    session.env["PYTHONWARNDEFAULTENCODING"] = "1"
    session.run("python", "-m", "bench", "guard")
