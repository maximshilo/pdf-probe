"""Installing the competing detectors: `python -m bench tools install|list`.

Each tool gets its own virtualenv under `bench/.cache/tools/<name>/`, built
from the pins in `bench/tools.toml` (with `uv` when it's available, which
can also provide the Python version a tool needs). A tool that fails to
install is reported and marked unavailable; the benchmark then skips it
instead of failing.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from bench import BENCH_DIR
from bench.adapters.venv_tool import (
    ENTRY_POINT_SHIM,
    INSTALLED_FILE,
    TOOLS_DIR,
    resolve_env,
    venv_bin,
)

TOOLS_TOML = BENCH_DIR / "tools.toml"

Runner = Callable[..., subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class ToolPin:
    name: str
    requirement: str
    distribution: str
    python: str
    license: str
    homepage: str
    constraints: tuple[str, ...] = ()
    post_install: tuple[tuple[str, ...], ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    kind: str = "detector"
    """`detector` (scanned by `run`) or `converter` (PDF to Markdown, for `quality`)."""


def load_pins(path: Path = TOOLS_TOML) -> list[ToolPin]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    pins = []
    for name, fields in data["tools"].items():
        post_install = tuple(tuple(step) for step in fields.pop("post_install", []))
        constraints = tuple(fields.pop("constraints", []))
        pins.append(
            ToolPin(name=name, constraints=constraints, post_install=post_install, **fields)
        )
    return pins


def _run(command: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=1800,
        env=env,
    )


def install(pin: ToolPin, tools_dir: Path = TOOLS_DIR, *, run: Runner = _run) -> tuple[bool, str]:
    """(Re)build `pin`'s virtualenv. Returns (success, message).

    Never raises for a failed install (a step that times out, a missing
    interpreter, unreadable probe output): the tool is reported unavailable
    and its half-built venv removed, so the other tools still install.
    """
    try:
        ok, message = _install(pin, tools_dir, run=run)
    except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
        ok, message = False, f"install failed: {type(exc).__name__}: {exc}"
    if not ok:
        shutil.rmtree(tools_dir / pin.name, ignore_errors=True)
    return ok, message


def _install(pin: ToolPin, tools_dir: Path, *, run: Runner) -> tuple[bool, str]:
    venv = tools_dir / pin.name
    if venv.exists():
        shutil.rmtree(venv)
    uv = shutil.which("uv")
    if uv:
        steps = [
            [uv, "venv", "--quiet", "--python", pin.python, str(venv)],
            [
                uv,
                "pip",
                "install",
                "--quiet",
                "--python",
                str(venv_bin(venv, "python")),
                pin.requirement,
                *pin.constraints,
            ],
        ]
    else:
        steps = [
            [sys.executable, "-m", "venv", str(venv)],
            [
                str(venv_bin(venv, "python")),
                "-m",
                "pip",
                "install",
                "--quiet",
                pin.requirement,
                *pin.constraints,
            ],
        ]
    for step in steps:
        completed = run(step)
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip().splitlines()[-3:]
            return False, f"install failed: {' '.join(step[:3])}...: {' / '.join(detail)}"

    python = str(venv_bin(venv, "python"))
    env = resolve_env(pin.env, venv)
    for arguments in pin.post_install:
        completed = run([python, "-I", "-c", ENTRY_POINT_SHIM, pin.name, *arguments], env)
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip().splitlines()[-3:]
            failed = " ".join(arguments)
            return False, f"post-install step {failed!r} failed: {' / '.join(detail)}"
    probe = run(
        [
            python,
            "-I",
            "-c",
            "import importlib.metadata as m, json, platform, sys; "
            f"print(json.dumps({{'version': m.version({pin.distribution!r}), "
            "'python': platform.python_version(), "
            "'packages': sorted(f'{d.metadata[\"Name\"]}=={d.version}' "
            "for d in m.distributions())}))",
        ]
    )
    if probe.returncode != 0:
        return False, f"installed, but its version couldn't be read: {probe.stderr.strip()}"
    info = json.loads(probe.stdout)
    if not isinstance(info, dict) or not all(
        isinstance(info.get(key), str) for key in ("version", "python")
    ):
        return False, f"installed, but its version probe printed {probe.stdout.strip()[:80]!r}"
    info |= {"requirement": pin.requirement, "license": pin.license, "env": pin.env}
    message = f"{pin.name} {info['version']} (Python {info['python']})"
    # Written last: its presence is what marks the tool as available.
    venv.mkdir(parents=True, exist_ok=True)
    (venv / INSTALLED_FILE).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return True, message


def install_all(
    names: list[str] | None = None,
    tools_dir: Path = TOOLS_DIR,
    *,
    run: Runner = _run,
    log: Callable[[str], None] = lambda message: print(message, file=sys.stderr),
) -> dict[str, bool]:
    results = {}
    for pin in load_pins():
        if names and pin.name not in names:
            continue
        log(f"Installing {pin.name} ({pin.requirement})...")
        ok, message = install(pin, tools_dir, run=run)
        log(f"  {'ok' if ok else 'UNAVAILABLE'}: {message}")
        results[pin.name] = ok
    return results
