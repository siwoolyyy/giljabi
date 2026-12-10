"""Agent engines adapted from mafia/game/llm.py for isolated journeys."""
from __future__ import annotations

import json
import os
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
    return value if isinstance(value, dict) else None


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
        args += ["--json-schema", json.dumps(schema, ensure_ascii=False),
                 "--tools", ",".join(allowed),
                 "--allowedTools", ",".join(allowed),
                 "--permission-mode", "acceptEdits", "--strict-mcp-config",
                 "--disable-slash-commands", "--no-session-persistence", "--effort", self.effort]
        if restricted:
            args.append("--restricted")
        if self.model:
            args += ["--model", self.model]
        # The native executable preserves argv boundaries; prompts remain on stdin.
        prompt = f"[Instructions]\n{system}\n\n[Request]\n{user}"
        self.last_argv = args.copy()
        try:
            creation = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
            proc = subprocess.run(args, input=prompt, cwd=workspace, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=AGENT_TIMEOUT_SEC,
                                  **creation)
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


def strict_schema(schema: Any) -> Any:
    """Codex structured output needs every property required and no free-form maps.

    Free-form maps (e.g. Plan.source_reports) are filled by our code, so they are dropped.
    """
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {key: strict_schema(value) for key, value in schema.items()}
    if isinstance(result.get("properties"), dict):
        result["properties"] = {
            name: value for name, value in result["properties"].items()
            if not (isinstance(value, dict) and "properties" not in value
                    and isinstance(value.get("additionalProperties"), dict))}
        result["required"] = list(result["properties"])
        result["additionalProperties"] = False
    return result


def _npm_codex_native(shim: Path) -> Path | None:
    """npm on Windows installs a codex.cmd shim; the real codex.exe sits under node_modules/@openai."""
    package_root = shim.parent / "node_modules" / "@openai"
    if not package_root.is_dir():
        return None
    natives = sorted(p for p in package_root.rglob("codex.exe") if p.is_file())
    arm = os.environ.get("PROCESSOR_ARCHITECTURE", "").upper() == "ARM64"
    preferred = [p for p in natives if ("aarch64" in str(p) or "arm64" in str(p)) == arm]
    return (preferred or natives or [None])[0]


def resolve_codex_executable() -> Path:
    found = shutil.which("codex")
    if found:
        path = Path(found)
        if path.suffix.lower() in {".cmd", ".bat", ".ps1"}:
            native = _npm_codex_native(path)
            if native:
                return native.resolve()
        elif path.is_file():
            return path.resolve()
    native = shutil.which("codex.exe")
    if native and Path(native).is_file():
        return Path(native).resolve()
    raise RuntimeError("Codex native executable (codex.exe) not found; a .cmd/.bat shim cannot be used safely")


class CodexAgent:
    """Codex CLI in a read-only sandbox; reads are NOT limited to the workspace."""
    label = "codex"
    tools = ["Codex read-only sandbox"]

    def __init__(self, model: str | None = None, effort: str = "low"):
        self.exe = resolve_codex_executable()
        self.model = model
        self.effort = effort
        self.last_error: str | None = None
        self.last_argv: list[str] = []

    def json(self, system: str, user: str, schema: dict, fallback: dict,
             workspace: Path | None = None, *, tools: list[str] | None = None,
             restricted: bool = True, web: bool = False) -> AgentResult:
        if workspace is None:
            raise ValueError("에이전트 작업 폴더가 필요합니다")
        if web:
            raise ValueError("Codex는 웹 조사 에이전트에 쓰지 않습니다 (실제 연 URL을 확인할 수 없음)")
        # Schema and answer live beside the workspace so the agent folder holds only its inputs.
        schema_file = workspace.parent / f"{workspace.name}.codex-schema.json"
        answer_file = workspace.parent / f"{workspace.name}.codex-answer.json"
        schema_file.write_text(json.dumps(strict_schema(schema), ensure_ascii=False), encoding="utf-8")
        answer_file.unlink(missing_ok=True)
        args = [str(self.exe), "exec", "--output-schema", str(schema_file), "-o", str(answer_file),
                "-C", str(workspace), "-s", "read-only",
                "--skip-git-repo-check", "--ephemeral", "--color", "never",
                "-c", f'model_reasoning_effort="{self.effort}"']
        if self.model:
            args += ["-m", self.model]
        args.append("-")  # the prompt comes from stdin
        prompt = f"[Instructions]\n{system}\n\n[Request]\n{user}"
        self.last_argv = args.copy()
        try:
            creation = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
            proc = subprocess.run(args, input=prompt, cwd=workspace, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=AGENT_TIMEOUT_SEC,
                                  **creation)
            if proc.returncode:
                raise RuntimeError(f"종료 코드 {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-300:]}")
            output = json.loads(answer_file.read_text(encoding="utf-8-sig"))
            if not isinstance(output, dict):
                raise ValueError("구조화된 응답이 JSON 객체가 아닙니다")
            self.last_error = None
            return AgentResult(output)
        except subprocess.TimeoutExpired:
            self.last_error = f"Codex 응답이 {AGENT_TIMEOUT_SEC}초 안에 오지 않았습니다"
        except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
            self.last_error = f"Codex 오류: {exc}"
        return AgentResult(output=fallback, error=self.last_error)


ENGINES = ("mock", "claude-code", "claude-code+codex")
AGENT_ENGINES = ("claude-code", "codex")
# Agents whose input isolation or web URL checks matter stay on Claude Code (restricted reads).
CODEX_ROLES = {
    "guide": ("guide_v1", "guide_v2", "guide_next"),
    "task_author": ("task_author",),
    "baseline": ("baseline",),
}
CODEX_ROLE_LABELS = {"guide": "길잡이 (계획 v1·v2·다음 2주)", "task_author": "과제 출제자",
                     "baseline": "단일 에이전트 (비교 모드)"}
DEFAULT_LINEUP = {"guide": "codex", "task_author": "codex", "baseline": "claude-code"}


def agent_engine(settings: dict, agent: str) -> str:
    """Resolve which engine one agent uses under the journey settings."""
    engine = settings.get("engine", "mock")
    if engine != "claude-code+codex":
        return engine
    lineup = {**DEFAULT_LINEUP, **settings.get("lineup", {})}
    for role, agents in CODEX_ROLES.items():
        if agent in agents and lineup.get(role) in AGENT_ENGINES:
            return lineup[role]
    return "claude-code"


def make_llm(engine: str, model: str | None = None, effort: str = "low") -> MockLLM | ClaudeCodeAgent | CodexAgent:
    if engine == "mock":
        return MockLLM()
    if engine == "claude-code":
        return ClaudeCodeAgent(model=model, effort=effort)
    if engine == "codex":
        return CodexAgent(model=model, effort=effort)
    raise ValueError(f"Unknown engine: {engine}")
