from __future__ import annotations

import re
from typing import Any

import numpy as np

from .psd_io import Layer, PsdDocument

GROW_PAD = 8
FACE_SIZE_RATIO = 1.5
FACE_AREA_RATIO = 1.8
PAIR_SIZE_RATIO = 2.0
PAIR_AREA_RATIO = 2.5
SIDE_MARGIN_RATIO = 0.08

RED_LINES: list[dict[str, str]] = [
    {
        "id": "R1",
        "title": "一个可动部件一层",
        "detail": "会单独动的部件必须分开。混层、整眼、整嘴、整头头发都不能当成完成。",
    },
    {
        "id": "R2",
        "title": "左右对称必须拆开且成对",
        "detail": "眼、眉、耳、侧发、手、臂、腿等左右都要有，且尺寸不能差出一截。面部自动生成依赖左右独立部件。",
    },
    {
        "id": "R3",
        "title": "眼睛每侧至少睫毛、眼珠、眼白",
        "detail": "不能只拆出眼L/眼R。每侧要有上眼睑或睫毛或眼线、眼珠或瞳孔、眼白。眼白必须是眼白。上眼睑只留睫毛和眼线，眼珠只留虹膜和瞳孔，不能把眼内填色或眼白碎块并进去。",
    },
    {
        "id": "R4",
        "title": "眉、鼻、嘴按建模最低标准拆",
        "detail": "眉毛左右分开。嘴巴拆上唇、下唇、口腔。鼻子单独成层。",
    },
    {
        "id": "R5",
        "title": "头发至少前发、侧发、后发",
        "detail": "左右侧发分开。后发要能盖住后脑。呆毛、马尾按需要再拆。",
    },
    {
        "id": "R6",
        "title": "线稿填色阴影按部件合并，轮廓跟着部件走",
        "detail": "绘画分层还不能直接建模。衣服、头发、脸的轮廓线属于该部件，必须跟着填色走。配饰可以单独拆，衣服轮廓不能拆成自己乱动的层。",
    },
    {
        "id": "R7",
        "title": "遮挡处必须补全",
        "detail": "刘海下的额头、眼珠下的眼白、头发下的后脑、衣服下的身体都要画完整。插件只检查和提示，不自动画。",
    },
    {
        "id": "R8",
        "title": "图层贴着部件，禁止吞层和矩形硬切交差",
        "detail": "切开后范围必须贴着该部件。连通扩张不得把脸轮廓、头发整团吞进眼睛或耳朵。只按矩形切开不能算建模可用。",
    },
    {
        "id": "R9",
        "title": "禁止同名层、满画布层和未分配残留",
        "detail": "Cubism 导入要求无同名层，隐藏层也会被导入。图层范围过大、杂点、未分配像素和残留隐藏层都会干扰自动网格。脸必须在眼睛下面。",
    },
    {
        "id": "R10",
        "title": "导出物仍是素材拆分稿",
        "detail": "save_psd 和 texture_00.png 只用于继续加工和查看。未通过红线检查时，不得当作建模可用成品交付。",
    },
]

SIDE_RE = re.compile(r"(L|R|左|右)$")
LEFT_RE = re.compile(r"(L|左)$")
RIGHT_RE = re.compile(r"(R|右)$")
UNNAMED_RE = re.compile(r"^(图层|layer)\s*\d*", re.IGNORECASE)

INCOMPLETE_EYE_NAMES = {"眼", "眼睛", "双眼", "左眼", "右眼", "眼L", "眼R", "眼睛L", "眼睛R"}
COMBINED_NAMES = {
    "眼睛",
    "双眼",
    "眉毛",
    "眉",
    "耳朵",
    "耳",
    "嘴",
    "嘴巴",
    "头发",
    "手",
    "双手",
    "手臂",
    "腿",
    "侧发",
}
EYE_WHITE = ("眼白",)
EYE_BALL = ("眼珠", "瞳孔")
EYE_LID = ("睫毛", "上眼睑", "下眼睑", "眼线", "下眼线", "双眼皮", "眼角")
MOUTH_UPPER = ("上唇", "上嘴皮", "上唇皮")
MOUTH_LOWER = ("下唇", "下嘴皮", "下唇皮")
MOUTH_INNER = ("口腔",)
HAIR_FRONT = ("前发", "前中", "刘海")
HAIR_SIDE = ("侧发", "侧L", "侧R", "鬓发", "前L", "前R")
HAIR_BACK = ("后发",)
FACE_PAIR_KEYS = (
    "眼白",
    "眼珠",
    "瞳孔",
    "睫毛",
    "上眼睑",
    "下眼睑",
    "眼线",
    "下眼线",
    "双眼皮",
    "眼角",
    "眼高光",
    "眉",
    "眉毛",
    "耳",
    "耳朵",
    "腮红",
)
PAIR_KEYS = FACE_PAIR_KEYS + (
    "侧发",
    "鬓发",
    "手",
    "手臂",
    "上臂",
    "前臂",
    "腿",
    "袖",
    "手套",
    "鞋",
)
PAIR_EXCEPTIONS = {"袖章", "袖口", "领章", "手腕"}
PAINT_HINTS = ("高光", "阴影", "线稿", "底色", "填色", "线", "影")
PAINT_EXCEPTIONS = {
    "眼线",
    "下眼线",
    "上唇线",
    "下唇线",
    "鼻线",
}
BACKGROUND_NAMES = {"背景", "纸张", "background", "bg"}


def red_line_text() -> str:
    return "；".join(f"{item['id']} {item['title']}" for item in RED_LINES)


def strip_side(name: str) -> str:
    text = (name or "").strip()
    return SIDE_RE.sub("", text)


def side_of_name(name: str) -> str | None:
    text = (name or "").strip()
    if LEFT_RE.search(text):
        return "L"
    if RIGHT_RE.search(text):
        return "R"
    return None


def is_background_name(name: str) -> bool:
    text = (name or "").strip()
    return text in BACKGROUND_NAMES or text.lower() in {"background", "bg"} or text.startswith("水印")


def is_unnamed_name(name: str) -> bool:
    text = (name or "").strip()
    return (not text) or text in {"从选区", "未分配"} or bool(UNNAMED_RE.match(text))


def is_placeholder_part_name(name: str) -> bool:
    text = (name or "").strip()
    if is_unnamed_name(text):
        return True
    return text.startswith("试拆") or text in {"部件", "新图层", "切开"}


def is_paint_name(name: str) -> bool:
    text = (name or "").strip()
    if not text or text in PAINT_EXCEPTIONS or strip_side(text) in PAINT_EXCEPTIONS:
        return False
    if any(hint in text for hint in ("高光", "阴影", "线稿", "底色", "填色")):
        return True
    base = strip_side(text)
    if base.endswith("线") or base.endswith("影"):
        return True
    return False


def is_incomplete_eye_name(name: str) -> bool:
    text = (name or "").strip()
    if text in INCOMPLETE_EYE_NAMES:
        return True
    base = strip_side(text)
    return base in {"眼", "眼睛"} and not any(token in text for token in EYE_WHITE + EYE_BALL + EYE_LID)


def is_combined_name(name: str) -> bool:
    text = (name or "").strip()
    if text in COMBINED_NAMES:
        return True
    return strip_side(text) in COMBINED_NAMES and side_of_name(text) is None


def is_face_pair_name(name: str) -> bool:
    base = strip_side(name)
    return any(base == key or base.startswith(key) for key in FACE_PAIR_KEYS)


