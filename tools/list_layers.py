from __future__ import annotations

from lib.psd_io import iter_shells
from lib.result import ok
from lib.session import current


def run(offset: int = 0, limit: int = 50, keyword: str = "") -> dict:
    if offset < 0:
        raise ValueError("offset 不能小于 0")
    if limit <= 0 or limit > 100:
        raise ValueError("limit 必须在 1 到 100 之间")
    session = current()
    rows = iter_shells(session.document.layers, doc=session.document)
    if keyword:
        key = keyword.strip().lower()
        rows = [row for row in rows if key in str(row["name"]).lower() or key == str(row["layer_id"]).lower()]
    page = rows[offset : offset + limit]
    return ok(
        session_id=session.session_id,
        total=len(rows),
        offset=offset,
        limit=limit,
        layers=page,
        hint="只返回图层壳和分类。needs_split=true 的层必须继续拆。needs_merge=true 的线稿/阴影要用 merge_layers 合并回对应部件。未命名层不能交差。看图请用 preview_layer(layer_id)。",
    )
