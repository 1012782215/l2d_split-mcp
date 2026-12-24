from __future__ import annotations

import json
from typing import Any

from lib.paths import WORKSPACE_DIR, abs_path
from lib.psd_io import layer_preview_image
from lib.result import ok
from lib.session import current, get_layer
from lib.split_ops import apply_split, inspect_layer, preview_split, save_preview_png
from lib.vision import propose_parts, vision_ready


def _parse_parts(parts: Any) -> list[dict]:
    if parts is None or parts == "":
        return []
    if isinstance(parts, str):
        parts = json.loads(parts)
    if not isinstance(parts, list):
        raise ValueError("parts 必须是数组，或数组的 JSON 字符串")
    return parts


def run(layer_id: str, parts: Any = None, confirmed: bool = False) -> dict:
    if not layer_id:
        raise ValueError("layer_id 不能为空")
    session = current()
    layer = get_layer(layer_id)
    parsed = _parse_parts(parts)
    preview_path = WORKSPACE_DIR / "previews" / session.session_id / f"{layer.layer_id}.png"
    save_preview_png(layer_preview_image(session.document, layer), preview_path)
    info = inspect_layer(layer_id)
    if not info["needs_split"]:
        return ok(
            confirmed=False,
            skipped=True,
            preview_path=abs_path(preview_path),
            role=info["role"],
            needs_split=False,
            layer_id=layer.layer_id,
            layer_name=layer.name,
            hint="这一层已经是单一部件或背景，按建模要求不再拆。若 needs_merge 为 true，导入前还要把线稿填色阴影合并进对应部件。",
        )
    if not parsed:
        if not vision_ready():
            raise ValueError(
                "未传入 parts，且未配置视觉模型。请提供部件方案："
                "[{name, group, bbox 或 x,y,width,height, polygon}, ...]。polygon 必填。"
            )
        parsed = propose_parts(str(preview_path), layer.name, info["role"])
        if not parsed:
            return ok(
                confirmed=False,
                skipped=True,
                preview_path=abs_path(preview_path),
                role=info["role"],
                needs_split=False,
                hint="视觉模型认为这一层已经是单一部件，不再拆。",
            )
    if not confirmed:
        plan = preview_split(layer_id, parsed)
        return ok(
            confirmed=False,
            skipped=False,
            preview_path=abs_path(preview_path),
            role=info["role"],
            needs_split=True,
            plan=plan,
            hint="这是预览，尚未改图层。方案必须带 polygon，且不能违反建模红线。确认后用同样参数再调一次，并把 confirmed 设为 true。",
        )
    result = apply_split(layer_id, parsed)
    return ok(
        confirmed=True,
        skipped=False,
        preview_path=abs_path(preview_path),
        result=result,
        work_psd=abs_path(session.work_psd),
        hint="这一层已按部件拆完。可继续处理下一层，最后 save_psd，再用 export_texture 生成 texture_00.png。导出的是素材拆分稿，还不是载入用 PSD。",
    )
