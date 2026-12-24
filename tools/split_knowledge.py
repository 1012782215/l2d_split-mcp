from __future__ import annotations

from lib.knowledge import list_topics, read_topic, search_docs
from lib.result import ok


def run(action: str = "list", topic: str = "", query: str = "", limit: int = 8) -> dict:
    action = (action or "list").strip().lower()
    if action == "list":
        return ok(**list_topics())
    if action == "read":
        data = read_topic(topic)
        return ok(**data)
    if action == "search":
        data = search_docs(query, limit=limit)
        return ok(**data)
    raise ValueError("action 只能是 list、read、search。")