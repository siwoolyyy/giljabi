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


def _tool_uses(event: dict[str, Any]) -> list[dict[str, Any]]:
    """Accept Claude's assistant events and raw stream content-block events."""
    candidates: list[Any] = [event]
    message = event.get("message")
    if isinstance(message, dict):
        candidates.extend(message.get("content", []))
    wrapped = event.get("event")
    if isinstance(wrapped, dict):
        candidates.append(wrapped.get("content_block", {}))
    candidates.append(event.get("content_block", {}))
    return [item for item in candidates if isinstance(item, dict) and item.get("type") == "tool_use"]


def parse_stream_json(stdout: str) -> tuple[dict[str, Any], list[str], list[str]]:
    """Extract the final structured result and actual web tool inputs."""
    output: dict[str, Any] | None = None
    urls: list[str] = []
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
        for tool in _tool_uses(event):
            inputs = tool.get("input", {})
            if not isinstance(inputs, dict):
                continue
            if tool.get("name") == "WebFetch":
                url = inputs.get("url")
                if isinstance(url, str) and url not in urls:
                    urls.append(url)
            elif tool.get("name") == "WebSearch":
                query = inputs.get("query")
                if isinstance(query, str) and query not in queries:
                    queries.append(query)
        if event.get("type") == "result":
            if event.get("is_error"):
                raise RuntimeError(str(event.get("result", "Claude result error"))[:300])
            output = event.get("structured_output")
    if not isinstance(output, dict):
        raise ValueError("구조화된 응답(structured_output)이 없습니다")
    return output, urls, queries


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
        self.exe = shutil.which("claude")
        if self.exe is None:
            raise RuntimeError("'claude' 명령을 찾을 수 없습니다. 설치하고 로그인했는지 확인하세요.")
        self.model = model
        self.effort = effort
        self.last_error: str | None = None

    def json(self, system: str, user: str, schema: dict, fallback: dict,
             workspace: Path | None = None, *, tools: list[str] | None = None,
             restricted: bool = True, web: bool = False) -> AgentResult:
        if workspace is None:
            raise ValueError("에이전트 작업 폴더가 필요합니다")
        allowed = list(tools if tools is not None else ["Read", "Write"])
        args = [self.exe, "-p", "--output-format", "stream-json" if web else "json"]
        if web:
            args.append("--verbose")
        args += ["--json-schema", json.dumps(schema, ensure_ascii=False),
                 "--system-prompt", system, "--tools", ",".join(allowed),
                 "--allowedTools", ",".join(allowed),
                 "--permission-mode", "acceptEdits", "--strict-mcp-config",
                 "--disable-slash-commands", "--no-session-persistence", "--effort", self.effort]
        if restricted:
            args.append("--restricted")
        if self.model:
            args += ["--model", self.model]
        try:
            proc = subprocess.run(args, input=user, cwd=workspace, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=AGENT_TIMEOUT_SEC)
            if proc.returncode:
                raise RuntimeError(f"종료 코드 {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-300:]}")
            if web:
                output, urls, queries = parse_stream_json(proc.stdout)
            else:
                event = json.loads(proc.stdout)
                if event.get("is_error"):
                    raise RuntimeError(str(event.get("result", "Claude result error"))[:300])
                output, urls, queries = event.get("structured_output"), [], []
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
