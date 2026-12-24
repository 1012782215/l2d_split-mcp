from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .paths import abs_path


def dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def with_abs_paths(payload: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    out = dict(payload)
    for key in keys:
        value = out.get(key)
        if value:
            out[key] = abs_path(value)
    return out


def fail(message: str) -> dict[str, Any]:
    return {"ok": False, "error": message}


def ok(**kwargs: Any) -> dict[str, Any]:
    data = {"ok": True}
    data.update(kwargs)
    return data


def require_file(path: str, suffix: str | None = None) -> Path:
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"找不到文件：{path}")
    if suffix and target.suffix.lower() != suffix.lower():
        raise ValueError(f"文件后缀必须是 {suffix}，当前是 {target.suffix}")
    return target.resolve()
