from __future__ import annotations

from lib.result import ok
from lib.session import current, get_layer, persist


def run(layer_id: str, confirmed: bool = False) -> dict:
    session = current()
    layer = get_layer(layer_id)
    if not confirmed:
        return ok(
            confirmed=False,
            session_id=session.session_id,
            layer_id=layer.layer_id,
            layer_name=layer.name,
            visible=layer.visible,
            hint="这是隐藏预览，尚未改图层。空层可以隐藏。有像素的备份层和残留层必须用 delete_layer 删除，因为 Cubism 会导入隐藏层。确认后用同样参数再调一次，并把 confirmed 设为 true。",
        )
    layer.visible = False
    persist()
    return ok(
        confirmed=True,
        session_id=session.session_id,
        layer_id=layer.layer_id,
        layer_name=layer.name,
        visible=False,
        work_psd=session.work_psd,
        hint="已隐藏该层。有像素的隐藏层仍会让 check_split 失败。备份和残留层请改用 delete_layer。",
    )
