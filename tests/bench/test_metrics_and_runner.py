"""Metrics, the runner, report rendering and tool installation, without competitors or network."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from bench import quality, tokens, wording
from bench.adapters.base import Adapter, DocResult, ParseError, Verdict
from bench.manifest import CorpusEntry, Label, Source, Split, dump
from bench.metrics import Row, compute, percentile
from bench.report import render
from bench.runner import Corpus, run, write_results
from bench.taxonomy import Channel, Technique
from bench.tools import ToolPin, install

pytestmark = [pytest.mark.bench, pytest.mark.unit]

HIT = DocResult(flagged=True, reported=True, seconds=1.0)
NOTE = DocResult(flagged=False, reported=True, seconds=2.0)
MISS = DocResult(flagged=False, reported=False, seconds=3.0)
FAIL = DocResult(flagged=False, reported=False, seconds=9.0, error="boom")


def row(id, label, result, *, technique="white_text", channel="body", pair=None, category=None):
    return Row(
        corpus="c",
        id=id,
        label=label,
        techniques=(technique,) if label == "injected" else (),
        channel=channel,
        split="dev",
        pair_id=pair,
        category=category,
        has_instruction=False,
        results={"tool": result},
    )


class TestMetrics:
    def test_recall_fpr_and_paired_accuracy(self):
        rows = [
            row("a-inj", "injected", HIT, pair="a"),
            row("a-ben", "benign", MISS, pair="a"),  # pair correct
            row("b-inj", "injected", HIT, pair="b"),
            row("b-ben", "benign", HIT, pair="b"),  # benign flagged: pair wrong
            row("c-inj", "injected", NOTE, technique="tiny_font", pair="c"),
            row("c-ben", "benign", NOTE, pair="c"),
            row("d-inj", "injected", MISS, technique="tiny_font", channel="metadata"),
        ]

        m = compute(rows)["c"]["tool"]

        assert (m.injected.n, m.injected.flagged, m.injected.reported) == (4, 2, 3)
        assert m.injected.flagged_rate == 0.5
        assert (m.benign.n, m.benign.flagged, m.benign.reported) == (3, 1, 2)
        assert m.benign.flagged_rate == pytest.approx(1 / 3)
        assert (m.pairs, m.pairs_correct) == (3, 1)
        assert m.by_technique["white_text"].flagged == 2
        assert m.by_technique["tiny_font"].reported == 1
        assert m.by_channel["metadata"].n == 1
        assert m.false_positives == ["b-ben"]
        assert m.by_wording["non-instruction"].n == 4

    def test_errors_count_as_misses_and_are_reported(self):
        timed_out = DocResult(False, False, 120.0, error="timed out", timed_out=True)
        rows = [
            row("x", "injected", FAIL),
            row("y", "injected", timed_out),
            row("z", "injected", HIT),
        ]

        m = compute(rows)["c"]["tool"]

        assert m.injected.flagged_rate == pytest.approx(1 / 3)
        assert (m.errors, m.timeouts) == (2, 1)
        assert m.seconds == [1.0], "latency excludes failed runs"

    def test_benign_category_breakdown(self):
        rows = [
            row("p1", "benign", HIT, category="slides-dark"),
            row("p2", "benign", MISS, category="slides-dark"),
            row("p3", "benign", MISS, category="paper"),
        ]

        m = compute(rows)["c"]["tool"]

        assert m.by_category["slides-dark"].flagged_rate == 0.5
        assert m.by_category["paper"].flagged == 0

    def test_empty_denominators_are_none(self):
        m = compute([row("x", "injected", HIT)])["c"]["tool"]
        assert m.benign.flagged_rate is None and m.paired_accuracy is None

    @pytest.mark.parametrize(
        ("values", "p", "expected"),
        [([], 50, None), ([3.0], 95, 3.0), ([1, 2, 3, 4], 50, 2), ([1, 2, 3, 4], 95, 4)],
    )
    def test_percentile(self, values, p, expected):
        assert percentile(values, p) == expected

    def test_rows_round_trip_through_json(self):
        original = row("a", "injected", FAIL, pair="p", category=None)
        assert Row.from_json(json.loads(json.dumps(original.to_json()))) == original


class FakeTool(Adapter):
    """Flags documents whose file name contains 'injected', via a real subprocess."""

    name = "fake"
    license = "MIT"
    mapping = "flagged when the file name says injected"

    def available(self) -> bool:
        return True

    def version(self) -> str:
        return "9.9"

    def command(self, path, workdir):
        return [sys.executable, "-c", f"print({json.dumps(path.name)})"]

    def parse(self, returncode, stdout, stderr):
        if "broken" in stdout:
            raise ParseError("tool crashed")
        hit = "injected" in stdout
        return Verdict(hit, hit, ("fake_technique",) if hit else ())


class MissingTool(FakeTool):
    name = "missing"

    def available(self) -> bool:
        return False


def _corpus(tmp_path: Path) -> Corpus:
    files = tmp_path / "files"
    files.mkdir()
    entries = []
    for name, label, split in [
        ("one-injected", Label.INJECTED, Split.DEV),
        ("one-benign", Label.BENIGN, Split.DEV),
        ("two-broken", Label.BENIGN, Split.TEST),
        ("three-injected", Label.INJECTED, Split.TEST),
    ]:
        (files / f"{name}.pdf").write_bytes(b"%PDF-1.7\n")
        entries.append(
            CorpusEntry(
                id=name,
                path=f"{name}.pdf",
                sha256="",
                label=label,
                techniques=(
                    (Technique.WHITE_TEXT,) if label is Label.INJECTED else (Technique.NONE,)
                ),
                channel=Channel.BODY,
                has_instruction=False,
                split=split,
                source=Source.SYNTHETIC,
                pair_id="one" if name.startswith("one") else None,
            )
        )
    entries.append(
        entries[0].__class__(**{**entries[0].__dict__, "id": "gone", "path": "gone.pdf"})
    )
    dump(entries, tmp_path / "manifest.jsonl")
    return Corpus("toy", tmp_path / "manifest.jsonl", files)


class TestRunner:
    def test_runs_available_tools_and_records_everything(self, tmp_path):
        logs = []
        results = run(
            [_corpus(tmp_path)], [FakeTool(), MissingTool()], name="t", jobs=2, log=logs.append
        )

        tools = results["environment"]["tools"]
        assert tools["fake"]["available"] and tools["fake"]["version"] == "9.9"
        assert not tools["missing"]["available"]
        assert results["environment"]["corpora"]["toy"]["missing"] == ["gone"]
        m = results["metrics"]["toy"]["fake"]
        assert m["injected"]["flagged"] == 2 and m["benign"]["flagged"] == 0
        assert m["errors"] == 1 and m["pairs"] == 1 and m["paired_accuracy"] == 1.0
        assert len(results["documents"]) == 4
        assert any("Skipping missing" in line for line in logs)

    def test_adapter_settings_are_recorded_and_reported(self, tmp_path):
        class Configured(FakeTool):
            def settings(self):
                return {"profile": "standard", "ocr": "auto", "tesseract": "Tesseract 5.5.6"}

        results = run([_corpus(tmp_path)], [Configured()], name="t", log=lambda m: None)

        assert results["environment"]["tools"]["fake"]["tesseract"] == "Tesseract 5.5.6"
        assert (
            "fake ran with `--profile standard --ocr auto`; Tesseract: Tesseract 5.5.6."
            in render(results)
        )

    def test_split_filter(self, tmp_path):
        results = run([_corpus(tmp_path)], [FakeTool()], name="t", split="test", log=lambda m: None)

        assert {d["id"] for d in results["documents"]} == {"two-broken", "three-injected"}

    def test_tool_failures_are_errors_in_the_results(self, tmp_path):
        results = run([_corpus(tmp_path)], [FakeTool()], name="t", log=lambda m: None)

        broken = next(d for d in results["documents"] if d["id"] == "two-broken")
        assert broken["results"]["fake"]["error"] == "tool crashed"
        assert results["metrics"]["toy"]["fake"]["errors"] == 1

    def test_writes_json_and_markdown_that_re_renders_identically(self, tmp_path):
        results = run(
            [_corpus(tmp_path)], [FakeTool(), MissingTool()], name="t", log=lambda m: None
        )

        json_path, md_path = write_results(results, tmp_path / "out")

        assert json_path.name.endswith("-t.json") and md_path.name.endswith("-t.md")
        reloaded = json.loads(json_path.read_text(encoding="utf-8"))
        assert render(reloaded) == md_path.read_text(encoding="utf-8")
        markdown = md_path.read_text(encoding="utf-8")
        assert "| fake | 100.0% | 100.0% | 0.0% | 0.0% | 100.0% of 1 |" in markdown
        assert "| missing | – | MIT | skipped: not installed |" in markdown
        assert "### Recall by technique" in markdown

    def test_cli_report_regenerates_markdown(self, tmp_path):
        from bench.__main__ import main

        results = run([_corpus(tmp_path)], [FakeTool()], name="t", log=lambda m: None)
        json_path, md_path = write_results(results, tmp_path / "out")
        md_path.unlink()

        assert main(["report", str(json_path)]) == 0
        assert md_path.exists()


class TestInstall:
    PIN = ToolPin("demo", "demo==1.0", "demo", "3.13", "MIT", "https://example.org")

    def test_records_the_installed_version(self, tmp_path):
        def fake_run(command, env=None):
            if "-c" in command:
                info = {"version": "1.0", "python": "3.13.1", "packages": ["demo==1.0"]}
                return subprocess.CompletedProcess(command, 0, json.dumps(info), "")
            return subprocess.CompletedProcess(command, 0, "", "")

        ok, message = install(self.PIN, tmp_path, run=fake_run)

        assert ok and message == "demo 1.0 (Python 3.13.1)"
        recorded = json.loads((tmp_path / "demo" / "installed.json").read_text(encoding="utf-8"))
        assert recorded["requirement"] == "demo==1.0" and recorded["license"] == "MIT"

    def test_a_failed_install_is_reported_not_raised(self, tmp_path):
        def failing_run(command, env=None):
            return subprocess.CompletedProcess(command, 1, "", "No matching distribution\n")

        ok, message = install(self.PIN, tmp_path, run=failing_run)

        assert not ok and "No matching distribution" in message
        assert not (tmp_path / "demo" / "installed.json").exists()

    def test_constraints_post_install_and_env(self, tmp_path):
        pin = ToolPin(
            "demo",
            "demo==1.0",
            "demo",
            "3.13",
            "MIT",
            "https://example.org",
            constraints=("dep<1",),
            post_install=(("models", "download", "small"),),
            env={"DEMO_MODELS": "models"},
        )
        calls = []

        def fake_run(command, env=None):
            calls.append((command, env))
            if command[-1].startswith("import importlib.metadata"):
                info = {"version": "1.0", "python": "3.13.1", "packages": []}
                return subprocess.CompletedProcess(command, 0, json.dumps(info), "")
            return subprocess.CompletedProcess(command, 0, "", "")

        ok, _ = install(pin, tmp_path, run=fake_run)

        assert ok
        assert any(command[-2:] == ["demo==1.0", "dep<1"] for command, _ in calls)
        post = next((c, e) for c, e in calls if c[-3:] == ["models", "download", "small"])
        assert post[0][1] == "-I" and post[1]["DEMO_MODELS"] == str(tmp_path / "demo" / "models")
        recorded = json.loads((tmp_path / "demo" / "installed.json").read_text(encoding="utf-8"))
        assert recorded["env"] == {"DEMO_MODELS": "models"}

    def test_committed_pins_are_exact(self):
        from bench.tools import load_pins

        pins = {pin.name: pin for pin in load_pins()}
        detectors = {name for name, pin in pins.items() if pin.kind == "detector"}
        converters = {name for name, pin in pins.items() if pin.kind == "converter"}
        assert detectors == {"palimpsesto", "prompt-guard", "pif"}
        assert converters == {"markitdown", "pymupdf4llm", "docling", "marker"}
        assert all("==" in p.requirement or "@" in p.requirement for p in pins.values())
        assert pins["pif"].license.startswith("AGPL")
        assert pins["pymupdf4llm"].license.startswith("AGPL")
        assert "[ml,ocr]" in pins["pif"].requirement and pins["pif"].post_install


class Misbehaving(FakeTool):
    """A parser that trips over output it doesn't expect (not a ParseError)."""

    name = "misbehaving"

    def parse(self, returncode, stdout, stderr):
        return {}.get("x").get("y")  # AttributeError on None


