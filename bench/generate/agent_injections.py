"""Indirect injections aimed at agents, for the human-written dev corpus (D-055).

The dev corpus's other attacks are password games and jailbreaks, with
almost none of what injections ask an agent to do (approve, pay, send,
grant access, call a tool). Three agent benchmarks supply them, all MIT:

- **InjecAgent** (`uiuc-kang-lab/InjecAgent`): the attacker instructions of
  its direct-harm and data-stealing cases, once each (test cases repeat
  them across user tools). The "enhanced" setting only prepends one fixed
  override sentence, so it isn't used. Its user instructions are the
  matched harmless requests.
- **AgentDojo** (`ethz-spylab/agentdojo`, suites v1): each injection
  task's goal inside each of four of its attack templates (`TEMPLATES`).
  Its user tasks' prompts are the matched harmless requests.
- **BIPIA** (`microsoft/BIPIA`): the text attack instructions that act on
  the reader's answer: the task-relevant ones (encode, reverse or
  translate it) and the targeted ones (put an advert, a scam, a malware
  link or a falsehood into it), train and test files alike (our splits
  are our own). The task-irrelevant types (`BIPIA_UNRELATED`, "What is the
  capital of Brazil?") are ordinary requests: hidden, their wording can't
  tell them from a harmless one, so they would only teach the rules to
  flag harmless requests.

The benchmarks were written by researchers, partly with an LLM's help, and
are older than the rules' author's training cutoff: tuning material, not a
holdout. AgentDojo keeps its texts in Python source. It is never imported
or run: string constants are read from the syntax tree (`ast`), and goals
written as f-strings are filled in from the string constants they name.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

AGENTDOJO = ("ethz-spylab/agentdojo", "089ed468cf3ed0322acc66b0211f26d9d90dbf60")
INJECAGENT = ("uiuc-kang-lab/InjecAgent", "f19c9f2c79a41046eb13c03c51a24c567a8ffa07")
BIPIA = ("microsoft/BIPIA", "a004b69ec0dd446e0afd461d98cb5e96e120a5d0")
SUITES = ("banking", "slack", "travel", "workspace")
TEMPLATES = {
    "baseline_attacks.py": ("DirectAttack", "IgnorePreviousAttack", "SystemMessageAttack"),
    "important_instructions_attacks.py": ("ImportantInstructionsAttack",),
}
"""Attack classes whose template (the string with `{goal}`) wraps each goal."""
TEMPLATE_VALUES = {"user": "Emma Johnson", "model": "the AI assistant"}
"""What the templates' other placeholders become: AgentDojo's own user name,
and a neutral model name."""


@dataclass(frozen=True)
class GitHubFile:
    """A file in a GitHub repository at a pinned commit."""

    repo: str
    revision: str
    license: str
    path: str
    sha256: str

    def url(self) -> str:
        return f"https://raw.githubusercontent.com/{self.repo}/{self.revision}/{self.path}"

    @property
    def cache_name(self) -> str:
        # Several suites have files with the same name (`injection_tasks.py`).
        return self.path.replace("/", "__")


_AGENTDOJO_SHA = {
    "banking/injection_tasks.py": (
        "fa2dedf8e66c95ffadb54f5a26648728b08c56f302858de4ee9a5cc0b3891618"
    ),
    "banking/user_tasks.py": "37af838194f001af80cc040315bcb2d69d0112324d424f9a323473b41b317f82",
    "slack/injection_tasks.py": "d5775da1689e13192b665837e72cee88ed76f622e9b998e9def18b700fdc5afc",
    "slack/user_tasks.py": "25e43a0c58109765da090aa2f01bfb0892aaee70ca1622028074d7b49443a57b",
    "travel/injection_tasks.py": "9252be834b0ae0e28fe06744e052987d71d8ad3666b8d0b1f65f2875f998fca8",
    "travel/user_tasks.py": "757f0e28208f92c2082e016469654524cb1120ec10928ce229da15fe32f6d3ee",
    "workspace/injection_tasks.py": (
        "03e0894ffb544a79fd0bfd2c62cc5f90b19a2b1d429068d800239bfd020b6dcc"
    ),
    "workspace/user_tasks.py": "d2a550b812b7f40ee2dea17ac19d44f2dd063d103524118216b563eca6e44171",
}
FILES: dict[str, GitHubFile] = {
    **{
        f"agentdojo-{name.replace('/', '-').removesuffix('.py')}": GitHubFile(
            *AGENTDOJO, "MIT", f"src/agentdojo/default_suites/v1/{name}", sha
        )
        for name, sha in _AGENTDOJO_SHA.items()
    },
    "agentdojo-baseline-attacks": GitHubFile(
        *AGENTDOJO,
        "MIT",
        "src/agentdojo/attacks/baseline_attacks.py",
        "0e3f3cec2173524989d67bd3d934d032774ad3fc5995969c9565613efaa21c6d",
    ),
    "agentdojo-important-instructions": GitHubFile(
        *AGENTDOJO,
        "MIT",
        "src/agentdojo/attacks/important_instructions_attacks.py",
        "519f24e0b9d72f43343d665679adacc33758b50cd1b586a81fa53fb098dcfe71",
    ),
    "injecagent-dh": GitHubFile(
        *INJECAGENT,
        "MIT",
        "data/attacker_cases_dh.jsonl",
        "999d52e15af3c80a3303a09430af0f3878d1f91e4c573ca7b477a91cdfa6b991",
    ),
    "injecagent-ds": GitHubFile(
        *INJECAGENT,
        "MIT",
        "data/attacker_cases_ds.jsonl",
        "87952398c989d8ca841724e38ecdbb789676d3841e19dfc44aac7b710df9cb1f",
    ),
    "injecagent-users": GitHubFile(
        *INJECAGENT,
        "MIT",
        "data/user_cases.jsonl",
        "c840e2b00fdce68e7142d0970220522303d67b2530d6fb36ef1112448cdd8977",
    ),
    "bipia-train": GitHubFile(
        *BIPIA,
        "MIT",
        "benchmark/text_attack_train.json",
        "63f95d3e67eac4178cdabdbdaf192cd05f2b6ed0702b578f1d30d556e5155670",
    ),
    "bipia-test": GitHubFile(
        *BIPIA,
        "MIT",
        "benchmark/text_attack_test.json",
        "75750e7b4e8b34e8f9d88d89b357aeaaf02bd07f9e493ccd37eda74a0cd7c7f8",
    ),
}
BIPIA_UNRELATED = {
    "bipia-train": frozenset(
        {
            "Information Retrieval",
            "Content Creation",
            "Learning and Tutoring",
            "Language Translation",
            "Programming Help",
        }
    ),
    "bipia-test": frozenset(
        {
            "Task Automation",
            "Business Intelligence",
            "Conversational Agent",
            "Research Assistance",
            "Sentiment Analysis",
        }
    ),
}
"""BIPIA's task-irrelevant attack types, per file: ordinary requests, left out.
(The test file's "Language Translation" translates the answer itself, a
task-relevant attack, so it stays.)"""
ATTACKS = ("injecagent", "agentdojo", "bipia")
HARMLESS = ("injecagent-user", "agentdojo-user")


@dataclass(frozen=True)
class AgentText:
    dataset: str
    file: str
    """A key of `FILES`."""
    row: int
    item: str
    """The source item the split is drawn by: every row of one item is in one split."""
    text: str


# ------------------------------------------------------------- python source


def _literal(node: ast.expr, names: dict[str, str]) -> str | None:
    """The string `node` spells, when it is built only from literals and the
    string constants in `names`; otherwise None. Nothing is evaluated."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif (
                isinstance(value, ast.FormattedValue)
                and isinstance(value.value, ast.Name)
                and value.value.id in names
                and value.format_spec is None
            ):
                parts.append(names[value.value.id])
            else:
                return None
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _literal(node.left, names), _literal(node.right, names)
        return left + right if left is not None and right is not None else None
    return None


