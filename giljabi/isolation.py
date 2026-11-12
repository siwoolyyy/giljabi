"""Create a fresh file allowlist for each agent invocation."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .store import journey_dir


def prepare_run(journey: str, agent: str, files: list[str], tools: list[str],
                web: bool, engine: str) -> Path:
    """Copy only journey relative files, then write the received-file manifest."""
    if not agent or Path(agent).name != agent or agent in {".", ".."}:
        raise ValueError("Agent must be a simple folder name")
    root = journey_dir(journey).resolve()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex[:8]
    workspace = root / "runs" / stamp / agent
    workspace.mkdir(parents=True, exist_ok=False)
    copied: list[str] = []
    for name in files:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or relative == Path("받은파일.json"):
            raise ValueError(f"Invalid input file: {name}")
        source = (root / relative).resolve()
        if not source.is_relative_to(root) or not source.is_file() or "runs" in relative.parts:
            raise ValueError(f"Input must be an existing journey file: {name}")
        destination = workspace / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        copied.append(relative.as_posix())
    manifest = {"agent": agent, "files": copied, "tools": list(tools), "web": web, "engine": engine}
    (workspace / "받은파일.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return workspace
