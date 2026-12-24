from __future__ import annotations

from typing import Any

from .psd_io import PsdDocument, flatten_layers
from .rules import (
    EYE_BALL,
    EYE_LID,
    EYE_WHITE,
    HAIR_BACK,
    HAIR_FRONT,
    HAIR_SIDE,
    is_background_name,
    is_paint_name,
    is_unnamed_name,
    layer_content_box,
    strip_side,
)

ANIMAL_EAR_TOKENS = ("兽耳", "猫耳", "狐耳", "犬耳", "狼耳", "兔耳", "ケモ耳", "动物耳")
HORN_TOKENS = ("龙角", "鬼角", "犄角")
TAIL_TOKENS = ("尾巴", "尻尾", "龙尾")
WING_TOKENS = ("翅膀", "羽翼", "龙翼")
LEG_TOKENS = ("腿", "大腿", "小腿", "脚", "鞋", "靴")
PAW_TOKENS = ("爪", "前足", "后足", "肉球")
CREATURE_TOKENS = ("鳞", "鳞片", "龙身", "龙翼", "龙尾")
HAIR_TOKENS = HAIR_FRONT + HAIR_SIDE + HAIR_BACK + ("头发", "刘海", "呆毛", "马尾", "双马尾")
HUMAN_EAR_NAMES = {"耳", "耳朵"}
SD_TOKENS = ("二头身", "Q版", "SD", "q版")

CHECK_LABELS = {
    "universal": "通用红线：未命名、同名、一部件一层、线稿合并、左右成对、禁止矩形硬切",
    "human_eyes": "人眼：每侧睫毛/眼珠/眼白",
    "human_mouth": "人嘴：上唇、下唇、口腔",
    "human_hair": "人类头发：前发、侧发、后发",
    "human_ears": "人类耳朵：与脸分离，不吞脸颊",
    "animal_ears": "兽耳：左右分开，不套人耳吞脸规则",
    "require_hair_sides": "头发必须左右侧发成对",
    "require_back_hair_covers_head": "后发要盖住头顶或后脑",
    "require_legs": "全身才要求腿/鞋按需要拆开",
}


def _names(doc: PsdDocument) -> list[str]:
    names = []
    for layer in flatten_layers(doc.layers):
        if layer.kind != "pixel":
            continue
        name = (layer.name or "").strip()
        if not name or is_background_name(name):
            continue
        names.append(name)
    return names


def _has_token(names: list[str], tokens: tuple[str, ...]) -> bool:
    return any(any(token in name for token in tokens) for name in names)


def _human_ears(names: list[str]) -> bool:
    for name in names:
        base = strip_side(name)
        if base in HUMAN_EAR_NAMES or name in HUMAN_EAR_NAMES:
            if not any(token in name for token in ANIMAL_EAR_TOKENS):
                return True
    return False


def _face_ratio(doc: PsdDocument) -> float | None:
    for layer in flatten_layers(doc.layers):
        if layer.kind != "pixel":
            continue
        name = (layer.name or "").strip()
        if name in {"脸", "轮廓"} or name.endswith("脸"):
            box = layer_content_box(layer)
            height = max(1, box[3] - box[1])
            return height / max(1, doc.height)
    return None


def _layering(names: list[str]) -> str:
    if not names:
        return "unknown"
    unnamed = sum(1 for name in names if is_unnamed_name(name))
    paint = sum(1 for name in names if is_paint_name(name))
    if unnamed / len(names) >= 0.35:
        return "mixed"
    if paint / len(names) >= 0.25:
        return "paint"
    return "parts"


def default_checks(profile: dict[str, Any]) -> dict[str, bool]:
    structures = profile.get("structures") or {}
    body = profile.get("body") or "unknown"
    framing = profile.get("framing") or "unknown"
    humanish = body in {"humanoid", "sd", "chibi", "unknown"}
    return {
        "universal": True,
        "human_eyes": bool(structures.get("human_eyes")) or (humanish and bool(structures.get("any_eyes"))),
        "human_mouth": bool(structures.get("human_mouth")) or (humanish and bool(structures.get("any_mouth"))),
        "human_hair": bool(structures.get("human_hair")),
        "human_ears": bool(structures.get("human_ears")) and body not in {"animal", "creature", "mascot"},
        "animal_ears": bool(structures.get("animal_ears")),
        "require_hair_sides": bool(structures.get("human_hair")) and body in {"humanoid", "unknown"},
        "require_back_hair_covers_head": bool(structures.get("human_hair")) and framing != "portrait",
        "require_legs": framing == "full",
    }


