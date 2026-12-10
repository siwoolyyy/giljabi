import json
import os
import subprocess
from dataclasses import fields
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from giljabi import engine, jobs, schemas, store
from giljabi.isolation import manifest_path, prepare_run


@pytest.fixture
def claude_exe(tmp_path, monkeypatch):
    npm = tmp_path / "npm"
    shim = npm / "claude.CMD"
    exe = npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    shim.write_text("@echo off", encoding="utf-8")
    exe.write_bytes(b"fake native exe")
    monkeypatch.setattr(engine.shutil, "which", lambda name: str(shim) if name == "claude" else None)
    return exe


def test_isolation_copies_only_allowlisted_files(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    store.save_markdown("study", "private.md", "allowed")
    store.save_markdown("study", "secret.md", "hidden")
    folder = prepare_run("study", "footprint", ["private.md"], ["Read", "Write"], False, "mock")
    assert {p.name for p in folder.iterdir()} == {"private.md"}
    assert (folder / "private.md").read_text(encoding="utf-8") == "allowed"
    manifest = json.loads(manifest_path(folder).read_text(encoding="utf-8"))
    assert {k: v for k, v in manifest.items() if k != "started_at"} == {
        "agent": "footprint", "files": ["private.md"], "tools": ["Read", "Write"],
        "web": False, "engine": "mock", "restricted": True}
    datetime.fromisoformat(manifest["started_at"])
    for name in ["../outside.md", str(store.journey_dir("study") / "secret.md"), "runs/old.md"]:
        with pytest.raises(ValueError):
            prepare_run("study", "other", [name], [], False, "mock")
    for agent in ["../other", "CON", "nul.txt", "bad."]:
        with pytest.raises(ValueError):
            prepare_run("study", agent, [], [], False, "mock")


def test_claude_arguments_and_fallback(tmp_path, monkeypatch, claude_exe):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, json.dumps({"structured_output": {"answer": "ok"}}), "")

    monkeypatch.setattr(engine.subprocess, "run", fake_run)
    agent = engine.ClaudeCodeAgent()
    system = 'line1\nline2 " & echo INJECTED %PATH%'
    schema = {"type": "object", "properties": {"x": {"description": '100% "yes"\n& echo X'}}}
    user = 'user "q" & echo INJECTED2'
    result = agent.json(system, user, schema, {"answer": "fallback"},
                        tmp_path, tools=["Read", "Write"])
    args, kwargs = calls[-1]
    assert args[0] == str(claude_exe.resolve())
    assert not args[0].lower().endswith((".cmd", ".bat"))
    assert all(system not in item and "line1" not in item and "INJECTED2" not in item for item in args)
    assert system in kwargs["input"] and user in kwargs["input"]
    assert json.dumps(schema, ensure_ascii=False) not in kwargs["input"]
    assert args[args.index("--json-schema") + 1] == json.dumps(schema, ensure_ascii=False)
    assert "--system-prompt" not in args
    assert result.output == {"answer": "ok"}
    assert "--restricted" in args
    assert args[args.index("--tools") + 1] == "Read,Write"
    assert args[args.index("--allowedTools") + 1] == "Read,Write"
    assert kwargs["cwd"] == tmp_path
    if os.name == "nt":
        assert kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW
    else:
        assert "creationflags" not in kwargs
    agent.json("system", "user", {}, {}, tmp_path, tools=["WebSearch"], restricted=False)
    assert "--restricted" not in calls[-1][0]
    assert calls[-1][0][calls[-1][0].index("--tools") + 1] == "WebSearch"

    def failed(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, "", "bad")

    monkeypatch.setattr(engine.subprocess, "run", failed)
    fallback = agent.json("", "", {}, {"safe": True}, tmp_path)
    assert fallback.output == {"safe": True} and "bad" in fallback.error


def test_cmd_shim_without_native_exe_is_rejected(tmp_path, monkeypatch):
    shim = tmp_path / "claude.CMD"
    shim.write_text("@echo off", encoding="utf-8")
    monkeypatch.setattr(engine.shutil, "which", lambda name: str(shim) if name == "claude" else None)
    with pytest.raises(RuntimeError, match="native executable"):
        engine.ClaudeCodeAgent()


