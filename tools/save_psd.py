from __future__ import annotations

from lib.paths import abs_path
from lib.result import ok
from lib.rules import check_document
from lib.session import current, save_work, session_profile


def run(path: str = "") -> dict:
    session = current()
    saved = save_work(path.strip() or None)
    report = check_document(session.document, session_profile())
    hint = "这是素材拆分稿，还不是载入用 PSD。载入前仍需合并线稿上色、清同名层。"
    if not report["modeling_ready"]:
        hint = "已保存工作副本，但未通过建模红线检查，不能当作建模可用成品交付。请先调用 check_split 查看 violations。"
    return ok(
        session_id=session.session_id,
        source_path=abs_path(session.source_path),
        saved_path=saved,
        work_psd=abs_path(session.work_psd),
        modeling_ready=report["modeling_ready"],
        hard_count=report["hard_count"],
        warning_count=report["warning_count"],
        remaining_split_count=len(report["remaining_split"]),
        unnamed_count=len(report["unnamed_layers"]),
        paint_count=len(report["paint_layers"]),
        violations=report["violations"],
        warnings=report["warnings"],
        export_note=hint,
    )
