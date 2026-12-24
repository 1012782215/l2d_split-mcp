from __future__ import annotations

import json
from typing import Any

from lib.result import ok
from lib.session import current
from lib.split_ops import apply_merge, preview_merge


def _parse_ids(layer_ids: Any) -> list[str]:
    if layer_ids is None or layer_ids == "":
        return []
    if isinstance(layer_ids, str):
        text = layer_ids.strip()
        if text.startswith("["):
            layer_ids = json.loads(text)
        else:
            layer_ids = [item.strip() for item in text.split(",") if item.strip()]
    if not isinstance(layer_ids, list):
        raise ValueError("layer_ids 必须是图层 id 数组，或逗号分隔字符串")
    return [str(item).strip() for item in layer_ids if str(item).strip()]


def run(layer_ids: Any = None, name: str = "", group: str = "", confirmed: bool = False) -> dict:
    session = current()
    ids = _parse_ids(layer_ids)
    if not confirmed:
        plan = preview_merge(ids, name)
        plan.pop("merged_layer", None)
        return ok(
            confirmed=False,
            session_id=session.session_id,
            plan=plan,
            hint="这是合并预览，尚未改图层。确认后用同样参数再调一次，并把 confirmed 设为 true。轮廓线要合并进对应部件，不要单独留下。",
        )
    result = apply_merge(ids, name, group)
    return ok(
        confirmed=True,
        session_id=session.session_id,
        result=result,
        work_psd=session.work_psd,
        hint="已把线稿/填色/阴影合并成一个部件层。原层已删除。继续拆下一层，最后 check_split。",
    )