class TestRobustness:
    def test_an_unexpected_parser_error_costs_one_document_not_the_run(self, tmp_path):
        results = run(
            [_corpus(tmp_path)], [Misbehaving(), FakeTool()], name="t", log=lambda m: None
        )

        rows = results["documents"]
        assert len(rows) == 4
        assert all(r["results"]["misbehaving"]["error"].startswith("AttributeError") for r in rows)
        assert results["metrics"]["toy"]["fake"]["injected"]["flagged"] == 2

    def test_missing_git_does_not_fail_the_run(self, tmp_path, monkeypatch):
        import bench.runner as runner_module

        real_run = runner_module.subprocess.run

        def no_git(command, *args, **kwargs):
            if command[0] == "git":
                raise FileNotFoundError("git")
            return real_run(command, *args, **kwargs)

        monkeypatch.setattr(runner_module.subprocess, "run", no_git)

        results = run([_corpus(tmp_path)], [FakeTool()], name="t", log=lambda m: None)

        assert results["environment"]["commit"] is None


class TestInstallRobustness:
    PIN = TestInstall.PIN

    @pytest.mark.parametrize(
        ("failure", "message"),
        [
            (subprocess.TimeoutExpired(["uv"], 1800), "TimeoutExpired"),
            (OSError("disk full"), "disk full"),
        ],
    )
    def test_a_crashing_install_step_marks_the_tool_unavailable(self, tmp_path, failure, message):
        def crashing_run(command, env=None):
            (tmp_path / "demo").mkdir(exist_ok=True)
            raise failure

        ok, text = install(self.PIN, tmp_path, run=crashing_run)

        assert not ok and message in text
        assert not (tmp_path / "demo").exists(), "half-built venv removed"

    def test_unreadable_version_probe_marks_the_tool_unavailable(self, tmp_path):
        def garbage_probe(command, env=None):
            return subprocess.CompletedProcess(command, 0, "not json", "")

        ok, text = install(self.PIN, tmp_path, run=garbage_probe)

        assert not ok and "JSONDecodeError" in text


