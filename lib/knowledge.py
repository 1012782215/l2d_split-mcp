from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
DOCS_ROOT = PLUGIN_ROOT / "docs"
CATALOG_PATH = DOCS_ROOT / "catalog.json"


def _resolve_doc_path(relative: str) -> Path:
    path = (DOCS_ROOT / relative.replace("/", "\\")).resolve()
    plugin_resolved = PLUGIN_ROOT.resolve()
    if not (path == plugin_resolved or plugin_resolved in path.parents):
        raise ValueError(f"文档路径越界：{relative}")
    return path


def load_catalog() -> dict[str, Any]:
    if not CATALOG_PATH.is_file():
        return {"version": 0, "topics": [], "error": f"缺少 {CATALOG_PATH}"}
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def list_topics() -> dict[str, Any]:
    catalog = load_catalog()
    topics = []
    for item in catalog.get("topics", []):
        rel = str(item.get("path", ""))
        path = _resolve_doc_path(rel)
        topics.append(
            {
                "id": item.get("id"),
                "title": item.get("title"),
                "tags": item.get("tags") or [],
                "path": str(path),
                "readable": path.is_file(),
            }
        )
    return {
        "docs_root": str(DOCS_ROOT),
        "plugin_root": str(PLUGIN_ROOT),
        "topics": topics,
        "hint": "read 时用 topic=条目 id；不知道从哪看起用 user-guide 或 art-split。",
    }


def read_topic(topic_id: str) -> dict[str, Any]:
    catalog = load_catalog()
    topic_id = (topic_id or "").strip()
    if not topic_id:
        raise ValueError("请传入 topic（先用 action=list 看 id）。")
    match = None
    for item in catalog.get("topics", []):
        if str(item.get("id")) == topic_id:
            match = item
            break
    if match is None:
        known = ", ".join(str(i.get("id")) for i in catalog.get("topics", []))
        raise ValueError(f"未知 topic：{topic_id}。可选：{known}")
    path = _resolve_doc_path(str(match["path"]))
    if not path.is_file():
        raise FileNotFoundError(f"文档不存在：{path}")
    text = path.read_text(encoding="utf-8")
    return {
        "id": topic_id,
        "title": match.get("title"),
        "path": str(path),
        "content": text,
        "chars": len(text),
    }


def search_docs(query: str, limit: int = 8) -> dict[str, Any]:
    query = (query or "").strip()
    if not query:
        raise ValueError("search 需要非空 query。")
    limit = max(1, min(int(limit or 8), 20))
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    hits: list[dict[str, Any]] = []
    files: list[Path] = []
    if DOCS_ROOT.is_dir():
        files.extend(p for p in DOCS_ROOT.rglob("*.md") if p.is_file())
    for extra in (PLUGIN_ROOT / "README.md", PLUGIN_ROOT / "MCP集成方案.md", PLUGIN_ROOT / "NOTICE.md"):
        if extra.is_file():
            files.append(extra)
    seen: set[str] = set()
    for path in files:
        key = str(path.resolve())
        if key in seen:
            continue
        seen.add(key)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), start=1):
            if not pattern.search(line):
                continue
            hits.append(
                {
                    "path": str(path),
                    "line": i,
                    "snippet": line.strip()[:240],
                }
            )
            if len(hits) >= limit:
                break
        if len(hits) >= limit:
            break
    return {"query": query, "count": len(hits), "hits": hits}