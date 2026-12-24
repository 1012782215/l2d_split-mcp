from __future__ import annotations

from pathlib import Path

from lib.atlas import DEFAULT_SIZE, pack_atlas
from lib.paths import WORKSPACE_DIR, abs_path, ensure_workspace
from lib.result import ok
from lib.rules import check_document
from lib.session import current, session_profile


def run(path: str = "", size: int = DEFAULT_SIZE, include_hidden: bool = False) -> dict:
    session = current()
    ensure_workspace()
    if path.strip():
        target = Path(path.strip())
        if not target.is_absolute():
            target = (WORKSPACE_DIR / "exports" / target).resolve()
        out_dir = target if target.suffix == "" else target.parent
        if target.suffix.lower() == ".png":
            out_dir = target.parent
    else:
        out_dir = (WORKSPACE_DIR / "exports" / session.session_id).resolve()

    packed = pack_atlas(
        session.document,
        out_dir,
        size=int(size or DEFAULT_SIZE),
        include_hidden=bool(include_hidden),
    )
    report = check_document(session.document, session_profile())
    note = "这是拆分部件图集，方便查看。还不是 Cubism 导出的运行时贴图。"
    if not report["modeling_ready"]:
        note = "图集已导出供查看，但当前拆分未通过建模红线检查，不能当作建模可用成品。"
    return ok(
        session_id=session.session_id,
        texture_00=abs_path(packed["texture_00"]),
        sheets=[{**sheet, "path": abs_path(sheet["path"])} for sheet in packed["sheets"]],
        atlas_size=packed["atlas_size"],
        sheet_count=packed["sheet_count"],
        part_count=packed["part_count"],
        include_hidden=packed["include_hidden"],
        modeling_ready=report["modeling_ready"],
        hard_count=report["hard_count"],
        remaining_split_count=len(report["remaining_split"]),
        unnamed_count=len(report["unnamed_layers"]),
        paint_count=len(report["paint_layers"]),
        violations=report["violations"],
        export_note=note,
    )