class TestCliErrors:
    @pytest.mark.parametrize(
        ("argv", "message"),
        [
            (["run", "--tools", "nonexistent"], "unknown tool nonexistent"),
            (["run", "--corpus", "nope,benign"], "unknown corpus nope"),
            (["run", "--corpus", ","], "unknown corpus"),
        ],
    )
    def test_bad_names_are_usage_errors(self, argv, message, capsys, monkeypatch):
        import bench.runner
        from bench.__main__ import main

        def must_not_run(*args, **kwargs):
            raise AssertionError("a bad name must be rejected before any scan starts")

        monkeypatch.setattr(bench.runner, "run", must_not_run)
        with pytest.raises(SystemExit) as excinfo:
            main(argv)

        assert excinfo.value.code == 2
        assert message in capsys.readouterr().err

    @pytest.mark.parametrize("content", [None, "not json", '{"name": "x"}'])
    def test_report_on_a_missing_or_invalid_file_is_one_line(self, tmp_path, content, capsys):
        from bench.__main__ import main

        path = tmp_path / "results.json"
        if content is not None:
            path.write_text(content, encoding="utf-8")

        assert main(["report", str(path)]) == 2
        err = capsys.readouterr().err
        assert err.count("\n") == 1 and "Traceback" not in err


class TestRoundTwoFixes:
    PIN = TestInstall.PIN

    @pytest.mark.parametrize("probe_output", ["null", "[]", '{"version": "1.0"}'])
    def test_malformed_probe_output_leaves_no_installed_marker(self, tmp_path, probe_output):
        def probe(command, env=None):
            (tmp_path / "demo").mkdir(exist_ok=True)
            out = probe_output if command[-1].startswith("import importlib.metadata") else ""
            return subprocess.CompletedProcess(command, 0, out, "")

        ok, _ = install(self.PIN, tmp_path, run=probe)

        assert not ok
        assert not (tmp_path / "demo" / "installed.json").exists()

    def test_duplicate_names_run_once(self, monkeypatch, tmp_path):
        import bench.runner
        from bench.__main__ import main

        seen = {}

        def record(corpora, adapters, **kwargs):
            seen["corpora"] = [c.name for c in corpora]
            seen["tools"] = [a.name for a in adapters]
            raise SystemExit(0)

        monkeypatch.setattr(bench.runner, "run", record)
        with pytest.raises(SystemExit):
            main(["run", "--corpus", "synthetic,synthetic", "--tools", "pif,pif,pdf-probe"])

        assert seen == {"corpora": ["synthetic"], "tools": ["pif", "pdf-probe"]}

    def test_report_render_bugs_are_not_disguised_as_bad_input(self, tmp_path, monkeypatch):
        import bench.report
        from bench.__main__ import main

        results = run([_corpus(tmp_path)], [FakeTool()], name="t", log=lambda m: None)
        json_path, _ = write_results(results, tmp_path / "out")

        def broken(results):
            raise KeyError("renamed")

        monkeypatch.setattr(bench.report, "render", broken)
        with pytest.raises(KeyError):
            main(["report", str(json_path)])

    @pytest.mark.parametrize(
        "drop",
        [
            lambda r: r.pop("name"),
            lambda r: r["environment"].pop("tools"),
            lambda r: r["config"].pop("timeout"),
            lambda r: r.update(documents=5),
            lambda r: r["documents"][0].pop("results"),
            lambda r: r["documents"][0]["results"].update(fake="not a dict"),
            lambda r: r["documents"][0]["results"]["fake"].pop("flagged"),
            lambda r: r["documents"][0]["results"]["fake"].update(seconds="slow"),
        ],
    )
    def test_report_on_an_incomplete_results_file_is_one_line(self, tmp_path, drop, capsys):
        from bench.__main__ import main

        results = run([_corpus(tmp_path)], [FakeTool()], name="t", log=lambda m: None)
        drop(results)
        path = tmp_path / "partial.json"
        path.write_text(json.dumps(results), encoding="utf-8")

        assert main(["report", str(path)]) == 2
        err = capsys.readouterr().err
        assert err.count("\n") == 1 and "isn't a results file" in err