def analyze_profile(doc: PsdDocument) -> dict[str, Any]:
    names = _names(doc)
    structures = {
        "any_eyes": _has_token(names, EYE_WHITE + EYE_BALL + EYE_LID + ("眼", "眼睛")),
        "human_eyes": _has_token(names, EYE_WHITE + EYE_BALL + EYE_LID),
        "any_mouth": _has_token(names, ("嘴", "嘴巴", "上唇", "下唇", "口腔")),
        "human_mouth": _has_token(names, ("上唇", "下唇", "口腔", "上嘴皮", "下嘴皮")),
        "human_hair": _has_token(names, HAIR_TOKENS),
        "human_ears": _human_ears(names),
        "animal_ears": _has_token(names, ANIMAL_EAR_TOKENS),
        "horns": _has_token(names, HORN_TOKENS) or any(name in {"角", "角L", "角R"} or name.startswith("角") for name in names),
        "tail": _has_token(names, TAIL_TOKENS) or any(strip_side(name) in {"尾", "尾巴"} for name in names),
        "wings": _has_token(names, WING_TOKENS),
        "legs": _has_token(names, LEG_TOKENS),
        "paws": _has_token(names, PAW_TOKENS),
        "hands": _has_token(names, ("手", "手臂", "上臂", "前臂")),
        "face": any(name in {"脸", "轮廓"} or name.endswith("脸") for name in names),
    }

    reasons: list[str] = []
    body = "unknown"
    if _has_token(names, CREATURE_TOKENS) or (structures["wings"] and structures["tail"] and not structures["human_hair"]):
        body = "creature"
        reasons.append("图层里有鳞、翼、尾等非人结构，且没有人类头发分层。")
    elif structures["animal_ears"] or structures["paws"]:
        body = "animal"
        reasons.append("图层里有兽耳或爪/肉球。")
    elif _has_token(names, SD_TOKENS):
        body = "sd" if "二头" not in "".join(names) else "chibi"
        reasons.append("图层名提示 SD 或二头身。")
    elif structures["face"] or structures["human_eyes"] or structures["human_hair"]:
        body = "humanoid"
        reasons.append("检测到脸、人眼或人类头发分层。")
        face_ratio = _face_ratio(doc)
        if face_ratio is not None and face_ratio >= 0.42 and structures["legs"]:
            body = "sd"
            reasons.append("脸部占画布比例偏大，且能看到腿，更像 SD。")
    elif not structures["face"] and (structures["tail"] or structures["wings"] or structures["horns"]):
        body = "mascot"
        reasons.append("没有人脸，但有尾、翼或角，先按吉祥物/非人处理。")

    if structures["legs"]:
        framing = "full"
        reasons.append("检测到腿、脚或鞋，按全身处理。")
    elif structures["face"] and not structures["hands"] and not structures["legs"]:
        framing = "portrait"
        reasons.append("主要是头部部件，按头像特写处理。")
    elif structures["hands"] or structures["face"]:
        framing = "bust"
        reasons.append("有头和手臂/手，但没有腿，按半身处理。")
    else:
        framing = "unknown"

    layering = _layering(names)
    if layering == "paint":
        reasons.append("当前更像绘画分层，需要先按部件合并。")
    elif layering == "parts":
        reasons.append("多数层已是部件名，优先查漏拆和合并，不要无故重拆。")
    elif layering == "mixed":
        reasons.append("未命名或混层较多，需要继续拆。")

    profile = {
        "framing": framing,
        "body": body,
        "layering": layering,
        "structures": structures,
        "reasons": reasons,
        "source": "auto",
        "confirmed": False,
    }
    profile["checks"] = default_checks(profile)
    profile["enabled_checks"] = [key for key, on in profile["checks"].items() if on]
    profile["skipped_checks"] = [key for key, on in profile["checks"].items() if not on]
    profile["check_labels"] = CHECK_LABELS
    return profile


def merge_profile(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    if not override:
        return base
    merged = dict(base)
    for key in ("framing", "body", "layering"):
        value = override.get(key)
        if value:
            merged[key] = str(value)
    checks = dict(default_checks(merged))
    extra = override.get("checks") or {}
    if isinstance(extra, dict):
        for key, value in extra.items():
            if key in checks:
                checks[key] = bool(value)
    for key in override.get("enable_checks") or []:
        if key in checks:
            checks[key] = True
    for key in override.get("disable_checks") or []:
        if key in checks and key != "universal":
            checks[key] = False
    checks["universal"] = True
    merged["checks"] = checks
    merged["enabled_checks"] = [key for key, on in checks.items() if on]
    merged["skipped_checks"] = [key for key, on in checks.items() if not on]
    merged["check_labels"] = CHECK_LABELS
    if override.get("confirmed"):
        merged["confirmed"] = True
        merged["source"] = "confirmed"
    elif override:
        merged["source"] = "override"
    return merged


def resolve_profile(doc: PsdDocument, session_profile: dict[str, Any] | None = None, confirmed: bool = False) -> dict[str, Any]:
    auto = analyze_profile(doc)
    if session_profile:
        merged = merge_profile(auto, session_profile)
        merged["confirmed"] = bool(confirmed or session_profile.get("confirmed"))
        return merged
    return auto
