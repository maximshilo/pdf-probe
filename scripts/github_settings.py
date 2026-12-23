"""Diff and apply GitHub repository settings declared in .github/repository.toml.

The TOML file is the single source of truth for the repository's About
section, features, merge settings, security toggles, labels, and rulesets
(D-015). By default this script only *reads* GitHub and prints what differs;
``--apply`` makes the changes and then re-reads to verify nothing is left,
retrying briefly because GitHub can serve stale values just after a write.
Settings that aren't declared in the file are never touched, and labels that
exist on GitHub but not in the file are kept.

Requires Python 3.11+ (tomllib) and an authenticated GitHub CLI (``gh``).

Usage:
    python scripts/github_settings.py            # dry run
    python scripts/github_settings.py --apply
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(__file__).resolve().parent.parent / ".github" / "repository.toml"

REPO_FIELDS = {
    "about": ["description", "homepage"],
    "features": ["has_issues", "has_wiki", "has_projects", "has_discussions"],
    "merge": [
        "allow_merge_commit",
        "allow_squash_merge",
        "allow_rebase_merge",
        "allow_auto_merge",
        "delete_branch_on_merge",
    ],
}
SECRET_SCANNING_FIELDS = ["secret_scanning", "secret_scanning_push_protection"]


class GitHubError(Exception):
    pass


class GhClient:
    """Thin wrapper over `gh api`. The only thing that talks to GitHub."""

    def __init__(self, repository: str) -> None:
        self.repository = repository

    def _run(self, args: list[str], body: Any | None = None) -> subprocess.CompletedProcess:
        command = ["gh", "api", *args]
        if body is not None:
            command += ["--input", "-"]
        return subprocess.run(
            command,
            input=json.dumps(body) if body is not None else None,
            capture_output=True,
            text=True,
            check=False,
        )

    def request(self, method: str, path: str, body: Any | None = None) -> Any:
        args = ["-X", method, path, "-H", "Accept: application/vnd.github+json"]
        if method == "GET":
            args.append("--paginate")
        completed = self._run(args, body)
        if completed.returncode != 0:
            raise GitHubError(f"{method} {path} failed: {completed.stderr.strip()}")
        if not completed.stdout.strip():
            return None
        if method == "GET" and completed.stdout.lstrip().startswith("["):
            # --paginate concatenates JSON arrays; merge them.
            decoder, items, text, index = json.JSONDecoder(), [], completed.stdout, 0
            while index < len(text):
                while index < len(text) and text[index].isspace():
                    index += 1
                if index >= len(text):
                    break
                chunk, index = decoder.raw_decode(text, index)
                items.extend(chunk)
            return items
        return json.loads(completed.stdout)

    def status(self, path: str) -> int:
        completed = self._run(["-i", path])
        first_line = (completed.stdout or completed.stderr).splitlines()[:1]
        try:
            return int(first_line[0].split()[1]) if first_line else 0
        except (IndexError, ValueError):
            return 0


# ----------------------------------------------------------------- reading state


def fetch_state(client: Any) -> dict[str, Any]:
    repo = f"repos/{client.repository}"
    info = client.request("GET", repo)
    security = info.get("security_and_analysis") or {}
    state: dict[str, Any] = {
        section: {name: info.get(name) for name in fields}
        for section, fields in REPO_FIELDS.items()
    }
    state["about"]["homepage"] = info.get("homepage") or ""
    state["about"]["topics"] = sorted(info.get("topics") or [])
    state["security"] = {
        "private_vulnerability_reporting": bool(
            (client.request("GET", f"{repo}/private-vulnerability-reporting") or {}).get("enabled")
        ),
        "dependabot_alerts": client.status(f"{repo}/vulnerability-alerts") == 204,
        "dependabot_security_updates": bool(
            (client.request("GET", f"{repo}/automated-security-fixes") or {}).get("enabled")
        ),
    }
    for name in SECRET_SCANNING_FIELDS:
        state["security"][name] = (security.get(name) or {}).get("status") == "enabled"
    state["labels"] = {
        label["name"]: {
            "color": label["color"].lower(),
            "description": label.get("description") or "",
        }
        for label in client.request("GET", f"{repo}/labels") or []
    }
    state["rulesets"] = {}
    for summary in client.request("GET", f"{repo}/rulesets") or []:
        detail = client.request("GET", f"{repo}/rulesets/{summary['id']}")
        state["rulesets"][detail["name"]] = {"id": detail["id"], **normalize_ruleset(detail)}
    return state


def normalize_ruleset(ruleset: dict[str, Any]) -> dict[str, Any]:
    ref_name = (ruleset.get("conditions") or {}).get("ref_name") or {}
    return {
        "target": ruleset.get("target"),
        "enforcement": ruleset.get("enforcement"),
        "include": sorted(ref_name.get("include") or []),
        "rules": sorted(rule["type"] for rule in ruleset.get("rules") or []),
    }


def desired_ruleset(declared: dict[str, Any]) -> dict[str, Any]:
    return {
        "target": declared["target"],
        "enforcement": declared.get("enforcement", "active"),
        "include": sorted(declared["include"]),
        "rules": sorted(declared["rules"]),
    }


def ruleset_payload(name: str, declared: dict[str, Any]) -> dict[str, Any]:
    wanted = desired_ruleset(declared)
    return {
        "name": name,
        "target": wanted["target"],
        "enforcement": wanted["enforcement"],
        "conditions": {"ref_name": {"include": wanted["include"], "exclude": []}},
        "rules": [{"type": rule} for rule in wanted["rules"]],
    }


# ------------------------------------------------------------------------- diff


@dataclass(frozen=True)
class Change:
    """One human-readable difference between the file and GitHub."""

    area: str
    key: str
    current: Any
    desired: Any

    def describe(self) -> str:
        return f"{self.area}.{self.key}: {self.current!r} -> {self.desired!r}"


@dataclass(frozen=True)
class Call:
    """One GitHub API request needed to apply the changes."""

    method: str
    path: str
    body: Any | None = None


@dataclass
class Plan:
    changes: list[Change] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)


def plan_changes(config: dict[str, Any], state: dict[str, Any]) -> Plan:
    repo = f"repos/{config['repository']}"
    plan = Plan()

    repo_patch: dict[str, Any] = {}
    for section, fields in REPO_FIELDS.items():
        for name in fields:
            if name not in config.get(section, {}):
                continue
            wanted, current = config[section][name], state[section].get(name)
            if wanted != current:
                repo_patch[name] = wanted
                plan.changes.append(Change(section, name, current, wanted))

    security = config.get("security", {})
    scanning: dict[str, Any] = {}
    for name in SECRET_SCANNING_FIELDS:
        if name in security and security[name] != state["security"][name]:
            scanning[name] = {"status": "enabled" if security[name] else "disabled"}
            plan.changes.append(Change("security", name, state["security"][name], security[name]))
    if scanning:
        repo_patch["security_and_analysis"] = scanning
    if repo_patch:
        plan.calls.append(Call("PATCH", repo, repo_patch))

    about = config.get("about", {})
    if "topics" in about:
        topics = sorted(about["topics"])
        if topics != state["about"]["topics"]:
            plan.changes.append(Change("about", "topics", state["about"]["topics"], topics))
            plan.calls.append(Call("PUT", f"{repo}/topics", {"names": topics}))

    # Order matters: Dependabot security updates require alerts to be enabled.
    toggles: list[tuple[str, str]] = [
        ("private_vulnerability_reporting", "private-vulnerability-reporting"),
        ("dependabot_alerts", "vulnerability-alerts"),
        ("dependabot_security_updates", "automated-security-fixes"),
    ]
    for name, endpoint in toggles:
        if name in security and security[name] != state["security"][name]:
            plan.changes.append(Change("security", name, state["security"][name], security[name]))
            plan.calls.append(Call("PUT" if security[name] else "DELETE", f"{repo}/{endpoint}"))

    for label in config.get("labels", []):
        name = label["name"]
        wanted = {"color": label["color"].lower(), "description": label.get("description", "")}
        current = state["labels"].get(name)
        if current == wanted:
            continue
        plan.changes.append(Change("labels", name, current, wanted))
        if current is None:
            plan.calls.append(Call("POST", f"{repo}/labels", {"name": name, **wanted}))
        else:
            plan.calls.append(Call("PATCH", f"{repo}/labels/{urllib.parse.quote(name)}", wanted))

    for declared in config.get("rulesets", []):
        name = declared["name"]
        wanted = desired_ruleset(declared)
        current = state["rulesets"].get(name)
        current_shape = {k: v for k, v in current.items() if k != "id"} if current else None
        if current_shape == wanted:
            continue
        plan.changes.append(Change("rulesets", name, current_shape, wanted))
        payload = ruleset_payload(name, declared)
        if current is None:
            plan.calls.append(Call("POST", f"{repo}/rulesets", payload))
        else:
            plan.calls.append(Call("PUT", f"{repo}/rulesets/{current['id']}", payload))

    return plan


def apply_plan(client: Any, plan: Plan) -> None:
    for call in plan.calls:
        client.request(call.method, call.path, call.body)


VERIFY_DELAYS = (1.0, 2.0, 4.0, 8.0)


def verify(
    client: Any,
    config: dict[str, Any],
    *,
    sleep: Callable[[float], None] = time.sleep,
    delays: Sequence[float] = VERIFY_DELAYS,
) -> Plan:
    """Re-read GitHub until it matches `config` or the retries run out.

    Right after a write, GitHub's API can briefly serve the old values: on
    2026-12-23 a correct apply re-read five settings as unchanged, and a dry
    run seconds later showed everything matched. So only differences that
    persist across every retry are reported.
    """
    remaining = plan_changes(config, fetch_state(client))
    for delay in delays:
        if not remaining.changes:
            break
        sleep(delay)
        remaining = plan_changes(config, fetch_state(client))
    return remaining


# ------------------------------------------------------------------------- main


def load_config(path: Path) -> dict[str, Any]:
    import tomllib

    return tomllib.loads(path.read_text(encoding="utf-8"))


def main(
    argv: list[str] | None = None,
    *,
    client: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="apply the changes (default: dry run)")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    args = parser.parse_args(argv)

    config = load_config(args.config)
    client = client or GhClient(config["repository"])
    try:
        plan = plan_changes(config, fetch_state(client))
    except GitHubError as exc:
        print(f"error: {exc}\nIs the GitHub CLI installed and authenticated (`gh auth status`)?")
        return 2

    if not plan.changes:
        print(f"{config['repository']} already matches {args.config.name}.")
        return 0
    print(f"{len(plan.changes)} difference(s) between GitHub and {args.config.name}:")
    for change in plan.changes:
        print(f"  {change.describe()}")
    if not args.apply:
        print("\nDry run only. Re-run with --apply to make these changes.")
        return 0

    try:
        apply_plan(client, plan)
        remaining = verify(client, config, sleep=sleep)
    except GitHubError as exc:
        print(f"error while applying: {exc}")
        return 2
    if remaining.changes:
        print("\nApplied, but these still differ:")
        for change in remaining.changes:
            print(f"  {change.describe()}")
        return 1
    print("\nApplied. GitHub now matches the configuration.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
