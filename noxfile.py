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
    """Check dev-split detection (synthetic, paraphrase, human-written) against bench/guard.toml
    (D-011). Downloads the human-written corpus's pinned datasets once."""
    session.install("-e", ".[dev,bench]")
    session.env["PYTHONWARNDEFAULTENCODING"] = "1"
    session.run("python", "-m", "bench", "guard")


@nox.session
def package(session):
    """Build the sdist and wheel twice and check the builds are identical (D-039),
    check them as PyPI would, smoke-test the wheel in a fresh environment, and write
    the release's SBOM and SHA256SUMS to release/ (what the release workflow
    publishes). Files are dated by the commit, so a tag rebuilds byte for byte."""
    import os
    import shutil
    import tempfile

    session.install("build==1.6.1", "twine>=6", "cyclonedx-bom==9.0.2")
    session.env["PIP_CONSTRAINT"] = str(Path("build-constraints.txt").resolve())
    session.env["SOURCE_DATE_EPOCH"] = (
        os.environ.get("SOURCE_DATE_EPOCH")
        or session.run("git", "log", "-1", "--format=%ct", external=True, silent=True).strip()
    )
    for folder in ("dist", "release"):
        shutil.rmtree(folder, ignore_errors=True)
    with tempfile.TemporaryDirectory() as again:
        session.run("python", "-m", "build", "--outdir", "dist")
        session.run("python", "-m", "build", "--outdir", again)
        session.run("python", "scripts/release_files.py", "compare", "dist", again)
    built = sorted(str(p) for p in Path("dist").iterdir())
    session.run("twine", "check", "--strict", *built)

    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    sbom = Path("release") / f"pdf_probe-{project['version']}.cdx.json"
    sbom.parent.mkdir()
    wheel = next(Path("dist").glob("*.whl"))
    with tempfile.TemporaryDirectory() as folder:
        # Without pip, so the SBOM lists pdf-probe's dependency closure and nothing else.
        venv = Path(folder) / "venv"
        session.run("python", "-m", "venv", "--without-pip", str(venv))
        bin_dir = venv / ("Scripts" if (venv / "Scripts").exists() else "bin")
        python = bin_dir / "python"
        session.run(
            "python", "-m", "pip", "--python", str(python), "install", "--quiet", str(wheel)
        )
        session.run(str(bin_dir / "pdf-probe"), "--version", external=True)
        session.run(str(bin_dir / "pdf-probe"), "doctor", external=True)
        session.run(
            "cyclonedx-py", "environment", "--pyproject", "pyproject.toml",
            "--mc-type", "application", "--output-reproducible", "--of", "JSON",
            "-o", str(sbom), str(python),
        )  # fmt: skip
    session.run("python", "scripts/release_files.py", "serial", str(sbom), str(wheel))
    session.run(
        "python", "scripts/release_files.py", "checksums", *built, str(sbom),
        "-o", "release/SHA256SUMS",
    )  # fmt: skip


@nox.session
def fuzz(session):
    """Fuzz the analysis with mutated PDFs (scripts/fuzz.py); not a default
    session. Pass options after `--`, e.g. `nox -s fuzz -- --seconds 600 --seed 3`."""
    session.install("-e", ".[dev,bench]")
    session.env["PYTHONWARNDEFAULTENCODING"] = "1"
    session.run("python", "scripts/fuzz.py", *(session.posargs or ["--seconds", "120"]))
