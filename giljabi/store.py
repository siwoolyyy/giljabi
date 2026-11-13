"""Journey scoped JSON and Markdown persistence."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, TypeVar

from .schemas import Contract

T = TypeVar("T", bound=Contract)
_SAFE_NAME = re.compile(r"^[\w가-힣][\w가-힣-]*$", re.UNICODE)


def data_root() -> Path:
    configured = os.environ.get("GILJABI_DATA")
    return (Path(configured).expanduser() if configured else Path(__file__).resolve().parent.parent / "data").resolve()


def journey_dir(journey: str) -> Path:
    if not journey or not _SAFE_NAME.fullmatch(journey) or journey in {".", ".."}:
        raise ValueError("Journey ID must be a simple folder name")
    return data_root() / journey


def _file(journey: str, name: str, suffix: str) -> Path:
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or path.suffix != suffix:
        raise ValueError(f"Expected a relative {suffix} path")
    return journey_dir(journey) / path


def replace_with_retry(source: Path, target: Path, attempts: int = 5) -> None:
    """Windows readers can briefly prevent replacing an open status/JSON file."""
    for attempt in range(attempts):
        try:
            source.replace(target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.02 * (attempt + 1))


def save_json(journey: str, name: str, value: Contract | dict[str, Any] | list[Any]) -> Path:
    target = _file(journey, name, ".json")
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = value.to_dict() if isinstance(value, Contract) else value
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    replace_with_retry(temporary, target)
    return target


def load_json(journey: str, name: str, contract: type[T] | None = None) -> T | Any:
    value = json.loads(_file(journey, name, ".json").read_text(encoding="utf-8"))
    return contract.from_dict(value) if contract else value


def save_markdown(journey: str, name: str, content: str) -> Path:
    target = _file(journey, name, ".md")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def load_markdown(journey: str, name: str) -> str:
    return _file(journey, name, ".md").read_text(encoding="utf-8")
