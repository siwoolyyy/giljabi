"""Agent engines adapted from mafia/game/llm.py for isolated journeys."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

AGENT_TIMEOUT_SEC = 240


@dataclass
class AgentResult:
    output: dict[str, Any]
    fetched_urls: list[str] = field(default_factory=list)
    searched_queries: list[str] = field(default_factory=list)
    error: str | None = None


def _message_blocks(event: dict[str, Any]) -> list[dict[str, Any]]:
    message = event.get("message")
    content = message.get("content", []) if isinstance(message, dict) else []
    return [block for block in content if isinstance(block, dict)]


def _structured_output(event: dict[str, Any]) -> dict[str, Any] | None:
    value = event.get("structured_output")
    if isinstance(value, dict):
        return value
    # Claude's JSON mode without --json-schema carries the answer in result.
    raw = event.get("result")
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, dict) else None
    return None


def parse_stream_json(stdout: str) -> tuple[dict[str, Any], list[str], list[str]]:
    """Extract the final structured result and actual web tool inputs."""
    output: dict[str, Any] | None = None
    fetches: list[tuple[str, str]] = []
    successful_fetches: set[str] = set()
    queries: list[str] = []
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        for tool in _message_blocks(event):
            if tool.get("type") == "tool_result":
                if not tool.get("is_error") and isinstance(tool.get("tool_use_id"), str):
                    successful_fetches.add(tool["tool_use_id"])
                continue
            if tool.get("type") != "tool_use":
                continue
            inputs = tool.get("input", {})
            if not isinstance(inputs, dict):
                continue
            if tool.get("name") == "WebFetch":
                url = inputs.get("url")
                if isinstance(url, str) and isinstance(tool.get("id"), str):
                    fetches.append((tool["id"], url))
            elif tool.get("name") == "WebSearch":
                query = inputs.get("query")
                if isinstance(query, str) and query not in queries:
                    queries.append(query)
        if event.get("type") == "result":
            if event.get("is_error"):
                raise RuntimeError(str(event.get("result", "Claude result error"))[:300])
            output = _structured_output(event)
    if not isinstance(output, dict):
        raise ValueError("구조화된 응답(structured_output)이 없습니다")
    urls: list[str] = []
    for tool_id, url in fetches:
        if tool_id in successful_fetches and url not in urls:
            urls.append(url)
    return output, urls, queries


def resolve_claude_executable() -> Path:
    """Resolve a native executable; never pass free text through a shell shim."""
    found = shutil.which("claude")
    if found:
        path = Path(found)
        if path.suffix.lower() in {".cmd", ".bat", ".ps1"}:
            native = path.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
            if native.is_file():
                return native.resolve()
        elif path.is_file():
            return path.resolve()
    native = shutil.which("claude.exe")
    if native and Path(native).is_file():
        return Path(native).resolve()
    raise RuntimeError("Claude Code native executable (claude.exe) not found; a .cmd/.bat shim cannot be used safely")


class MockLLM:
    label = "mock"
    last_error: str | None = None

    def json(self, system: str, user: str, schema: dict, fallback: dict,
             workspace: Path | None = None, *, tools: list[str] | None = None,
             restricted: bool = True, web: bool = False) -> AgentResult:
        return AgentResult(output=fallback)


class ClaudeCodeAgent:
    label = "claude-code"

    def __init__(self, model: str | None = None, effort: str = "low"):
        self.exe = resolve_claude_executable()
        self.model = model
        self.effort = effort
        self.last_error: str | None = None
        self.last_argv: list[str] = []

    def json(self, system: str, user: str, schema: dict, fallback: dict,
             workspace: Path | None = None, *, tools: list[str] | None = None,
             restricted: bool = True, web: bool = False) -> AgentResult:
        if workspace is None:
            raise ValueError("에이전트 작업 폴더가 필요합니다")
        allowed = list(tools if tools is not None else ["Read", "Write"])
        args = [str(self.exe), "-p", "--output-format", "stream-json" if web else "json"]
        if web:
            args.append("--verbose")
        args += ["--tools", ",".join(allowed),
                 "--allowedTools", ",".join(allowed),
                 "--permission-mode", "acceptEdits", "--strict-mcp-config",
                 "--disable-slash-commands", "--no-session-persistence", "--effort", self.effort]
        if restricted:
            args.append("--restricted")
        if self.model:
            args += ["--model", self.model]
        # Both prompts and the variable schema travel on stdin, never in argv.
        prompt = (f"[Instructions]\n{system}\n\n[Request]\n{user}\n\n"
                  f"Return one JSON object matching this schema exactly:\n"
                  f"{json.dumps(schema, ensure_ascii=False)}")
        self.last_argv = args.copy()
        try:
            proc = subprocess.run(args, input=prompt, cwd=workspace, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=AGENT_TIMEOUT_SEC)
            if proc.returncode:
                raise RuntimeError(f"종료 코드 {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-300:]}")
            if web:
                output, urls, queries = parse_stream_json(proc.stdout)
            else:
                event = json.loads(proc.stdout)
                if event.get("is_error"):
                    raise RuntimeError(str(event.get("result", "Claude result error"))[:300])
                output, urls, queries = _structured_output(event), [], []
                if not isinstance(output, dict):
                    raise ValueError("구조화된 응답(structured_output)이 없습니다")
            self.last_error = None
            return AgentResult(output, urls, queries)
        except subprocess.TimeoutExpired:
            self.last_error = f"Claude 응답이 {AGENT_TIMEOUT_SEC}초 안에 오지 않았습니다"
        except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
            self.last_error = f"Claude 오류: {exc}"
        return AgentResult(output=fallback, error=self.last_error)


ENGINES = ("mock", "claude-code")


def make_llm(engine: str, model: str | None = None, effort: str = "low") -> MockLLM | ClaudeCodeAgent:
    if engine == "mock":
        return MockLLM()
    if engine == "claude-code":
        return ClaudeCodeAgent(model=model, effort=effort)
    raise ValueError(f"Unknown engine: {engine}")