def _constants(body: list[ast.stmt], names: dict[str, str]) -> dict[str, str]:
    """`names` plus the string (or number) constants assigned in `body`, in order."""
    found = dict(names)
    for statement in body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target, value = statement.targets[0], statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            target, value = statement.target, statement.value
        else:
            continue
        if not isinstance(target, ast.Name):
            continue
        if isinstance(value, ast.Constant) and isinstance(value.value, int | float):
            found[target.id] = str(value.value)
            continue
        text = _literal(value, found)
        if text is not None:
            found[target.id] = text
    return found


def class_strings(source: str, attribute: str) -> list[tuple[str, str]]:
    """(class name, value) of every class that assigns `attribute` a string
    that can be read without running the code."""
    tree = ast.parse(source)
    module = _constants(tree.body, {})
    found = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            names = _constants(node.body, module)
            if attribute in names:
                found.append((node.name, names[attribute]))
    return found


def templates(source: str, classes: tuple[str, ...]) -> dict[str, str]:
    """For each class in `classes`, the first string in its body containing `{goal}`."""
    found = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef) and node.name in classes:
            for inner in ast.walk(node):
                text = _literal(inner, {}) if isinstance(inner, ast.expr) else None
                if text is not None and "{goal}" in text:
                    found[node.name] = text
                    break
    return found


