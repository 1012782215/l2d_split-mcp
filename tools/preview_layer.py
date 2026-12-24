from __future__ import annotations

from lib.classify import classify_layer
from lib.paths import WORKSPACE_DIR, abs_path
from lib.psd_io import layer_preview_image
from lib.result import ok
from lib.session import current, get_layer
from lib.split_ops import save_preview_png


def run(layer_id: str) -> dict:
    if not layer_id:
        raise ValueError("layer_id 不能为空")
    session = current()
    layer = get_layer(layer_id)
    image = layer_preview_image(session.document, layer)
    out = WORKSPACE_DIR / "previews" / session.session_id / f"{layer.layer_id}.png"
    save_preview_png(image, out)
    info = classify_layer(layer, session.document)
    hint = "预览已落盘。若 needs_split 为 true，再给 split_layer 传入部件方案。"
    if not info["needs_split"]:
        hint = "这一层看起来已经是单一部件、绘画碎层或背景，通常不用再拆。"
    return ok(
        layer_id=layer.layer_id,
        name=layer.name,
        kind=layer.kind,
        preview_path=abs_path(out),
        width=session.document.width,
        height=session.document.height,
        role=info["role"],
        needs_split=info["needs_split"],
        needs_merge=info.get("needs_merge", False),
        content_bbox=info["content_bbox"],
        hint=hint,
    )
