from __future__ import annotations

from lib.paths import abs_path
from lib.psd_io import flatten_layers
from lib.result import ok
from lib.rules import check_document
from lib.session import open_material, session_profile


def run(path: str, reset: bool = False) -> dict:
    if not path or not str(path).strip():
        raise ValueError("path 不能为空。请给出 PSD 的绝对路径，或当前能找到的相对路径。")
    session = open_material(str(path).strip(), reset=bool(reset))
    layers = flatten_layers(session.document.layers)
    hint = "已接着上次工作副本继续。若要从原素材重来，把 reset 设为 true。"
    if not session.resumed:
        hint = "已从原素材生成工作副本。下一步调用 list_layers 查看图层壳，再用 preview_layer 看单层。"
    profile = session_profile()
    report = check_document(session.document, profile)
    return ok(
        session_id=session.session_id,
        source_path=abs_path(session.source_path),
        work_psd=abs_path(session.work_psd),
        width=session.document.width,
        height=session.document.height,
        layer_count=len(layers),
        resumed=session.resumed,
        modeling_ready=report["modeling_ready"],
        hard_count=report["hard_count"],
        remaining_split_count=len(report["remaining_split"]),
        unnamed_count=len(report["unnamed_layers"]),
        paint_count=len(report["paint_layers"]),
        profile=profile,
        hint=hint + " 先把 profile 给人设确认，再拆。拆完后必须 check_split，modeling_ready 为 true 才能交付。",
    )
