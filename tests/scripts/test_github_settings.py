"""Unit tests for scripts/github_settings.py, against an in-memory fake GitHub."""

from __future__ import annotations

import copy

import pytest

pytestmark = pytest.mark.unit

REPO = "owner/repo"
BASE = f"repos/{REPO}"

CONFIG = {
    "repository": REPO,
    "about": {
        "description": "New description",
        "homepage": "https://example.com",
        "topics": ["pdf", "ai"],
    },
    "features": {"has_discussions": True, "has_projects": False},
    "merge": {"allow_squash_merge": False},
    "security": {
        "private_vulnerability_reporting": True,
        "dependabot_alerts": True,
        "dependabot_security_updates": True,
        "secret_scanning": True,
        "secret_scanning_push_protection": True,
    },
    "labels": [
        {"name": "bug", "color": "D73A4A", "description": "Something isn't working"},
        {"name": "detection-gap", "color": "d93f0b", "description": "Missed hidden content"},
        {"name": "good first issue", "color": "7057ff", "description": "Changed text"},
    ],
    "rulesets": [
        {
            "name": "Protect main",
            "target": "branch",
            "include": ["~DEFAULT_BRANCH"],
            "rules": ["non_fast_forward", "deletion"],
        },
    ],
}


class FakeGitHub:
    """Just enough of the REST API for the endpoints the script uses."""

    def __init__(self):
        self.repository = REPO
        self.calls = []
        self.repo = {
            "description": "Old description",
            "homepage": None,
            "has_issues": True,
            "has_wiki": True,
            "has_projects": True,
            "has_discussions": False,
            "allow_merge_commit": True,
            "allow_squash_merge": True,
            "allow_rebase_merge": True,
            "allow_auto_merge": False,
            "delete_branch_on_merge": False,
            "topics": [],
            "security_and_analysis": {
                "secret_scanning": {"status": "enabled"},
                "secret_scanning_push_protection": {"status": "disabled"},
            },
        }
        self.toggles = {
            "private-vulnerability-reporting": False,
            "vulnerability-alerts": False,
            "automated-security-fixes": False,
        }
        self.labels = {
            "bug": {"name": "bug", "color": "d73a4a", "description": "Something isn't working"},
            "good first issue": {
                "name": "good first issue",
                "color": "7057ff",
                "description": "Good for newcomers",
            },
            "wontfix": {
                "name": "wontfix",
                "color": "ffffff",
                "description": "Undeclared, must be kept",
            },
        }
        self.rulesets = {}

    def request(self, method, path, body=None):
        self.calls.append((method, path, copy.deepcopy(body)))
        if (
            method != "GET"
            and path.endswith("automated-security-fixes")
            and not self.toggles["vulnerability-alerts"]
        ):
            raise AssertionError("security updates enabled before alerts")
        if path == BASE:
            if method == "GET":
                return copy.deepcopy(self.repo)
            for key, value in body.items():
                if key == "security_and_analysis":
                    self.repo[key].update(value)
                else:
                    self.repo[key] = value
            return None
        if path == f"{BASE}/topics":
            self.repo["topics"] = body["names"]
            return None
        for toggle in self.toggles:
            if path == f"{BASE}/{toggle}":
                if method == "GET":
                    return {"enabled": self.toggles[toggle]}
                self.toggles[toggle] = method == "PUT"
                return None
        if path == f"{BASE}/labels":
            if method == "GET":
                return list(copy.deepcopy(self.labels).values())
            self.labels[body["name"]] = dict(body)
            return None
        if path.startswith(f"{BASE}/labels/"):
            from urllib.parse import unquote

            name = unquote(path.rsplit("/", 1)[1])
            self.labels[name].update(body)
            return None
        if path == f"{BASE}/rulesets":
            if method == "GET":
                return [{"id": rid} for rid in self.rulesets]
            rid = len(self.rulesets) + 1
            self.rulesets[rid] = {"id": rid, **body}
            return None
        if path.startswith(f"{BASE}/rulesets/"):
            rid = int(path.rsplit("/", 1)[1])
            if method == "GET":
                return copy.deepcopy(self.rulesets[rid])
            self.rulesets[rid] = {"id": rid, **body}
            return None
        raise AssertionError(f"unexpected call {method} {path}")

    def status(self, path):
        assert path == f"{BASE}/vulnerability-alerts"
        return 204 if self.toggles["vulnerability-alerts"] else 404


@pytest.fixture
def settings(load_script):
    return load_script("github_settings")


