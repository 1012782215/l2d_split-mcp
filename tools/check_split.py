from __future__ import annotations

from lib.result import ok
from lib.rules import check_document
from lib.session import confirm_profile, current, session_profile


def run(
    confirmed: bool = False,
    framing: str = "",
    body: str = "",
    enable_checks: list | None = None,
    disable_checks: list | None = None,
) -> dict:
    session = current()
    override = {
        "framing": (framing or "").strip(),
        "body": (body or "").strip(),
        "enable_checks": enable_checks or [],
        "disable_checks": disable_checks or [],
        "confirmed": bool(confirmed),
    }
    if confirmed or framing or body or enable_checks or disable_checks:
        if confirmed:
            profile = confirm_profile(override)
        else:
            from lib.profile import merge_profile, analyze_profile

            profile = merge_profile(analyze_profile(session.document), override)
    else:
        profile = session_profile()
    report = check_document(session.document, profile)
    confirm_hint = (
        "人设已确认。"
        if profile.get("confirmed")
        else "人设还是自动判断。请先把 profile 给用户看，确认后带 confirmed=true 再查一次。"
    )
    return ok(
        session_id=session.session_id,
        modeling_ready=report["modeling_ready"],
        hard_count=report["hard_count"],
        warning_count=report["warning_count"],
        violations=report["violations"],
        warnings=report["warnings"],
        remaining_split=report["remaining_split"],
        unnamed_layers=report["unnamed_layers"],
        paint_layers=report["paint_layers"],
        full_canvas_layers=report["full_canvas_layers"],
        hidden_layers=report.get("hidden_layers", []),
        red_lines=report["red_lines"],
        summary=report["summary"],
        paint_gap_checklist=report["paint_gap_checklist"],
        paint_gap_summary=report["paint_gap_summary"],
        profile=report.get("profile"),
        enabled_checks=report.get("enabled_checks", []),
        skipped_checks=report.get("skipped_checks", []),
        hint=(
            confirm_hint
            + " modeling_ready 只代表当前人设下的拆层红线通过，不代表遮挡已补完。"
            " 必须阅读 paint_gap_checklist。modeling_ready 为 false 时先把 violations 修到通过。"
            " 本工具不自动补画；清单内 prompt_zh/prompt_en 可交给支持出图的其他 MCP。"
        ),
    )