def test_stream_json_extracts_actual_web_inputs(tmp_path, monkeypatch, claude_exe):
    events = [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "WebSearch", "input": {"query": "PyTorch basics"}},
            {"type": "tool_use", "id": "ok", "name": "WebFetch", "input": {"url": "https://pytorch.org/tutorials"}},
            {"type": "tool_use", "id": "bad", "name": "WebFetch", "input": {"url": "https://pytorch.org/fail"}}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "ok", "content": "Page content"},
            {"type": "tool_result", "tool_use_id": "bad", "is_error": True, "content": "404"}]}},
        {"type": "result", "structured_output": {"items": [1]}}]
    text = "\n".join(json.dumps(item) for item in events)
    assert engine.parse_stream_json(text) == ({"items": [1]},
                                             ["https://pytorch.org/tutorials"],
                                             ["PyTorch basics"])
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, text, "")

    monkeypatch.setattr(engine.subprocess, "run", fake_run)
    result = engine.ClaudeCodeAgent().json("", "", {}, {}, tmp_path,
                                           tools=["WebSearch", "WebFetch"], web=True)
    assert result.fetched_urls == ["https://pytorch.org/tutorials"]
    assert result.output == {"items": [1]}
    assert calls[0][calls[0].index("--output-format") + 1] == "stream-json"
    assert "--verbose" in calls[0]


def test_web_error_and_timeout_fall_back(tmp_path, monkeypatch, claude_exe):
    agent = engine.ClaudeCodeAgent()
    monkeypatch.setattr(engine.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 0, json.dumps({"type": "result", "result": '{"answer": "from stdin schema"}'}), ""))
    missing = agent.json("", "", {}, {"fallback": True}, tmp_path, web=True)
    assert missing.output == {"fallback": True} and missing.error
    monkeypatch.setattr(engine.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 0, json.dumps({"type": "result", "is_error": True, "result": "blocked"}), ""))
    result = agent.json("", "", {}, {"fallback": True}, tmp_path, web=True)
    assert result.output == {"fallback": True} and "blocked" in result.error
    monkeypatch.setattr(engine.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 0, json.dumps({"type": "result"}), ""))
    assert agent.json("", "", {}, {"fallback": True}, tmp_path, web=True).error

    def timeout(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 1)

    monkeypatch.setattr(engine.subprocess, "run", timeout)
    assert "초" in agent.json("", "", {}, {}, tmp_path).error


