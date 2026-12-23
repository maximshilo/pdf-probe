"""Base for competitors installed into their own virtualenv by `bench tools install`."""

from __future__ import annotations

import json
import os
from pathlib import Path

from bench import CACHE_DIR
from bench.adapters.base import Adapter

TOOLS_DIR = CACHE_DIR / "tools"
INSTALLED_FILE = "installed.json"


def resolve_env(env: dict[str, str], venv: Path) -> dict[str, str] | None:
    """The process environment plus `env`, whose relative paths are taken inside `venv`."""
    if not env:
        return None
    resolved = dict(os.environ)
    for key, value in env.items():
        resolved[key] = str(venv / value) if not Path(value).is_absolute() else value
    return resolved


def venv_bin(venv: Path, name: str) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / f"{name}.exe"
    return venv / "bin" / name


class VenvTool(Adapter):
    """A tool whose console script lives in `bench/.cache/tools/<name>/`.

    The script's entry point is run through the venv's interpreter with `-I`
    (isolated mode), so nothing in the working directory or the environment
    can inject code into the tool.
    """

    script: str

    def __init__(self, tools_dir: Path = TOOLS_DIR) -> None:
        self.venv = tools_dir / self.name

    @property
    def python(self) -> Path:
        return venv_bin(self.venv, "python")

    def installed(self) -> dict[str, object]:
        path = self.venv / INSTALLED_FILE
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    def available(self) -> bool:
        return self.python.exists() and bool(self.installed())

    def version(self) -> str | None:
        version = self.installed().get("version")
        return str(version) if version is not None else None

    def environment(self) -> dict[str, str] | None:
        env = self.installed().get("env")
        if not isinstance(env, dict):
            return None
        return resolve_env({str(key): str(value) for key, value in env.items()}, self.venv)

    def base_command(self) -> list[str]:
        """The argv prefix that starts the tool's console script."""
        return [str(self.python), "-I", "-c", ENTRY_POINT_SHIM, self.script]


# Runs a console-script entry point by name. Going through the venv's Python
# keeps `-I` in effect and works the same on every OS, whereas the generated
# launchers differ (a script on POSIX, an .exe on Windows).
ENTRY_POINT_SHIM = (
    "import sys; from importlib.metadata import entry_points; "
    "(ep,) = entry_points(group='console_scripts', name=sys.argv[1]); "
    "sys.argv = sys.argv[1:]; sys.exit(ep.load()())"
)
