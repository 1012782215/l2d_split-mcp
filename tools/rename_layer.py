from __future__ import annotations

from lib.result import ok
from lib.rules import is_placeholder_part_name
from lib.session import current, get_layer, persist


def run(layer_id: str, name: str, confirmed: bool = False) -> dict:
    session = current()
    layer = get_layer(layer_id)
    new_name = (name or "").strip()
    if not new_name:
        raise ValueError("新名字不能为空。请改成 眼白L、前发、外套L 这类建模部件名。")
    if is_placeholder_part_name(new_name):
        raise ValueError(f"{new_name} 不是建模部件名。")
    if not confirmed:
        return ok(
            confirmed=False,
            session_id=session.session_id,
            layer_id=layer.layer_id,
            old_name=layer.name,
            new_name=new_name,
            hint="这是改名预览，尚未改图层。确认后用同样参数再调一次，并把 confirmed 设为 true。未命名但已经是单一部件的层，应改名，不要硬拆。",
        )
    old_name = layer.name
    layer.name = new_name
    persist()
    return ok(
        confirmed=True,
        session_id=session.session_id,
        layer_id=layer.layer_id,
        old_name=old_name,
        new_name=layer.name,
        work_psd=session.work_psd,
        hint="已改名。若这一层仍含多个可动部件，继续 split_layer。",
    )