def test_jobs_mock_stage_is_separate_process_and_rejects_duplicate(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    proc = jobs.start_job("study", "mock")
    assert proc.pid != os.getpid()
    with pytest.raises(RuntimeError, match="already running"):
        jobs.start_job("study", "mock")
    assert proc.wait(timeout=10) == 0
    status = jobs.read_status("study")
    assert status["stage"] == "mock"
    assert status["state"] == "done" and status["error"] is None
    assert not (store.journey_dir("study") / ".job.lock").exists()


def test_dead_pidless_lock_recovers_and_stage_failure_releases_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    journey = "study"
    folder = store.journey_dir(journey)
    (folder / ".job.lock").mkdir(parents=True)
    jobs._write_status(journey, {"stage": "mock", "state": "running", "pid": None,
                                 "started_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()})
    proc = jobs.start_job(journey, "mock-error")
    assert proc.wait(timeout=10) != 0
    assert jobs.read_status(journey)["state"] == "error"
    assert (folder / "job.log").read_text(encoding="utf-8")
    assert not (folder / ".job.lock").exists()


def test_data_root_and_child_use_same_path_from_other_cwd(tmp_path, monkeypatch):
    monkeypatch.delenv("GILJABI_DATA", raising=False)
    expected = store.data_root()
    monkeypatch.chdir(tmp_path)
    assert store.data_root() == expected
    monkeypatch.setenv("GILJABI_DATA", "relative-data")
    proc = jobs.start_job("study", "mock")
    assert proc.wait(timeout=10) == 0
    assert (tmp_path / "relative-data" / "study" / "status.json").exists()
    assert jobs.read_status("study")["state"] == "done"


def test_job_launch_detaches_and_passes_absolute_data_root(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path / "local-data"))
    captured = {}

    class FakeProcess:
        pid = 987654

    def fake_popen(args, **kwargs):
        captured.update(args=args, **kwargs)
        return FakeProcess()

    monkeypatch.setattr(jobs.subprocess, "Popen", fake_popen)
    jobs.start_job("study", "mock")
    assert captured["env"]["GILJABI_DATA"] == str(store.data_root())
    if os.name == "nt":
        expected = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        assert captured["creationflags"] == expected
    else:
        assert captured["start_new_session"] is True


def test_leading_dash_journey_is_rejected():
    with pytest.raises(ValueError):
        store.journey_dir("-unsafe")


def test_status_and_store_retry_permission_error(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    original = Path.replace
    attempts = {}

    def temporarily_locked(source, target):
        key = str(target)
        attempts[key] = attempts.get(key, 0) + 1
        if attempts[key] <= 2:
            raise PermissionError("Windows reader holds target")
        return original(source, target)

    monkeypatch.setattr(Path, "replace", temporarily_locked)
    monkeypatch.setattr(store.time, "sleep", lambda _: None)
    store.save_json("study", "record.json", {"answer": 1})
    jobs._write_status("study", {"state": "done"})
    assert store.load_json("study", "record.json") == {"answer": 1}
    assert jobs.read_status("study") == {"state": "done"}
    assert attempts[str(store.journey_dir("study") / "record.json")] == 3
    assert attempts[str(store.journey_dir("study") / "status.json")] == 3


@pytest.mark.parametrize("contract,value", [
    (schemas.Journey, schemas.Journey("PyTorch", {"weekday": "30 min"})),
    (schemas.ConditionCheck, schemas.ConditionCheck("2026-11-12", "🙂", "okay")),
    (schemas.FootprintReport, schemas.FootprintReport([schemas.FootprintItem(1, "morning", ["2026-11-12"])], ["learn basics"], ["real name"])),
    (schemas.ResearchReport, schemas.ResearchReport([schemas.ResearchItem(1, "official", "https://example.org", "공식", "2026", "excerpt")], [schemas.FailureCase("not found", ["R1"])], 1)),
    (schemas.Plan, schemas.Plan(2, "MNIST", [schemas.PlanWeek(1, [schemas.PlanItem("p1", "tensors", ["F1", "R2"], ["P1", "E1"])])])),
    (schemas.RedPen, schemas.RedPen("P1", "현실 검토자", "p1", "too much", ["F1"])),
    (schemas.RedPenReport, schemas.RedPenReport([schemas.RedPen("E1", "경험 검토자", "p1", "try Colab", ["R2"])])),
    (schemas.Task, schemas.Task("t1", 1, "Monday", "run tensor", "test", "pytest", "practice.py", "test_practice.py")),
    (schemas.TaskSheet, schemas.TaskSheet(1, [schemas.Task("t1", 1, "Monday", "run tensor", "test", "pytest")])),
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


def test_literal_integer_schema_and_source_refs():
    from dataclasses import dataclass
    from typing import Literal

    @dataclass
    class Version(schemas.Contract):
        number: Literal[1, 2]

    assert Version.json_schema()["properties"]["number"] == {"type": "integer", "enum": [1, 2]}
    refs = schemas.PlanItem("p1", "lesson", ["F3", "R2"]).to_dict()["evidence_refs"]
    assert refs == ["F3", "R2"]
    assert schemas.PlanItem.json_schema()["properties"]["evidence_refs"]["items"]["pattern"]
    with pytest.raises(ValueError):
        schemas.PlanItem("p1", "lesson", ["3"])
    with pytest.raises(ValueError):
        schemas.RedPenReport([schemas.RedPen(f"P{i + 1}", "현실 검토자", "p1", "issue", ["F1"])
                              for i in range(4)])


def test_red_pen_ids_are_unique_across_reviewers():
    practical = schemas.RedPen("P1", "현실 검토자", "p1", "too much", ["F1"])
    experienced = schemas.RedPen("E1", "경험 검토자", "p1", "use Colab", ["R1"])
    assert practical.id != experienced.id
    plan_item = schemas.PlanItem("p1", "practice", ["F1", "R1"], [practical.id, experienced.id])
    assert plan_item.applied_red_pens == ["P1", "E1"]
    assert schemas.PlanItem.from_dict(plan_item.to_dict()) == plan_item
    with pytest.raises(ValueError):
        schemas.RedPen("E1", "현실 검토자", "p1", "wrong prefix", ["F1"])
    with pytest.raises(ValueError):
        schemas.RedPenReport([practical, practical])


def test_codex_arguments_strict_schema_and_fallback(tmp_path, monkeypatch):
    exe = tmp_path / "codex.exe"
    exe.write_bytes(b"fake native exe")
    monkeypatch.setattr(engine.shutil, "which", lambda name: str(exe) if name == "codex" else None)
    workspace = tmp_path / "run" / "guide_v1"
    workspace.mkdir(parents=True)
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        Path(args[args.index("-o") + 1]).write_text(json.dumps({"answer": "ok"}), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(engine.subprocess, "run", fake_run)
    agent = engine.CodexAgent()
    system = 'line1\n" & echo INJECTED'
    result = agent.json(system, "q", schemas.Plan.json_schema(), {"answer": "fallback"}, workspace)
    args, kwargs = calls[-1]
    assert result.output == {"answer": "ok"} and result.error is None
    assert args[0] == str(exe.resolve()) and args[1] == "exec" and args[-1] == "-"
    assert args[args.index("-s") + 1] == "read-only" and args[args.index("-C") + 1] == str(workspace)
    assert system in kwargs["input"] and system not in args and kwargs["cwd"] == workspace
    assert list(workspace.iterdir()) == []  # schema/answer stay outside the agent folder
    sent = json.loads(Path(args[args.index("--output-schema") + 1]).read_text(encoding="utf-8"))
    assert "source_reports" not in sent["properties"]
    assert sent["required"] == list(sent["properties"]) and sent["additionalProperties"] is False
    item = sent["properties"]["weeks"]["items"]["properties"]["items"]["items"]
    assert set(item["required"]) == set(item["properties"])

    monkeypatch.setattr(engine.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 1, "", "boom"))
    failed = agent.json("s", "u", {"type": "object"}, {"answer": "fallback"}, workspace)
    assert failed.output == {"answer": "fallback"} and "boom" in failed.error
    with pytest.raises(ValueError):
        agent.json("s", "u", {"type": "object"}, {}, workspace, web=True)


def test_codex_rejects_shim_only(monkeypatch):
    monkeypatch.setattr(engine.shutil, "which", lambda name: "C:/npm/codex.cmd" if name == "codex" else None)
    with pytest.raises(RuntimeError):
        engine.resolve_codex_executable()


def test_codex_uses_native_exe_behind_npm_shim(monkeypatch, tmp_path):
    shim = tmp_path / "codex.cmd"
    shim.write_text("@echo off")
    native = tmp_path / "node_modules" / "@openai" / "codex" / "vendor" / "x86_64-pc-windows-msvc" / "codex" / "codex.exe"
    native.parent.mkdir(parents=True)
    native.write_bytes(b"")
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "AMD64")
    monkeypatch.setattr(engine.shutil, "which", lambda name: str(shim) if name == "codex" else None)
    assert engine.resolve_codex_executable() == native.resolve()


def test_mixed_lineup_keeps_isolated_agents_on_claude():
    settings = {"engine": "claude-code+codex", "lineup": {"guide": "codex", "task_author": "claude-code"}}
    assert engine.agent_engine(settings, "guide_v1") == "codex"
    assert engine.agent_engine(settings, "guide_next") == "codex"
    assert engine.agent_engine(settings, "task_author") == "claude-code"
    assert engine.agent_engine(settings, "baseline") == "claude-code"
    for agent in ("footprint", "research", "practical", "experience"):
        assert engine.agent_engine({**settings, "lineup": {"guide": "codex"}}, agent) == "claude-code"
    assert engine.agent_engine({"engine": "mock"}, "guide_v1") == "mock"
