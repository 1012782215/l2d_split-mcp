from __future__ import annotations

from lib.psd_io import find_layer
from lib.result import ok
from lib.session import current, persist
from lib.split_ops import _find_parent_list


def run(layer_id: str, confirmed: bool = False) -> dict:
    session = current()
    layer = find_layer(session.document.layers, layer_id)
    if layer is None:
        raise KeyError(f"找不到图层 {layer_id}。请先调用 list_layers。")
    if not confirmed:
        return ok(
            confirmed=False,
            session_id=session.session_id,
            layer_id=layer.layer_id,
            layer_name=layer.name,
            visible=layer.visible,
            hint="这是删除预览，尚未改图层。有像素的备份层、重复层、残留层应删除，不能只隐藏。确认后用同样参数再调一次，并把 confirmed 设为 true。",
        )
    parent = _find_parent_list(session.document.layers, layer_id)
    if parent is None:
        raise RuntimeError(f"无法定位图层 {layer_id}")
    parent[:] = [item for item in parent if item.layer_id != layer_id]
    persist()
    return ok(
        confirmed=True,
        session_id=session.session_id,
        layer_id=layer_id,
        layer_name=layer.name,
        work_psd=session.work_psd,
        hint="已删除该层。Cubism 会导入隐藏层，所以残留层不能只靠隐藏交差。",
    )