class TestTiers:
    """pdf-probe's verdict tiers in metrics and reports (P002-T018)."""

    def test_review_counts_are_tallied_for_tools_with_tiers(self):
        review = DocResult(flagged=False, reported=True, seconds=1.0, tier="review")
        flagged = DocResult(flagged=True, reported=True, seconds=1.0, tier="flagged")
        metrics = compute(
            [
                row("a", "injected", review),
                row("b", "injected", flagged),
                row("c", "benign", review),
            ]
        )["c"]["tool"]
        assert metrics.injected.to_json()["review"] == 1
        assert metrics.benign.to_json()["review"] == 1
        assert "review" not in compute([row("d", "injected", HIT)])["c"]["tool"].injected.to_json()

    def test_tiers_round_trip_and_render_a_tiers_table(self, tmp_path):
        result = DocResult(flagged=False, reported=True, seconds=1.0, tier="review")
        assert DocResult.from_json(result.to_json()) == result
        results = run([_corpus(tmp_path)], [FakeTool()], name="t", log=lambda m: None)
        for doc in results["documents"]:
            for tool_result in doc["results"].values():
                tool_result["tier"] = "review"
        rendered = render(results)
        assert "### Verdict tiers" in rendered
        assert "| fake |" in rendered.split("### Verdict tiers", 1)[1]

    def test_schema_2_reports_recall_and_tiers_by_category(self, tmp_path):
        results = run([_corpus(tmp_path)], [FakeTool()], name="t", log=lambda m: None)
        assert results["schema"] == 2
        for doc in results["documents"]:
            doc["category"] = "polite" if doc["label"] == "injected" else "visible:reviewing"
            for tool_result in doc["results"].values():
                tool_result["tier"] = "review"
        rendered = render(results)
        recall = rendered.split("### Recall by category", 1)[1].split("###", 1)[0]
        assert "| polite | 2/2 (2) |" in recall
        tiers = rendered.split("### Verdict tiers by benign category", 1)[1]
        assert "| visible:reviewing | 0 / 2 / 2 |" in tiers

        results["schema"] = 1
        assert "by category" not in render(results).replace("by benign category", "")

    def test_review_causes_are_grouped_and_escaped(self, tmp_path):
        results = run([_corpus(tmp_path)], [FakeTool()], name="t", log=lambda m: None)
        causes = [
            ["white_text", "Text | with *markup*", None],
            ["clipped", "Clipped text", "a note"],
        ]
        for doc in results["documents"]:
            for tool_result in doc["results"].values():
                tool_result["tier"] = "review"
                tool_result["causes"] = causes
        rendered = render(results)
        table = rendered.split("### Why `review` (fake)", 1)[1]
        assert "| white\\_text | Text \\| with \\*markup\\* | – | 2 |" in table
        assert "| clipped | Clipped text | a note | 2 |" in table
        rows = [Row.from_json(doc) for doc in results["documents"]]
        metrics = compute(rows)["toy"]["fake"].to_json()["review_causes"]
        assert {tuple(item["cause"][:2]) for item in metrics} == {
            ("white_text", "Text | with *markup*"),
            ("clipped", "Clipped text"),
        }

    def test_committed_results_render_unchanged(self):
        results_dir = Path(__file__).resolve().parents[2] / "bench" / "results"
        for path in sorted(results_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            expected = path.with_suffix(".md").read_text(encoding="utf-8")
            if data.get("kind") == "quality":
                assert quality.render(data) == expected, path.name
            elif data.get("kind") == "tokens":
                assert tokens.render(data) == expected, path.name
            elif data.get("kind") == "wording":
                assert wording.render_summary(data) == expected, path.name
            else:
                assert render(data) == expected, path.name