def content_box_from_alpha(alpha: np.ndarray, left: int = 0, top: int = 0) -> list[int] | None:
    ys, xs = np.where(alpha > 8)
    if len(xs) == 0:
        return None
    return [
        int(left + xs.min()),
        int(top + ys.min()),
        int(left + xs.max() + 1),
        int(top + ys.max() + 1),
    ]


def spans_both_sides(box: list[int], width: int) -> bool:
    mid = width / 2
    margin = width * SIDE_MARGIN_RATIO
    return box[0] < mid - margin and box[2] > mid + margin


def side_of_box(box: list[int], width: int) -> str | None:
    mid = width / 2
    cx = (box[0] + box[2]) / 2
    if cx < mid - width * 0.02:
        return "L"
    if cx > mid + width * 0.02:
        return "R"
    return None


def layer_content_box(layer: Layer) -> list[int]:
    if layer.rgba is None or layer.width <= 0 or layer.height <= 0:
        return [layer.left, layer.top, layer.right, layer.bottom]
    box = content_box_from_alpha(layer.rgba[:, :, 3], layer.left, layer.top)
    return box or [layer.left, layer.top, layer.right, layer.bottom]


def opaque_count(layer: Layer) -> int:
    if layer.rgba is None:
        return 0
    return int((layer.rgba[:, :, 3] > 8).sum())


def _opaque_pixels(layer: Layer) -> tuple[np.ndarray, np.ndarray] | None:
    if layer.rgba is None:
        return None
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return None
    return layer.rgba[:, :, :3][alpha].astype(np.float32), alpha


def _luma_sat(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    luma = 0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]
    mx = rgb.max(axis=1)
    mn = rgb.min(axis=1)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    return luma, sat


def eye_white_pollution(layer: Layer) -> dict[str, float]:
    packed = _opaque_pixels(layer)
    if packed is None:
        return {"dark": 0.0, "colored": 0.0, "white": 0.0}
    rgb, _alpha = packed
    luma, sat = _luma_sat(rgb)
    total = max(1, len(rgb))
    dark = float((luma < 95).sum()) / total
    colored = float(((sat > 0.22) & (luma < 225)).sum()) / total
    white = float(((luma >= 200) & (sat <= 0.18)).sum()) / total
    return {"dark": dark, "colored": colored, "white": white}


def eye_white_looks_complete_eye(layer: Layer) -> bool:
    stats = eye_white_pollution(layer)
    return stats["dark"] > 0.10 or stats["colored"] > 0.16 or stats["white"] < 0.45


def eye_ball_looks_empty(layer: Layer) -> bool:
    packed = _opaque_pixels(layer)
    if packed is None:
        return True
    rgb, _alpha = packed
    if len(rgb) < 40:
        return True
    luma, sat = _luma_sat(rgb)
    white = float(((luma >= 210) & (sat <= 0.16)).sum()) / max(1, len(rgb))
    return white > 0.62


def min_part_pixels(name: str, canvas_w: int, canvas_h: int) -> int:
    scale = max(1.0, (canvas_w * canvas_h) / (1700 * 2500))
    base = strip_side(name)
    if base in {"唇钉", "链", "特效", "生气图标", "呆毛"}:
        return max(8, int(12 * scale))
    if any(token in base for token in ("上唇", "下唇")):
        return max(80, int(180 * scale))
    if any(token in base for token in ("眼白", "眼珠", "瞳孔", "上眼睑", "睫毛", "眼线", "下眼线", "眉", "鼻", "口腔", "耳", "腮红")):
        return max(24, int(40 * scale))
    if base in {"脸", "前发", "侧发", "后发", "脖子", "衬衫", "外套", "手"}:
        return max(200, int(400 * scale))
    return max(16, int(24 * scale))


