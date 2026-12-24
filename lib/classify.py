from __future__ import annotations

import re
from typing import Any

import numpy as np

from .psd_io import Layer, PsdDocument
from .rules import (
    classify_needs_split,
    eye_white_looks_complete_eye,
    is_background_name,
    is_incomplete_eye_name,
    is_paint_name,
    is_unnamed_name,
    ear_has_cheek_slab,
    ear_has_gray_shards,
    ear_has_hair_shards,
    ear_has_tail,
    hand_has_leftover,
    jacket_has_shirt,
    neck_has_gap,
    neck_has_necklace,
    necklace_is_mixed,
    part_has_leftover_shards,
    shirt_has_hands,
    shirt_has_jacket,
    strip_side,
)

PART_NAMES = {
    "脸",
    "轮廓",
    "脖子",
    "鼻",
    "鼻子",
    "鼻线",
    "鼻光",
    "嘴",
    "口腔",
    "舌头",
    "牙齿",
    "上唇",
    "下唇",
    "上唇线",
    "下唇线",
    "上嘴皮",
    "下嘴皮",
    "上唇皮",
    "下唇皮",
    "眉毛",
    "眼白",
    "眼珠",
    "瞳孔",
    "上眼睑",
    "下眼线",
    "双眼皮",
    "眼角",
    "耳朵",
    "耳",
    "前发",
    "侧发",
    "后发",
    "前中",
    "前L",
    "前R",
    "侧L",
    "侧R",
    "鬓发L",
    "鬓发R",
    "鬓发后L",
    "鬓发后R",
    "呆毛",
    "下发",
    "胸",
    "腹",
    "躯干",
    "手臂",
    "上臂",
    "前臂",
    "手",
    "腿",
    "裙",
    "前裙",
    "后裙",
}

PART_PREFIXES = (
    "后发",
    "前发",
    "侧发",
    "鬓发",
    "眼",
    "眉",
    "耳",
    "嘴",
    "唇",
    "手",
    "袖",
    "腿",
    "鞋",
    "手套",
    "领",
)

BACKGROUND_NAMES = {"背景", "纸张", "background", "bg", " Background"}
PAINT_HINTS = ("高光", "阴影", "线稿", "底色", "填色")
UNNAMED_RE = re.compile(r"^(图层|layer)\s*\d*", re.IGNORECASE)


def content_bbox(layer: Layer) -> list[int]:
    if layer.rgba is None or layer.width <= 0 or layer.height <= 0:
        return [layer.left, layer.top, layer.right, layer.bottom]
    alpha = layer.rgba[:, :, 3]
    ys, xs = np.where(alpha > 8)
    if len(xs) == 0:
        return [layer.left, layer.top, layer.right, layer.bottom]
    return [
        int(layer.left + xs.min()),
        int(layer.top + ys.min()),
        int(layer.left + xs.max() + 1),
        int(layer.top + ys.max() + 1),
    ]


def _is_full_canvas(layer: Layer, width: int, height: int) -> bool:
    return layer.width >= width * 0.95 and layer.height >= height * 0.95


def _tight_to_pixels(layer: Layer, box: list[int]) -> bool:
    pad = 8
    return (
        abs(layer.left - box[0]) <= pad
        and abs(layer.top - box[1]) <= pad
        and abs(layer.right - box[2]) <= pad
        and abs(layer.bottom - box[3]) <= pad
    )


def _looks_like_part_name(name: str) -> bool:
    text = name.strip()
    if text in PART_NAMES:
        return True
    if any(text.startswith(prefix) for prefix in PART_PREFIXES):
        return True
    if re.search(r"(L|R|左|右)$", text) and not UNNAMED_RE.match(text):
        return True
    return False


def opaque_count_safe(layer: Layer) -> int:
    if layer.rgba is None:
        return 0
    return int((layer.rgba[:, :, 3] > 8).sum())


def classify_layer(layer: Layer, doc: PsdDocument) -> dict[str, Any]:
    if layer.kind == "group":
        return {
            "role": "group",
            "needs_split": False,
            "needs_merge": False,
            "full_canvas": False,
            "tight_to_pixels": False,
            "named_part": False,
            "content_bbox": [layer.left, layer.top, layer.right, layer.bottom],
        }

    name = (layer.name or "").strip()
    box = content_bbox(layer)
    full_canvas = _is_full_canvas(layer, doc.width, doc.height)
    tight = _tight_to_pixels(layer, box)
    named_part = _looks_like_part_name(name)
    unnamed = is_unnamed_name(name)
    lower = name.lower()

    if is_background_name(name) or lower in {"background", "bg"}:
        role = "background"
    elif is_incomplete_eye_name(name) or name in {"嘴", "嘴巴", "头发"}:
        role = "mixed"
    elif "眼白" in name and eye_white_looks_complete_eye(layer):
        role = "mixed"
    elif name in {"项链", "项圈", "领饰"} and necklace_is_mixed(layer):
        role = "mixed"
    elif name in {"衬衫", "衣服"} and (shirt_has_hands(layer) or shirt_has_jacket(layer)):
        role = "mixed"
    elif (strip_side(name) in {"外套", "夹克"} or name in {"外套", "夹克"}) and jacket_has_shirt(layer):
        role = "mixed"
    elif name in {"脖子", "颈"} and (neck_has_gap(layer) or neck_has_necklace(layer)):
        role = "mixed"
    elif strip_side(name) in {"耳", "耳朵"} and (
        part_has_leftover_shards(layer)
        or ear_has_cheek_slab(layer)
        or ear_has_gray_shards(layer)
        or ear_has_hair_shards(layer)
        or ear_has_tail(layer)
    ):
        role = "mixed"
    elif strip_side(name) in {"手", "手掌", "手腕"} and hand_has_leftover(layer):
        role = "mixed"
    elif is_paint_name(name):
        role = "paint"
    elif named_part and not unnamed:
        role = "part"
    elif unnamed:
        role = "mixed"
    elif full_canvas:
        role = "mixed"
    elif tight:
        role = "part"
    else:
        role = "mixed"

    needs_split = classify_needs_split(layer, doc, role, named_part, full_canvas)
    if opaque_count_safe(layer) == 0:
        needs_split = False
        if role != "background":
            role = "background"
    if needs_split and role == "part":
        role = "mixed"

    return {
        "role": role,
        "needs_split": needs_split,
        "needs_merge": role == "paint" and not needs_split,
        "full_canvas": full_canvas,
        "tight_to_pixels": tight,
        "named_part": named_part,
        "content_bbox": box,
    }
