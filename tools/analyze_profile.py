from __future__ import annotations

from lib.profile import analyze_profile as analyze_doc
from lib.result import ok
from lib.session import confirm_profile, current, session_profile


def run(
    confirmed: bool = False,
    framing: str = "",
    body: str = "",
    enable_checks: list | None = None,
    disable_checks: list | None = None,
) -> dict:
    session = current()
    auto = analyze_doc(session.document)
    override = {
        "framing": framing.strip(),
        "body": body.strip(),
        "enable_checks": enable_checks or [],
        "disable_checks": disable_checks or [],
        "confirmed": bool(confirmed),
    }
    if confirmed:
        profile = confirm_profile(override)
        hint = "已按你确认的人设保存。后续 check_split 会用这套启用/跳过的校验。"
    else:
        profile = session_profile() if session.profile_confirmed else auto
        hint = (
            "这是自动分析结果，还没有确认。请把 framing/body 和将启用、将跳过的校验给用户看。"
            "用户确认后，再调用 analyze_profile 且 confirmed=true；若判断错了，同时传入 framing、body 或 disable_checks。"
        )
    return ok(
        session_id=session.session_id,
        profile=profile,
        auto_profile=auto,
        confirmed=bool(profile.get("confirmed")),
        enabled_checks=profile.get("enabled_checks", []),
        skipped_checks=profile.get("skipped_checks", []),
        hint=hint,
    )