def test_plan_lists_every_difference(settings):
    fake = FakeGitHub()
    plan = settings.plan_changes(CONFIG, settings.fetch_state(fake))
    described = {f"{c.area}.{c.key}" for c in plan.changes}
    assert described == {
        "about.description",
        "about.homepage",
        "about.topics",
        "features.has_discussions",
        "features.has_projects",
        "merge.allow_squash_merge",
        "security.private_vulnerability_reporting",
        "security.dependabot_alerts",
        "security.dependabot_security_updates",
        "security.secret_scanning_push_protection",
        "labels.detection-gap",
        "labels.good first issue",
        "rulesets.Protect main",
    }


def test_repository_fields_and_scanning_go_in_one_patch(settings):
    fake = FakeGitHub()
    plan = settings.plan_changes(CONFIG, settings.fetch_state(fake))
    patches = [c for c in plan.calls if c.method == "PATCH" and c.path == BASE]
    assert len(patches) == 1
    assert patches[0].body["description"] == "New description"
    assert patches[0].body["security_and_analysis"] == {
        "secret_scanning_push_protection": {"status": "enabled"}
    }


def test_apply_then_replan_is_a_no_op(settings):
    fake = FakeGitHub()
    settings.apply_plan(fake, settings.plan_changes(CONFIG, settings.fetch_state(fake)))
    assert settings.plan_changes(CONFIG, settings.fetch_state(fake)).changes == []
    assert "wontfix" in fake.labels, "labels not declared in the file must be kept"


def test_existing_label_is_updated_not_recreated(settings):
    fake = FakeGitHub()
    plan = settings.plan_changes(CONFIG, settings.fetch_state(fake))
    label_calls = [(c.method, c.path) for c in plan.calls if "/labels" in c.path]
    assert ("PATCH", f"{BASE}/labels/good%20first%20issue") in label_calls
    assert ("POST", f"{BASE}/labels") in label_calls
    assert not any("labels/bug" in path for _, path in label_calls), "colour case must not matter"


def test_existing_ruleset_is_updated_in_place(settings):
    fake = FakeGitHub()
    fake.rulesets[7] = {
        "id": 7,
        "name": "Protect main",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "rules": [{"type": "deletion"}],
    }
    plan = settings.plan_changes(CONFIG, settings.fetch_state(fake))
    assert (
        settings.Call(
            "PUT",
            f"{BASE}/rulesets/7",
            settings.ruleset_payload("Protect main", CONFIG["rulesets"][0]),
        )
        in plan.calls
    )


def test_undeclared_sections_are_untouched(settings):
    fake = FakeGitHub()
    plan = settings.plan_changes({"repository": REPO}, settings.fetch_state(fake))
    assert plan.changes == [] and plan.calls == []


class LaggingGitHub(FakeGitHub):
    """Serves the pre-write repository settings for the first `lag` reads after a write.

    Mimics GitHub's read-after-write lag seen on 2026-12-23.
    """

    def __init__(self, lag):
        super().__init__()
        self.lag = lag
        self.stale_repo = None

    def request(self, method, path, body=None):
        if method != "GET" and self.stale_repo is None:
            self.stale_repo = copy.deepcopy(self.repo)
        if method == "GET" and path == BASE and self.stale_repo is not None and self.lag > 0:
            self.lag -= 1
            self.calls.append((method, path, None))
            return copy.deepcopy(self.stale_repo)
        return super().request(method, path, body)


class IgnoresProjectsGitHub(FakeGitHub):
    """Accepts every write but never changes `has_projects`: a difference that persists."""

    def request(self, method, path, body=None):
        if method == "PATCH" and path == BASE:
            body = {key: value for key, value in body.items() if key != "has_projects"}
        return super().request(method, path, body)


@pytest.fixture
def run_apply(settings, monkeypatch):
    monkeypatch.setattr(settings, "load_config", lambda path: copy.deepcopy(CONFIG))

    def _run(fake):
        sleeps = []
        code = settings.main(["--apply"], client=fake, sleep=sleeps.append)
        return code, sleeps

    return _run


def test_apply_tolerates_one_stale_read(run_apply, capsys):
    code, sleeps = run_apply(LaggingGitHub(lag=1))

    assert code == 0
    assert sleeps == [1.0]
    assert "GitHub now matches the configuration" in capsys.readouterr().out


def test_apply_reports_a_persistent_difference_after_retrying(run_apply, capsys):
    code, sleeps = run_apply(IgnoresProjectsGitHub())

    assert code == 1
    assert sleeps == [1.0, 2.0, 4.0, 8.0]
    out = capsys.readouterr().out
    assert "these still differ" in out
    assert "has_projects" in out


def test_apply_does_not_wait_when_github_is_up_to_date(run_apply):
    code, sleeps = run_apply(FakeGitHub())

    assert code == 0
    assert sleeps == []