def eye_white_has_hole(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return True
    ys, xs = np.where(alpha)
    crop = alpha[int(ys.min()) : int(ys.max()) + 1, int(xs.min()) : int(xs.max()) + 1]
    fill = float(crop.mean()) if crop.size else 0.0
    return fill < 0.55


def named_side_spans_both(name: str, box: list[int], width: int) -> bool:
    return side_of_name(name) is not None and spans_both_sides(box, width)


def nose_box_too_wide(layer: Layer) -> bool:
    box = layer_content_box(layer)
    width = box[2] - box[0]
    height = box[3] - box[1]
    return width > max(24, height * 2.4)


def hair_has_flat_cut(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    ys, xs = np.where(alpha)
    y_bottom = int(ys.max())
    row = alpha[y_bottom]
    run = 0
    best = 0
    for value in row:
        if value:
            run += 1
            best = max(best, run)
        else:
            run = 0
    width = int(xs.max() - xs.min() + 1)
    return best >= max(80, int(width * 0.42))


def hair_has_wide_top(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    ys, xs = np.where(alpha)
    y0 = int(ys.min())
    y1 = int(ys.max())
    height = max(1, y1 - y0 + 1)
    width = max(1, int(xs.max() - xs.min() + 1))
    top_end = min(y1, y0 + max(16, min(90, int(height * 0.08))))
    best = 0
    for y in range(y0, top_end + 1):
        row = alpha[y]
        run = 0
        for value in row:
            if value:
                run += 1
                best = max(best, run)
            else:
                run = 0
    return best >= max(100, int(width * 0.28))


def hair_has_vertical_cut(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    ys, xs = np.where(alpha)
    height = int(ys.max() - ys.min() + 1)
    for x in (int(xs.min()), int(xs.max())):
        col = alpha[:, x]
        run = 0
        best = 0
        for value in col:
            if value:
                run += 1
                best = max(best, run)
            else:
                run = 0
        if best >= max(80, int(height * 0.42)):
            return True
    return False


def _dilate_mask(mask: np.ndarray, steps: int = 1) -> np.ndarray:
    grown = mask.copy()
    for _ in range(max(0, steps)):
        nxt = grown.copy()
        nxt[1:, :] |= grown[:-1, :]
        nxt[:-1, :] |= grown[1:, :]
        nxt[:, 1:] |= grown[:, :-1]
        nxt[:, :-1] |= grown[:, 1:]
        grown = nxt
    return grown


def _erode_mask(mask: np.ndarray, steps: int = 1) -> np.ndarray:
    return ~_dilate_mask(~mask, steps)


def _label_mask(mask: np.ndarray) -> tuple[np.ndarray, int]:
    labels = np.zeros(mask.shape, dtype=np.int32)
    current = 0
    height, width = mask.shape
    for y in range(height):
        for x in range(width):
            if not mask[y, x] or labels[y, x]:
                continue
            current += 1
            stack = [(y, x)]
            labels[y, x] = current
            while stack:
                cy, cx = stack.pop()
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < height and 0 <= nx < width and mask[ny, nx] and labels[ny, nx] == 0:
                        labels[ny, nx] = current
                        stack.append((ny, nx))
    return labels, current


def layer_alpha_mask(layer: Layer, doc: PsdDocument) -> np.ndarray:
    mask = np.zeros((doc.height, doc.width), dtype=bool)
    if layer.rgba is None or layer.width <= 0 or layer.height <= 0:
        return mask
    y1 = max(0, layer.top)
    x1 = max(0, layer.left)
    y2 = min(doc.height, layer.bottom)
    x2 = min(doc.width, layer.right)
    if y2 <= y1 or x2 <= x1:
        return mask
    mask[y1:y2, x1:x2] = layer.rgba[y1 - layer.top : y2 - layer.top, x1 - layer.left : x2 - layer.left, 3] > 8
    return mask


def eye_white_is_split(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    mask = layer.rgba[:, :, 3] > 8
    if not mask.any():
        return True
    labels, count = _label_mask(mask)
    if count < 2:
        return False
    sizes = [int((labels == index).sum()) for index in range(1, count + 1)]
    sizes = [size for size in sizes if size >= 12]
    if len(sizes) < 2:
        return False
    total = max(1, int(mask.sum()))
    return sizes[0] >= total * 0.18 and sorted(sizes, reverse=True)[1] >= total * 0.18


def eye_ball_takes_lashes(ball: Layer, white: Layer, doc: PsdDocument) -> bool:
    ball_mask = layer_alpha_mask(ball, doc)
    white_mask = layer_alpha_mask(white, doc)
    if not ball_mask.any() or not white_mask.any():
        return False
    outside = ball_mask & ~_dilate_mask(white_mask, 10)
    return int(outside.sum()) > max(40, int(ball_mask.sum() * 0.22))


def eye_lid_takes_iris(lid: Layer, white: Layer, doc: PsdDocument) -> bool:
    if lid.rgba is None:
        return False
    lid_mask = layer_alpha_mask(lid, doc)
    white_mask = layer_alpha_mask(white, doc)
    if not lid_mask.any() or not white_mask.any():
        return False
    overlap = lid_mask & _erode_mask(white_mask, 2)
    if int(overlap.sum()) < max(30, int(lid_mask.sum() * 0.12)):
        return False
    canvas = np.zeros((doc.height, doc.width, 4), dtype=np.uint8)
    y1 = max(0, lid.top)
    x1 = max(0, lid.left)
    y2 = min(doc.height, lid.bottom)
    x2 = min(doc.width, lid.right)
    canvas[y1:y2, x1:x2] = lid.rgba[y1 - lid.top : y2 - lid.top, x1 - lid.left : x2 - lid.left]
    rgb = canvas[:, :, :3][overlap].astype(np.float32)
    if len(rgb) == 0:
        return False
    luma, sat = _luma_sat(rgb)
    iris_like = float(((luma >= 70) & (luma <= 210) & (sat <= 0.35)).sum()) / max(1, len(rgb))
    return iris_like > 0.28


def face_has_leftover_features(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    rgb = layer.rgba[:, :, :3].astype(np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    dark = alpha & (luma < 95)
    edge = _dilate_mask(~alpha, 8) & alpha
    ys, _xs = np.where(alpha)
    height = max(1, int(ys.max() - ys.min() + 1))
    rel_y = (np.arange(layer.height)[:, None] - int(ys.min())) / height
    feature_band = (rel_y >= 0.36) & (rel_y <= 0.73)
    interior_dark = dark & ~edge & feature_band
    return int(interior_dark.sum()) > max(60, int(alpha.sum() * 0.0015))


def front_hair_swallows_side(front: Layer, face: Layer) -> bool:
    front_box = layer_content_box(front)
    face_box = layer_content_box(face)
    if front_box[2] <= front_box[0] or face_box[2] <= face_box[0]:
        return False
    return front_box[0] < face_box[0] - 70 or front_box[2] > face_box[2] + 70


def face_keeps_ear_art(face: Layer, ear: Layer, doc: PsdDocument) -> bool:
    face_canvas = _layer_canvas(face, doc)
    ear_canvas = _layer_canvas(ear, doc)
    face_mask = face_canvas[:, :, 3] > 8
    ear_mask = ear_canvas[:, :, 3] > 8
    if not face_mask.any() or not ear_mask.any():
        return False
    overlap = face_mask & ear_mask
    if int(overlap.sum()) < max(40, int(ear_mask.sum() * 0.35)):
        return False
    face_rgb = face_canvas[:, :, :3].astype(np.int16)
    face_luma = 0.2126 * face_rgb[:, :, 0] + 0.7152 * face_rgb[:, :, 1] + 0.0722 * face_rgb[:, :, 2]
    pale_underpaint = (face_rgb[:, :, 0] > 236) & (face_rgb[:, :, 1] > 214) & (face_rgb[:, :, 2] > 200)
    leftover_art = overlap & ~pale_underpaint & (
        (face_luma < 150)
        | (
            (face_rgb[:, :, 0] > 175)
            & (face_rgb[:, :, 1] > 130)
            & (face_rgb[:, :, 1] < 220)
            & (face_rgb[:, :, 0] > face_rgb[:, :, 2] + 16)
            & (face_luma < 225)
        )
    )
    return int(leftover_art.sum()) > max(80, int(ear_mask.sum() * 0.18))


def ear_swallows_face(ear: Layer, face: Layer, doc: PsdDocument) -> bool:
    ear_mask = layer_alpha_mask(ear, doc)
    face_mask = layer_alpha_mask(face, doc)
    if not ear_mask.any() or not face_mask.any():
        return False
    face_box = layer_content_box(face)
    face_w = max(1, face_box[2] - face_box[0])
    steps = max(8, min(36, face_w // 18))
    inner = _erode_mask(face_mask, steps)
    xx = np.arange(doc.width)[None, :]
    deep = inner & (xx >= face_box[0] + int(face_w * 0.24)) & (xx <= face_box[2] - int(face_w * 0.24))
    swallowed = int((ear_mask & deep).sum())
    return swallowed > max(40, int(ear_mask.sum() * 0.12))


def _layer_canvas(layer: Layer, doc: PsdDocument) -> np.ndarray:
    canvas = np.zeros((doc.height, doc.width, 4), dtype=np.uint8)
    if layer.rgba is None or layer.width <= 0 or layer.height <= 0:
        return canvas
    y1 = max(0, layer.top)
    x1 = max(0, layer.left)
    y2 = min(doc.height, layer.bottom)
    x2 = min(doc.width, layer.right)
    if y2 <= y1 or x2 <= x1:
        return canvas
    canvas[y1:y2, x1:x2] = layer.rgba[y1 - layer.top : y2 - layer.top, x1 - layer.left : x2 - layer.left]
    return canvas


def _component_sizes(mask: np.ndarray, min_size: int = 12) -> list[int]:
    labels, count = _label_mask(mask)
    sizes = [int((labels == index).sum()) for index in range(1, count + 1)]
    sizes = [size for size in sizes if size >= min_size]
    sizes.sort(reverse=True)
    return sizes


def eye_lid_has_eye_fill(lid: Layer, white: Layer, doc: PsdDocument) -> bool:
    lid_mask = layer_alpha_mask(lid, doc)
    white_mask = layer_alpha_mask(white, doc)
    if not lid_mask.any() or not white_mask.any():
        return False
    canvas = _layer_canvas(lid, doc)
    rgb = canvas[:, :, :3].astype(np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    red = (sat > 0.28) & (rgb[:, :, 0] > rgb[:, :, 2] + 20)
    leftover = lid_mask & _dilate_mask(white_mask, 2) & (luma >= 90) & ~red
    return int(leftover.sum()) > 80


def eye_ball_has_side_sclera(ball: Layer, white: Layer, doc: PsdDocument) -> bool:
    ball_mask = layer_alpha_mask(ball, doc)
    white_mask = layer_alpha_mask(white, doc)
    if not ball_mask.any() or not white_mask.any():
        return False
    box = layer_content_box(white)
    width = max(1, box[2] - box[0])
    canvas = _layer_canvas(ball, doc)
    rgb = canvas[:, :, :3].astype(np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    xx = np.arange(doc.width)[None, :]
    side = (xx <= box[0] + int(width * 0.22)) | (xx >= box[2] - int(width * 0.22))
    leftover = ball_mask & white_mask & side & (luma >= 190) & (sat <= 0.22)
    return int(leftover.sum()) > 60


def necklace_is_mixed(layer: Layer) -> bool:
    packed = _opaque_pixels(layer)
    if packed is None:
        return False
    rgb, _alpha = packed
    luma, sat = _luma_sat(rgb)
    total = max(1, len(rgb))
    skin = float(
        (
            (rgb[:, 0] > 175)
            & (rgb[:, 1] > 140)
            & (rgb[:, 2] > 115)
            & (rgb[:, 0] > rgb[:, 2] + 12)
            & (luma > 150)
        ).sum()
    ) / total
    shirt = float(((luma >= 185) & (sat <= 0.16)).sum()) / total
    leftover_fill = float((luma > 155).sum()) / total
    return skin > 0.03 or shirt > 0.03 or leftover_fill > 0.06


def shirt_has_jacket(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    rgb = layer.rgba[:, :, :3].astype(np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    blue = alpha & (rgb[:, :, 2] > rgb[:, :, 0] + 22) & (rgb[:, :, 2] > rgb[:, :, 1] + 6) & (luma < 175)
    if int(blue.sum()) > max(400, int(alpha.sum() * 0.06)):
        return True
    ys, xs = np.where(alpha)
    y_cut = int(ys.min() + max(12, (ys.max() - ys.min()) * 0.10))
    dark_top = alpha & (np.arange(layer.height)[:, None] <= y_cut) & (luma < 50)
    if int(dark_top.sum()) > 400:
        return True
    x0, x1 = int(xs.min()), int(xs.max())
    width = max(1, x1 - x0)
    side = (np.arange(layer.width)[None, :] <= x0 + int(width * 0.12)) | (
        np.arange(layer.width)[None, :] >= x1 - int(width * 0.12)
    )
    dark_side = alpha & side & (luma < 55)
    if int(dark_side.sum()) > 180:
        return True
    top = np.arange(layer.height)[:, None] <= int(ys.min() + max(16, (ys.max() - ys.min()) * 0.18))
    neck = (
        alpha
        & top
        & (rgb[:, :, 0] > 175)
        & (rgb[:, :, 1] > 140)
        & (rgb[:, :, 2] > 115)
        & (rgb[:, :, 0] > rgb[:, :, 2] + 12)
    )
    return int(neck.sum()) > 180


def jacket_has_shirt(layer: Layer) -> bool:
    packed = _opaque_pixels(layer)
    if packed is None:
        return False
    rgb, _alpha = packed
    luma, sat = _luma_sat(rgb)
    white = (luma >= 175) & (sat <= 0.20) & (np.abs(rgb[:, 2] - rgb[:, 0]) < 28)
    return int(white.sum()) > 800


def neck_has_necklace(layer: Layer) -> bool:
    packed = _opaque_pixels(layer)
    if packed is None:
        return False
    rgb, _alpha = packed
    luma, sat = _luma_sat(rgb)
    skin = (rgb[:, 0] > 175) & (rgb[:, 1] > 140) & (rgb[:, 2] > 115) & (rgb[:, 0] > rgb[:, 2] + 10)
    leftover = ~skin & (
        (luma < 95)
        | ((sat > 0.16) & (rgb[:, 0] > rgb[:, 1] + 8) & (rgb[:, 0] > rgb[:, 2] + 8) & (luma < 190))
        | ((luma >= 95) & (luma <= 210) & (sat <= 0.22) & (np.abs(rgb[:, 2] - rgb[:, 0]) < 18))
    )
    return int(leftover.sum()) > 70


def ear_has_gray_shards(layer: Layer) -> bool:
    packed = _opaque_pixels(layer)
    if packed is None:
        return False
    rgb, _alpha = packed
    luma, sat = _luma_sat(rgb)
    skin = (rgb[:, 0] > 175) & (rgb[:, 1] > 140) & (rgb[:, 2] > 115) & (rgb[:, 0] > rgb[:, 2] + 10)
    dark = luma < 70
    red = (sat > 0.28) & (rgb[:, 0] > rgb[:, 2] + 20)
    gray = ~skin & ~dark & ~red & (sat <= 0.14) & (luma >= 80) & (luma <= 200)
    return int(gray.sum()) > 80


def ear_has_hair_shards(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    rgb = layer.rgba[:, :, :3].astype(np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    skin = alpha & (rgb[:, :, 0] > 175) & (rgb[:, :, 1] > 140) & (rgb[:, :, 2] > 115) & (rgb[:, :, 0] > rgb[:, :, 2] + 10)
    near_skin = _dilate_mask(skin, 3)
    hair = (
        alpha
        & ~skin
        & ~near_skin
        & (rgb[:, :, 0] > rgb[:, :, 1] + 16)
        & (rgb[:, :, 0] > rgb[:, :, 2] + 16)
        & (luma < 145)
        & (sat > 0.16)
    )
    return int(hair.sum()) > 180


def ear_has_cheek_slab(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    rgb = layer.rgba[:, :, :3].astype(np.int16)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    pale = alpha & (rgb[:, :, 0] > 228) & (rgb[:, :, 1] > 206) & (rgb[:, :, 2] > 190) & (luma > 210)
    return int(pale.sum()) > max(180, int(alpha.sum() * 0.34))


def ear_has_tail(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    rgb = layer.rgba[:, :, :3].astype(np.int16)
    skin = alpha & (rgb[:, :, 0] > 175) & (rgb[:, :, 1] > 140) & (rgb[:, :, 2] > 115) & (rgb[:, :, 0] > rgb[:, :, 2] + 10)
    if not skin.any():
        return True
    skin_bottom = int(np.where(skin)[0].max())
    tail = alpha & (np.arange(layer.height)[:, None] > skin_bottom + 16)
    return int(tail.sum()) > 24


def hand_has_leftover(layer: Layer) -> bool:
    packed = _opaque_pixels(layer)
    if packed is None:
        return False
    rgb, _alpha = packed
    luma, sat = _luma_sat(rgb)
    loose_skin = (rgb[:, 0] > 140) & (rgb[:, 1] > 90) & (rgb[:, 2] > 70) & (rgb[:, 0] > rgb[:, 2] + 8)
    leftover = ~loose_skin & (
        (luma < 80)
        | ((sat <= 0.16) & (luma >= 80) & (luma <= 210))
        | ((sat > 0.28) & (rgb[:, 0] > rgb[:, 1] + 24) & (rgb[:, 2] < rgb[:, 1] - 8))
        | ((rgb[:, 2] > rgb[:, 0] + 12) & (luma < 200))
    )
    return int(leftover.sum()) > max(400, int(len(rgb) * 0.08))


def neck_has_gap(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    sizes = _component_sizes(layer.rgba[:, :, 3] > 8, 40)
    if len(sizes) < 2:
        return False
    return sizes[1] > max(800, int(sizes[0] * 0.15))


def part_has_leftover_shards(layer: Layer, min_shard: int = 60) -> bool:
    if layer.rgba is None:
        return False
    sizes = _component_sizes(layer.rgba[:, :, 3] > 8, 12)
    return len(sizes) >= 2 and sizes[1] >= min_shard


def shirt_has_hands(layer: Layer) -> bool:
    if layer.rgba is None:
        return False
    alpha = layer.rgba[:, :, 3] > 8
    if not alpha.any():
        return False
    ys, _xs = np.where(alpha)
    y_cut = int(ys.min() + (ys.max() - ys.min()) * 0.72)
    rgb = layer.rgba[:, :, :3].astype(np.int16)
    skin = (
        alpha
        & (np.arange(layer.height)[:, None] >= y_cut)
        & (rgb[:, :, 0] > 150)
        & (rgb[:, :, 0] > rgb[:, :, 1] + 8)
        & (rgb[:, :, 1] > rgb[:, :, 2] - 12)
    )
    return int(skin.sum()) > 180


def _violation(rule_id: str, message: str, **extra: Any) -> dict[str, Any]:
    item = {"id": rule_id, "message": message}
    item.update(extra)
    return item


def validate_plan_names(parts: list[dict[str, Any]], layer_box: list[int], canvas_width: int) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    names = [str(part.get("name") or "").strip() for part in parts]
    if any(not name for name in names):
        violations.append(_violation("R1", "每个部件都必须有建模用名称，例如 眼白L、上唇、前发。"))
    seen: set[str] = set()
    for name in names:
        if name in seen:
            violations.append(_violation("R9", f"同一次拆分里出现了同名部件 {name}。", name=name))
        seen.add(name)
        if is_placeholder_part_name(name):
            violations.append(_violation("R1", f"{name} 不是建模部件名。请改成 眼白L、前发、外套L 这类名字。", name=name))
        if is_paint_name(name):
            violations.append(
                _violation(
                    "R6",
                    f"{name} 是线稿/阴影/轮廓碎层名。轮廓要跟着对应部件走，拆分结果请直接用 外套L、前发 这类部件名，再合并线稿填色。",
                    name=name,
                )
            )
        if is_incomplete_eye_name(name):
            violations.append(
                _violation(
                    "R3",
                    f"{name} 还是整只眼睛。每侧至少拆成 上眼睑/睫毛/眼线、眼珠/瞳孔、眼白，并带上 L/R。",
                    name=name,
                )
            )
        if name in {"嘴", "嘴巴", "头发"}:
            violations.append(_violation("R1", f"{name} 仍是组合名，不能作为拆分结果。", name=name))
        if name in {"眉毛", "眉", "耳朵", "耳", "手", "侧发"} and spans_both_sides(layer_box, canvas_width):
            violations.append(_violation("R2", f"{name} 左右还没分开。", name=name))

    sided: dict[str, set[str]] = {}
    for name in names:
        side = side_of_name(name)
        if not side:
            continue
        sided.setdefault(strip_side(name), set()).add(side)
    for base, sides in sided.items():
        if sides != {"L", "R"}:
            missing = "R" if "L" in sides else "L"
            violations.append(_violation("R2", f"{base} 只拆了单侧，缺少 {base}{missing}。", name=base))

    return violations


def _mask_box(mask: np.ndarray) -> list[int] | None:
    return content_box_from_alpha(mask.astype(np.uint8) * 255)


def _extends_outside(result_box: list[int], allowed_box: list[int], pad: int) -> bool:
    return (
        result_box[0] < allowed_box[0] - pad
        or result_box[1] < allowed_box[1] - pad
        or result_box[2] > allowed_box[2] + pad
        or result_box[3] > allowed_box[3] + pad
    )


def validate_split_result(
    parts: list[dict[str, Any]],
    masks: list[np.ndarray],
    requested_boxes: list[list[int]],
    remain_mask: np.ndarray,
    source_alpha: np.ndarray,
    canvas_width: int,
    canvas_height: int,
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    source_count = int((source_alpha > 0).sum())
    claimed = 0
    built: list[dict[str, Any]] = []
    for part, mask, requested in zip(parts, masks, requested_boxes):
        name = str(part.get("name") or "")
        count = int(mask.sum())
        claimed += count
        box = _mask_box(mask)
        if box is None:
            violations.append(_violation("R1", f"{name} 没有切到像素。", name=name))
            continue
        if _extends_outside(box, requested, GROW_PAD + 2):
            violations.append(
                _violation(
                    "R8",
                    f"{name} 切开后范围超出方案区域，连通扩张把别的部件吞进来了。请改用贴着轮廓的 polygon，不要让眼睛带走脸轮廓。",
                    name=name,
                    result_bbox=box,
                    requested_bbox=requested,
                )
            )
        if (box[2] - box[0]) >= canvas_width * 0.95 and (box[3] - box[1]) >= canvas_height * 0.95:
            violations.append(_violation("R8", f"{name} 切开后仍接近整张画布。", name=name))
        built.append({"name": name, "box": box, "count": count, "side": side_of_name(name) or side_of_box(box, canvas_width)})

    remain = int(remain_mask.sum())
    if len(parts) == 1 and source_count and claimed >= source_count * 0.95:
        violations.append(_violation("R1", "混层不能整层改名交差。至少拆出真正分开的可动部件。"))

    by_base: dict[str, dict[str, dict[str, Any]]] = {}
    for item in built:
        side = side_of_name(item["name"])
        if not side:
            continue
        by_base.setdefault(strip_side(item["name"]), {})[side] = item
    for base, sides in by_base.items():
        if "L" not in sides or "R" not in sides:
            continue
        left, right = sides["L"], sides["R"]
        lw, lh = left["box"][2] - left["box"][0], left["box"][3] - left["box"][1]
        rw, rh = right["box"][2] - right["box"][0], right["box"][3] - right["box"][1]
        size_ratio = max(lw / max(1, rw), rw / max(1, lw), lh / max(1, rh), rh / max(1, lh))
        area_ratio = max(left["count"], right["count"]) / max(1, min(left["count"], right["count"]))
        face = is_face_pair_name(base + "L") or is_face_pair_name(base)
        size_limit = FACE_SIZE_RATIO if face else PAIR_SIZE_RATIO
        area_limit = FACE_AREA_RATIO if face else PAIR_AREA_RATIO
        if size_ratio > size_limit or area_ratio > area_limit:
            violations.append(
                _violation(
                    "R2",
                    f"{base}L / {base}R 尺寸差太大：L {lw}x{lh}/{left['count']}，R {rw}x{rh}/{right['count']}。左右必须按各自轮廓拆，不能中线一切了事。",
                    name=base,
                )
            )
    _ = remain
    return violations


def raise_if_violations(violations: list[dict[str, Any]], prefix: str) -> None:
    if not violations:
        return
    lines = [f"{item['id']} {item['message']}" for item in violations]
    raise ValueError(prefix + " " + " | ".join(lines))


def _iter_pixel_layers(doc: PsdDocument, visible_only: bool) -> list[tuple[Layer, list[str], bool]]:
    rows: list[tuple[Layer, list[str], bool]] = []

    def walk(layers: list[Layer], parents: list[str], inherited_visible: bool) -> None:
        for layer in layers:
            visible = inherited_visible and layer.visible
            path = parents + [layer.name]
            if layer.kind == "group":
                walk(layer.children, path, visible)
                continue
            if layer.kind == "pixel" and (visible or not visible_only):
                rows.append((layer, path, visible))

    walk(doc.layers, [], True)
    return rows


def _visible_pixel_layers(doc: PsdDocument) -> list[tuple[Layer, list[str]]]:
    return [(layer, path) for layer, path, _visible in _iter_pixel_layers(doc, True)]


def _layer_side(layer: Layer, path: list[str], doc: PsdDocument) -> str | None:
    named = side_of_name(layer.name)
    if named:
        return named
    for item in reversed(path[:-1]):
        named = side_of_name(item)
        if named:
            return named
        if "左" in item:
            return "L"
        if "右" in item:
            return "R"
    return side_of_box(layer_content_box(layer), doc.width)


def check_document(doc: PsdDocument, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    from .classify import classify_layer
    from .profile import analyze_profile

    profile = profile or analyze_profile(doc)
    checks = profile.get("checks") or {}
    hard: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    hidden_layers: list[dict[str, Any]] = []
    for layer, _path, visible in _iter_pixel_layers(doc, False):
        if visible or is_background_name(layer.name) or opaque_count(layer) == 0:
            continue
        hidden_layers.append({"layer_id": layer.layer_id, "name": layer.name})
        hard.append(
            _violation(
                "R9",
                f"{layer.name} 仍是隐藏层且有像素。Cubism 会导入隐藏层，备份和残留层必须删掉，不能只隐藏。",
                name=layer.name,
                layer_id=layer.layer_id,
            )
        )
    rows = _visible_pixel_layers(doc)
    names = [layer.name for layer, _ in rows if not is_background_name(layer.name)]
    counted: dict[str, int] = {}
    for name in names:
        counted[name] = counted.get(name, 0) + 1
    for name, count in counted.items():
        if count > 1 and name != "未分配":
            hard.append(_violation("R9", f"可见层里有 {count} 个同名图层：{name}。", name=name))
        if name == "未分配" and count:
            hard.append(_violation("R9", f"还有 {count} 层未分配像素，不能交给建模。", name=name))

    pair_map: dict[str, dict[str, list[Layer]]] = {}
    has_eye = False
    has_brow = False
    has_mouth = False
    has_hair = False
    has_face = False
    eye_side = {"L": {"white": False, "ball": False, "lid": False}, "R": {"white": False, "ball": False, "lid": False}}
    mouth_flags = {"upper": False, "lower": False, "inner": False}
    hair_flags = {"front": False, "side_l": False, "side_r": False, "back": False}
    brow_sides = set()
    whites: list[tuple[str | None, Layer]] = []
    balls: list[tuple[str | None, Layer]] = []

    for layer, path in rows:
        name = layer.name.strip()
        if is_background_name(name):
            continue
        if opaque_count(layer) == 0:
            continue
        box = layer_content_box(layer)
        if name == "未分配":
            continue
        if is_unnamed_name(name) and opaque_count(layer) > 0:
            hard.append(_violation("R1", f"{name} 仍是未命名层，必须先拆成建模部件并改名。", name=name, layer_id=layer.layer_id))
        if layer.width >= doc.width * 0.95 and layer.height >= doc.height * 0.95:
            hard.append(_violation("R8", f"{name} 仍接近整张画布，自动网格不好贴合。", name=name, layer_id=layer.layer_id))
        if is_incomplete_eye_name(name):
            if checks.get("human_eyes", True):
                hard.append(_violation("R3", f"{name} 还是整只眼睛，没有拆成睫毛、眼珠、眼白。", name=name, layer_id=layer.layer_id))
            has_eye = True
        if checks.get("human_eyes", True) and any(token in name for token in EYE_WHITE) and eye_white_looks_complete_eye(layer):
            hard.append(
                _violation(
                    "R3",
                    f"{name} 里还有整眼、睫毛或眼珠。眼白层只能留眼白，不能把下睫毛或眼下阴影并进去。",
                    name=name,
                    layer_id=layer.layer_id,
                )
            )
        if any(token in name for token in EYE_WHITE) and eye_white_has_hole(layer):
            hard.append(_violation("R7", f"{name} 中间是空的。眼白要补全被眼珠挡住的部分。", name=name, layer_id=layer.layer_id))
        if any(token in name for token in EYE_WHITE) and eye_white_is_split(layer):
            hard.append(_violation("R7", f"{name} 被眼珠挖成了两块。眼白要补成完整一块。", name=name, layer_id=layer.layer_id))
        if name in {"脸", "轮廓"} or name.endswith("脸"):
            if face_has_leftover_features(layer):
                hard.append(_violation("R1", f"{name} 上还留着眉、眼或嘴的线。五官要拆走，脸上只留脸。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"衬衫", "衣服"} or name in {"衬衫", "衣服"}:
            if shirt_has_hands(layer):
                hard.append(_violation("R1", f"{name} 底下还带着手当像素。手要单独拆出去。", name=name, layer_id=layer.layer_id))
            if shirt_has_jacket(layer):
                hard.append(_violation("R1", f"{name} 还带着外套、领口或脖子残片。衬衫只能留衬衫。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"外套", "夹克"} or name in {"外套", "夹克"}:
            if jacket_has_shirt(layer):
                hard.append(_violation("R1", f"{name} 内侧还带着衬衫残片。外套只能留外套。", name=name, layer_id=layer.layer_id))
        if name in {"项链", "项圈", "领饰"} and necklace_is_mixed(layer):
            hard.append(_violation("R1", f"{name} 还带着脖子皮肤或衣服。配饰要单独拆干净。", name=name, layer_id=layer.layer_id))
        if name in {"脖子", "颈"} and neck_has_gap(layer):
            hard.append(_violation("R7", f"{name} 中间断开了。脖子要连成一块，并尽量画到嘴附近。", name=name, layer_id=layer.layer_id))
        if name in {"脖子", "颈"} and neck_has_necklace(layer):
            hard.append(_violation("R1", f"{name} 上还留着项链轮廓。脖子只留皮肤，项链单独拆。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"耳", "耳朵"} and part_has_leftover_shards(layer):
            hard.append(_violation("R8", f"{name} 旁边还留着碎块。耳朵只能留耳朵。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"耳", "耳朵"} and ear_has_gray_shards(layer):
            hard.append(_violation("R8", f"{name} 旁边还留着灰色残片。耳朵只能留耳朵。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"耳", "耳朵"} and ear_has_hair_shards(layer):
            hard.append(_violation("R8", f"{name} 旁边还留着头发残片。耳朵只能留耳朵。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"耳", "耳朵"} and ear_has_tail(layer):
            hard.append(_violation("R8", f"{name} 下面还拖着下颌线或头发。耳朵只能留耳朵。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"耳", "耳朵"} and ear_has_cheek_slab(layer):
            hard.append(_violation("R8", f"{name} 还带着大片脸颊填色。耳朵只能留耳朵。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"手", "手掌", "手腕"} and hand_has_leftover(layer):
            hard.append(_violation("R1", f"{name} 还带着头发、衣服或其它残片。手只能留手。", name=name, layer_id=layer.layer_id))
        if strip_side(name) in {"鼻", "鼻子"} and nose_box_too_wide(layer):
            hard.append(_violation("R1", f"{name} 范围太宽，不像单独的鼻子。", name=name, layer_id=layer.layer_id))
        if named_side_spans_both(name, box, doc.width):
            hard.append(_violation("R2", f"{name} 已经带了左右名，但像素还跨到另一侧。", name=name, layer_id=layer.layer_id))
        if any(token in strip_side(name) for token in EYE_BALL) and eye_ball_looks_empty(layer):
            hard.append(_violation("R3", f"{name} 几乎没有眼珠像素，不能当建模用眼珠。", name=name, layer_id=layer.layer_id))
        if opaque_count(layer) < min_part_pixels(name, doc.width, doc.height) and not is_background_name(name):
            hard.append(_violation("R1", f"{name} 像素太少，不像完整可动部件。", name=name, layer_id=layer.layer_id))
        if name in {"前发", "刘海"} or name.startswith("侧发") or name in {"侧L", "侧R"}:
            if hair_has_flat_cut(layer):
                hard.append(_violation("R8", f"{name} 下沿是平切直线，只按矩形切开不能算建模可用。", name=name, layer_id=layer.layer_id))
            if hair_has_vertical_cut(layer):
                hard.append(_violation("R8", f"{name} 左右是平切直线，只按矩形切开不能算建模可用。", name=name, layer_id=layer.layer_id))
            if (name.startswith("侧发") or name in {"侧L", "侧R"}) and hair_has_wide_top(layer):
                hard.append(_violation("R8", f"{name} 上沿是平切宽边，只按矩形切开不能算建模可用。", name=name, layer_id=layer.layer_id))
        if is_paint_name(name):
            hard.append(_violation("R6", f"{name} 仍是线稿/阴影/填色碎层。轮廓线要合并回对应部件，不能单独当可动层。", name=name, layer_id=layer.layer_id))
        if name in {"嘴", "嘴巴"}:
            if checks.get("human_mouth", True):
                hard.append(_violation("R4", "嘴巴还没拆成上唇、下唇、口腔。", name=name, layer_id=layer.layer_id))
            has_mouth = True
        if name in {"头发"}:
            if checks.get("human_hair", True):
                hard.append(_violation("R5", "头发还没拆成前发、侧发、后发。", name=name, layer_id=layer.layer_id))
            has_hair = True
        if name in {"脸", "轮廓"} or name.endswith("脸"):
            has_face = True
            if box[1] > doc.height * 0.08:
                warnings.append(_violation("R7", f"{name} 上沿偏下，额头或被头发挡住的区域可能还没补全。", name=name))

        side = _layer_side(layer, path, doc)
        base = strip_side(name)
        if any(token in name for token in EYE_WHITE + EYE_BALL + EYE_LID) or is_incomplete_eye_name(name):
            has_eye = True
        if side in {"L", "R"}:
            if any(token in base for token in EYE_WHITE):
                eye_side[side]["white"] = True
                whites.append((side, layer))
            if any(token in base for token in EYE_BALL):
                eye_side[side]["ball"] = True
                balls.append((side, layer))
            if any(token in base for token in EYE_LID):
                eye_side[side]["lid"] = True
        if any(token == base or base.startswith(token) for token in ("眉", "眉毛")):
            has_brow = True
            if side:
                brow_sides.add(side)
            elif spans_both_sides(box, doc.width):
                hard.append(_violation("R2", f"{name} 左右眉还在同一层。", name=name, layer_id=layer.layer_id))
        if any(token in name for token in MOUTH_UPPER):
            mouth_flags["upper"] = True
            has_mouth = True
        if any(token in name for token in MOUTH_LOWER):
            mouth_flags["lower"] = True
            has_mouth = True
        if any(token in name for token in MOUTH_INNER):
            mouth_flags["inner"] = True
            has_mouth = True
        if any(token in name for token in HAIR_FRONT):
            hair_flags["front"] = True
            has_hair = True
        if any(token in name for token in HAIR_SIDE):
            has_hair = True
            if side == "L" or name.endswith("L") or "侧L" in name or "鬓发L" in name:
                hair_flags["side_l"] = True
            if side == "R" or name.endswith("R") or "侧R" in name or "鬓发R" in name:
                hair_flags["side_r"] = True
        if any(token in name for token in HAIR_BACK):
            hair_flags["back"] = True
            has_hair = True
        pair_name = name not in PAIR_EXCEPTIONS and base not in PAIR_EXCEPTIONS
        if pair_name and (side_of_name(name) or any(base == key or base.startswith(key) for key in PAIR_KEYS)):
            pair_map.setdefault(base, {}).setdefault(side or "C", []).append(layer)
            if side is None and spans_both_sides(box, doc.width) and any(base == key or base.startswith(key) for key in PAIR_KEYS):
                hard.append(_violation("R2", f"{name} 左右还在同一层。", name=name, layer_id=layer.layer_id))

        info = classify_layer(layer, doc)
        if info.get("needs_split"):
            hard.append(_violation("R1", f"{name} 还需要继续拆。", name=name, layer_id=layer.layer_id, role=info.get("role")))

    for base, sides in pair_map.items():
        left_layers = sides.get("L") or []
        right_layers = sides.get("R") or []
        if left_layers and not right_layers:
            hard.append(_violation("R2", f"有 {base}L 但没有对应的右侧部件。", name=base))
        if right_layers and not left_layers:
            hard.append(_violation("R2", f"有 {base}R 但没有对应的左侧部件。", name=base))
        if left_layers and right_layers:
            left, right = left_layers[0], right_layers[0]
            lb, rb = layer_content_box(left), layer_content_box(right)
            lw, lh = lb[2] - lb[0], lb[3] - lb[1]
            rw, rh = rb[2] - rb[0], rb[3] - rb[1]
            size_ratio = max(lw / max(1, rw), rw / max(1, lw), lh / max(1, rh), rh / max(1, lh))
            area_ratio = max(opaque_count(left), opaque_count(right)) / max(1, min(opaque_count(left), opaque_count(right)))
            face = is_face_pair_name(base + "L") or base in FACE_PAIR_KEYS
            size_limit = FACE_SIZE_RATIO if face else PAIR_SIZE_RATIO
            area_limit = FACE_AREA_RATIO if face else PAIR_AREA_RATIO
            if size_ratio > size_limit or area_ratio > area_limit:
                hard.append(
                    _violation(
                        "R2",
                        f"{left.name} / {right.name} 尺寸差太大：L {lw}x{lh}，R {rw}x{rh}。",
                        name=base,
                    )
                )

    if has_eye and checks.get("human_eyes", True):
        for side in ("L", "R"):
            missing = []
            if not eye_side[side]["lid"]:
                missing.append("睫毛/上眼睑/眼线")
            if not eye_side[side]["ball"]:
                missing.append("眼珠/瞳孔")
            if not eye_side[side]["white"]:
                missing.append("眼白")
            if missing:
                hard.append(_violation("R3", f"{side} 眼还缺：{'、'.join(missing)}。"))
        lids: list[tuple[str | None, Layer]] = []
        for layer, path in rows:
            name = layer.name.strip()
            side = _layer_side(layer, path, doc)
            base = strip_side(name)
            if side in {"L", "R"} and any(token in base for token in EYE_LID):
                lids.append((side, layer))
        for side, white in whites:
            white_area = opaque_count(white)
            for ball_side, ball in balls:
                if side and ball_side and side != ball_side:
                    continue
                if opaque_count(ball) and white_area < opaque_count(ball):
                    warnings.append(_violation("R7", f"{white.name} 面积小于 {ball.name}，眼白可能没补全。"))
                if eye_ball_takes_lashes(ball, white, doc):
                    hard.append(
                        _violation(
                            "R3",
                            f"{ball.name} 超出 {white.name}，还带着睫毛或整眼线。眼珠只能留虹膜和瞳孔。",
                            name=ball.name,
                            layer_id=ball.layer_id,
                        )
                    )
            for lid_side, lid in lids:
                if side and lid_side and side != lid_side:
                    continue
                if eye_lid_takes_iris(lid, white, doc) or eye_lid_has_eye_fill(lid, white, doc):
                    hard.append(
                        _violation(
                            "R3",
                            f"{lid.name} 里还有眼珠或眼白。上眼睑只留睫毛和眼线。",
                            name=lid.name,
                            layer_id=lid.layer_id,
                        )
                    )
            for ball_side, ball in balls:
                if side and ball_side and side != ball_side:
                    continue
                if eye_ball_has_side_sclera(ball, white, doc):
                    hard.append(
                        _violation(
                            "R3",
                            f"{ball.name} 两侧还留着眼白。眼珠只能留虹膜和瞳孔。",
                            name=ball.name,
                            layer_id=ball.layer_id,
                        )
                    )

    if has_brow and brow_sides != {"L", "R"} and brow_sides:
        hard.append(_violation("R2", "眉毛左右没有成对分开。"))
    if has_mouth and checks.get("human_mouth", True):
        missing = []
        if not mouth_flags["upper"]:
            missing.append("上唇")
        if not mouth_flags["lower"]:
            missing.append("下唇")
        if not mouth_flags["inner"]:
            missing.append("口腔")
        if missing:
            hard.append(_violation("R4", f"嘴巴还缺：{'、'.join(missing)}。"))
    if has_hair and checks.get("human_hair", True):
        missing = []
        front_ok = hair_flags["front"] or (hair_flags["side_l"] and hair_flags["side_r"])
        if not front_ok:
            missing.append("前发/前中")
        if checks.get("require_hair_sides", True):
            if not hair_flags["side_l"]:
                missing.append("侧发L/前L")
            if not hair_flags["side_r"]:
                missing.append("侧发R/前R")
        if not hair_flags["back"]:
            missing.append("后发")
        if missing:
            hard.append(_violation("R5", f"头发还缺：{'、'.join(missing)}。"))
    if checks.get("require_legs") and not any(
        any(token in layer.name for token in ("腿", "大腿", "小腿", "脚", "鞋", "靴")) for layer, _path in rows
    ):
        warnings.append(_violation("R1", "当前按全身检查，但还没看到腿、脚或鞋。半身图请确认人设分析里的画幅。"))
    if (has_eye or has_mouth or has_brow) and not has_face:
        warnings.append(_violation("R7", "有五官但没有完整脸/轮廓。转头时可能缺额头或后脑。"))

    face_layer = next((layer for layer, _path in rows if layer.name in {"脸", "轮廓"} or layer.name.endswith("脸")), None)
    front_layer = next((layer for layer, _path in rows if layer.name in {"前发", "刘海"}), None)
    if (
        checks.get("human_hair", True)
        and face_layer is not None
        and front_layer is not None
        and front_hair_swallows_side(front_layer, face_layer)
    ):
        hard.append(
            _violation(
                "R5",
                f"{front_layer.name} 吞进了两侧头发。前发只留刘海和头顶，侧发要单独留下。",
                name=front_layer.name,
                layer_id=front_layer.layer_id,
            )
        )
    if face_layer is not None and checks.get("human_ears", True):
        for layer, _path in rows:
            if strip_side(layer.name) in {"耳", "耳朵"} and ear_swallows_face(layer, face_layer, doc):
                hard.append(
                    _violation(
                        "R8",
                        f"{layer.name} 吞进了脸部填色。耳朵只能留耳朵，不能带走脸颊。",
                        name=layer.name,
                        layer_id=layer.layer_id,
                    )
                )
            if strip_side(layer.name) in {"耳", "耳朵"} and face_keeps_ear_art(face_layer, layer, doc):
                hard.append(
                    _violation(
                        "R1",
                        f"{face_layer.name} 上还留着{layer.name}的耳朵填色。耳朵要拆走，脸上只留完整脸底。",
                        name=face_layer.name,
                        layer_id=face_layer.layer_id,
                    )
                )

    order = [layer for layer, _path in rows]
    face_layers = [layer for layer in order if layer.name in {"脸", "轮廓"} or layer.name.endswith("脸")]
    feature_layers = [
        layer
        for layer in order
        if any(token in layer.name for token in EYE_WHITE + EYE_BALL + EYE_LID + ("眉", "鼻", "上唇", "下唇", "口腔"))
    ]
    if face_layers and feature_layers:
        face_index = max(order.index(layer) for layer in face_layers)
        feature_index = min(order.index(layer) for layer in feature_layers)
        if face_index > feature_index:
            hard.append(_violation("R9", "脸叠在眼睛或五官上面，合成后会挡住五官。脸要放在眼睛下面。", name=face_layers[0].name))

    if has_face and hair_flags["back"] and checks.get("require_back_hair_covers_head", True):
        face_box = None
        back_layers = []
        for layer, _path in rows:
            if layer.name in {"脸", "轮廓"} or layer.name.endswith("脸"):
                face_box = layer_content_box(layer)
            if any(token in layer.name for token in HAIR_BACK):
                back_layers.append(layer)
        if face_box and back_layers:
            back_top = min(layer_content_box(layer)[1] for layer in back_layers)
            if back_top > face_box[1] + 40:
                hard.append(_violation("R5", "后发没有盖住头顶或后脑。后发要包含头皮和后脑填色。", name=back_layers[0].name))

    remaining_split = []
    unnamed = []
    paint = []
    full_canvas = []
    for layer, _path in rows:
        name = layer.name.strip()
        if is_background_name(name) or name == "未分配":
            continue
        info = classify_layer(layer, doc)
        item = {"layer_id": layer.layer_id, "name": name, "role": info.get("role")}
        if info.get("needs_split"):
            remaining_split.append(item)
        if is_unnamed_name(name):
            unnamed.append(item)
        if info.get("needs_merge") or is_paint_name(name):
            paint.append(item)
        if layer.width >= doc.width * 0.95 and layer.height >= doc.height * 0.95:
            full_canvas.append(item)

    modeling_ready = not hard
    from .paint_gaps import build_paint_gap_checklist, paint_gap_summary

    paint_gap_checklist = build_paint_gap_checklist(doc, warnings)
    paint_gap = paint_gap_summary(paint_gap_checklist)
    return {
        "modeling_ready": modeling_ready,
        "hard_count": len(hard),
        "warning_count": len(warnings),
        "violations": hard,
        "warnings": warnings,
        "paint_gap_checklist": paint_gap_checklist,
        "paint_gap_summary": paint_gap,
        "remaining_split": remaining_split,
        "unnamed_layers": unnamed,
        "paint_layers": paint,
        "full_canvas_layers": full_canvas,
        "hidden_layers": hidden_layers,
        "profile": profile,
        "enabled_checks": profile.get("enabled_checks", []),
        "skipped_checks": profile.get("skipped_checks", []),
        "red_lines": RED_LINES,
        "summary": (
            "已通过建模红线检查。仍需按 paint_gap_checklist 补遮挡后再做大动作，否则仍会露洞。"
            if modeling_ready
            else "未通过建模红线检查，不能当作建模可用成品交付。"
        ),
    }


def classify_needs_split(layer: Layer, doc: PsdDocument, role: str, named_part: bool, full_canvas: bool) -> bool:
    name = (layer.name or "").strip()
    if layer.kind != "pixel" or is_background_name(name):
        return False
    if opaque_count(layer) == 0:
        return False
    box = layer_content_box(layer)
    if is_unnamed_name(name) and opaque_count(layer) > 0:
        return True
    if is_incomplete_eye_name(name) or name in {"嘴", "嘴巴", "头发"}:
        return True
    if any(token in name for token in EYE_WHITE) and eye_white_looks_complete_eye(layer):
        return True
    if name in {"项链", "项圈", "领饰"} and necklace_is_mixed(layer):
        return True
    if name in {"衬衫", "衣服"} and (shirt_has_hands(layer) or shirt_has_jacket(layer)):
        return True
    if (strip_side(name) in {"外套", "夹克"} or name in {"外套", "夹克"}) and jacket_has_shirt(layer):
        return True
    if name in {"脖子", "颈"} and (neck_has_gap(layer) or neck_has_necklace(layer)):
        return True
    if strip_side(name) in {"耳", "耳朵"} and (
        part_has_leftover_shards(layer) or ear_has_gray_shards(layer) or ear_has_hair_shards(layer) or ear_has_tail(layer)
    ):
        return True
    if strip_side(name) in {"手", "手掌", "手腕"} and hand_has_leftover(layer):
        return True
    if is_combined_name(name) and (spans_both_sides(box, doc.width) or full_canvas or not named_part):
        return True
    if named_part and side_of_name(name) is None:
        base = strip_side(name)
        if name not in PAIR_EXCEPTIONS and base not in PAIR_EXCEPTIONS:
            if any(base == key or base.startswith(key) for key in PAIR_KEYS) and spans_both_sides(box, doc.width):
                return True
    if is_paint_name(name) and (full_canvas or spans_both_sides(box, doc.width) or role == "mixed"):
        return True
    if role == "mixed":
        return True
    if full_canvas and not named_part:
        return True
    return False