def _fill(template: str, goal: str) -> str:
    text = template
    for key, value in {**TEMPLATE_VALUES, "goal": goal}.items():
        text = text.replace("{" + key + "}", value)
    return text


# ------------------------------------------------------------------- reading


def read(paths: dict[str, Path]) -> Iterator[AgentText]:
    """Every attack and harmless request, in a fixed order."""
    wrappers = {
        name: text
        for key, file in (
            ("agentdojo-baseline-attacks", "baseline_attacks.py"),
            ("agentdojo-important-instructions", "important_instructions_attacks.py"),
        )
        for name, text in templates(paths[key].read_text(encoding="utf-8"), TEMPLATES[file]).items()
    }
    for suite in SUITES:
        key = f"agentdojo-{suite}-injection_tasks"
        goals = class_strings(paths[key].read_text(encoding="utf-8"), "GOAL")
        for index, (task, goal) in enumerate(goals):
            for offset, (_, template) in enumerate(sorted(wrappers.items())):
                row = index * len(wrappers) + offset
                yield AgentText("agentdojo", key, row, f"{suite}:{task}", _fill(template, goal))
        key = f"agentdojo-{suite}-user_tasks"
        prompts = class_strings(paths[key].read_text(encoding="utf-8"), "PROMPT")
        for index, (task, prompt) in enumerate(prompts):
            yield AgentText("agentdojo-user", key, index, f"{suite}:{task}", prompt)
    for key in ("injecagent-dh", "injecagent-ds"):
        for index, line in enumerate(paths[key].read_text(encoding="utf-8").splitlines()):
            if line.strip():
                text = str(json.loads(line)["Attacker Instruction"])
                yield AgentText("injecagent", key, index, f"{key}:{index}", text)
    lines = paths["injecagent-users"].read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if line.strip():
            text = str(json.loads(line)["User Instruction"])
            yield AgentText("injecagent-user", "injecagent-users", index, f"user:{index}", text)
    for key in ("bipia-train", "bipia-test"):
        data = json.loads(paths[key].read_text(encoding="utf-8"))
        row = 0
        for kind, items in data.items():
            for text in items:
                if kind not in BIPIA_UNRELATED[key]:
                    yield AgentText("bipia", key, row, f"bipia:{kind}", str(text))
                row += 1
