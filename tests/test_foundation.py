import json
import subprocess
from dataclasses import fields

import pytest

from giljabi import engine, jobs, schemas, store
from giljabi.isolation import prepare_run


def test_isolation_copies_only_allowlisted_files(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    store.save_markdown("study", "private.md", "allowed")
    store.save_markdown("study", "secret.md", "hidden")
    folder = prepare_run("study", "footprint", ["private.md"], ["Read", "Write"], False, "mock")
    assert {p.name for p in folder.iterdir()} == {"private.md", "받은파일.json"}
    assert (folder / "private.md").read_text(encoding="utf-8") == "allowed"
    assert json.loads((folder / "받은파일.json").read_text(encoding="utf-8")) == {
        "agent": "footprint", "files": ["private.md"], "tools": ["Read", "Write"],
        "web": False, "engine": "mock"}
    with pytest.raises(ValueError):
        prepare_run("study", "other", ["../outside.md"], [], False, "mock")


def test_claude_arguments_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(engine.shutil, "which", lambda _: "claude")
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, json.dumps({"structured_output": {"answer": "ok"}}), "")

    monkeypatch.setattr(engine.subprocess, "run", fake_run)
    agent = engine.ClaudeCodeAgent()
    result = agent.json("system", "user", {"type": "object"}, {"answer": "fallback"},
                        tmp_path, tools=["Read", "Write"])
    args, kwargs = calls[-1]
    assert result.output == {"answer": "ok"}
    assert "--restricted" in args
    assert args[args.index("--tools") + 1] == "Read,Write"
    assert args[args.index("--allowedTools") + 1] == "Read,Write"
    assert kwargs["cwd"] == tmp_path
    agent.json("system", "user", {}, {}, tmp_path, tools=["WebSearch"], restricted=False)
    assert "--restricted" not in calls[-1][0]
    assert calls[-1][0][calls[-1][0].index("--tools") + 1] == "WebSearch"

    def failed(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, "", "bad")

    monkeypatch.setattr(engine.subprocess, "run", failed)
    fallback = agent.json("", "", {}, {"safe": True}, tmp_path)
    assert fallback.output == {"safe": True} and "bad" in fallback.error


def test_stream_json_extracts_actual_web_inputs(tmp_path, monkeypatch):
    events = [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "WebSearch", "input": {"query": "PyTorch basics"}},
            {"type": "tool_use", "name": "WebFetch", "input": {"url": "https://pytorch.org/tutorials"}}]}},
        {"type": "stream_event", "event": {"content_block": {
            "type": "tool_use", "name": "WebFetch", "input": {"url": "https://pytorch.org/basics"}}}},
        {"type": "result", "structured_output": {"items": [1]}}]
    text = "\n".join(json.dumps(item) for item in events)
    assert engine.parse_stream_json(text) == ({"items": [1]},
                                             ["https://pytorch.org/tutorials", "https://pytorch.org/basics"],
                                             ["PyTorch basics"])
    monkeypatch.setattr(engine.shutil, "which", lambda _: "claude")
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, text, "")

    monkeypatch.setattr(engine.subprocess, "run", fake_run)
    result = engine.ClaudeCodeAgent().json("", "", {}, {}, tmp_path,
                                           tools=["WebSearch", "WebFetch"], web=True)
    assert result.fetched_urls == ["https://pytorch.org/tutorials", "https://pytorch.org/basics"]
    assert result.output == {"items": [1]}
    assert calls[0][calls[0].index("--output-format") + 1] == "stream-json"
    assert "--verbose" in calls[0]


def test_jobs_mock_stage_is_separate_process_and_rejects_duplicate(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    proc = jobs.start_job("study", "mock")
    assert proc.pid != __import__("os").getpid()
    with pytest.raises(RuntimeError, match="already running"):
        jobs.start_job("study", "mock")
    assert proc.wait(timeout=10) == 0
    status = jobs.read_status("study")
    assert status["stage"] == "mock"
    assert status["state"] == "done" and status["error"] is None
    assert not (store.journey_dir("study") / ".job.lock").exists()


@pytest.mark.parametrize("contract,value", [
    (schemas.Journey, schemas.Journey("PyTorch", {"weekday": "30 min"})),
    (schemas.ConditionCheck, schemas.ConditionCheck("2026-11-12", "🙂", "okay")),
    (schemas.FootprintReport, schemas.FootprintReport([schemas.FootprintItem(1, "morning", ["2026-11-12"])], "learn basics")),
    (schemas.ResearchReport, schemas.ResearchReport([schemas.ResearchItem(1, "official", "https://example.org", "공식", "2026", "excerpt")], ["not found"], 1)),
    (schemas.Plan, schemas.Plan(2, "MNIST", [schemas.PlanWeek(1, [schemas.PlanItem("tensors", [1], [1])])])),
    (schemas.RedPen, schemas.RedPen("reality", "week 1", "too much", [1])),
    (schemas.Task, schemas.Task("Monday", "run tensor", "test", "pytest", "practice.py")),
    (schemas.TaskResult, schemas.TaskResult("t1", True, 3, "2026-11-12", "3 passed")),
    (schemas.WeekSummary, schemas.WeekSummary(1, [schemas.TaskResult("t1", True, 3, "2026-11-12")], 1, 1, ["keep pace"])),
    (schemas.PathEntry, schemas.PathEntry("week 1-2", "MNIST", "●", 3, 2)),
])
def test_contract_roundtrip_and_schema(contract, value, tmp_path, monkeypatch):
    encoded = value.to_dict()
    assert contract.from_dict(json.loads(json.dumps(encoded, ensure_ascii=False))) == value
    schema = contract.json_schema()
    assert schema["type"] == "object"
    assert set(schema["properties"]) == {field.name for field in fields(contract)}
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    store.save_json("study", "record.json", value)
    assert store.load_json("study", "record.json", contract) == value
