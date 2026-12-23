from pathlib import Path

import nox
import tomllib

nox.options.sessions = ["tests", "lint", "licenses"]


@nox.session
def tests(session):
    session.install("-e", ".[dev]")
    session.run("pytest", "tests/", "--cov=pdf_probe", "--cov-report=term-missing")


@nox.session
def lint(session):
    session.install("-e", ".[dev]")
    session.run("black", "--check", "pdf_probe", "tests", "scripts", "noxfile.py")
    session.run("ruff", "check", "pdf_probe", "tests", "scripts", "noxfile.py")


@nox.session
def format(session):
    session.install("-e", ".[dev]")
    session.run("black", "pdf_probe", "tests", "scripts", "noxfile.py")
    session.run("ruff", "check", "--fix", "pdf_probe", "tests", "scripts", "noxfile.py")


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
