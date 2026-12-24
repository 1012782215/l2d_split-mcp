from __future__ import annotations

from typing import Any

import numpy as np

from .psd_io import Layer, PsdDocument, flatten_layers
from .rules import RED_LINES, layer_content_box, strip_side
from .split_ops import _label_components

DISCLAIMER = (
    "modeling_ready=true 只表示「拆层红线」通过，不等于遮挡已补完。"
    "未按补画清单处理就做大角度转头、张嘴、撩发，一定会露洞或穿帮。"
    "本 MCP 不自动补画，只出清单与提示词，供 PS/CSP 手改或交给支持出图的 MCP/模型。"
)


def _style_prompts(_doc: PsdDocument) -> tuple[str, str]:
    zh = "日系二次元插画，厚涂偏赛璐璐，与原件线条/色号一致，角色半身立绘"
    en = "anime illustration, cel-shaded, match original lineart and palette, character bust portrait"
    return zh, en


def _layer_by_base(by_name: dict[str, Layer], base: str) -> Layer | None:
    if base in by_name:
        return by_name[base]
    for name, layer in by_name.items():
        if strip_side(name) == base:
            return layer
    return None


def _layer_canvas(layer: Layer, doc: PsdDocument) -> np.ndarray:
    canvas = np.zeros((doc.height, doc.width, 4), dtype=np.uint8)
    if layer.rgba is None or layer.width <= 0 or layer.height <= 0:
        return canvas
    y1 = max(0, layer.top)
    x1 = max(0, layer.left)
    y2 = min(doc.height, layer.bottom)
    x2 = min(doc.width, layer.right)
    canvas[y1:y2, x1:x2] = layer.rgba[y1 - layer.top : y2 - layer.top, x1 - layer.left : x2 - layer.left]
    return canvas


def _item(
    item_id: str,
    part: str,
    priority: str,
    when: str,
    what: str,
    bbox: list[int] | None = None,
    reference_parts: list[str] | None = None,
    done_if: str = "",
    prompt_zh: str = "",
    prompt_en: str = "",
    negative_prompt: str = "文字, 水印, logo, 多肢体, 整图重绘",
) -> dict[str, Any]:
    return {
        "id": item_id,
        "part": part,
        "priority": priority,
        "when": when,
        "what": what,
        "bbox": bbox,
        "reference_parts": reference_parts or [part],
        "done_if": done_if or f"{part} 层在对应动作下不再露透明洞。",
        "prompt_zh": prompt_zh,
        "prompt_en": prompt_en,
        "negative_prompt": negative_prompt,
        "mcp_note": "只生成透明底补丁，贴回指定部件层；不要整图重绘，不要覆盖其他部件。",
    }


def build_paint_gap_checklist(doc: PsdDocument, warnings: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    by_name = {layer.name: layer for layer in flatten_layers(doc.layers) if layer.kind == "pixel"}
    items: list[dict[str, Any]] = []
    style_zh, style_en = _style_prompts(doc)

    face = _layer_by_base(by_name, "脸") or by_name.get("轮廓")
    ear_l = _layer_by_base(by_name, "耳L")
    ear_r = _layer_by_base(by_name, "耳R")
    if ear_l is None:
        ear_l = next((by_name[k] for k in by_name if strip_side(k) in {"耳", "耳朵"} and k.endswith("L")), None)
    if ear_r is None:
        ear_r = next((by_name[k] for k in by_name if strip_side(k) in {"耳", "耳朵"} and k.endswith("R")), None)

    if face is not None and ear_l is not None and ear_r is not None:
        for ear_name, ear_layer in (("耳L", ear_l), ("耳R", ear_r)):
            box = layer_content_box(ear_layer)
            items.append(
                _item(
                    f"ear_attach_skin_{ear_name}",
                    "脸",
                    "must",
                    "耳朵单独旋转、ParamAngleX 转头或耳部物理时",
                    f"在{ear_name}后缘与脸颊衔接处补足肤色底（或与耳层内缘重叠无透明洞）；耳层移动时不能露出空白",
                    bbox=[box[0] - 6, box[1] - 4, box[2] + 6, box[3] + 8],
                    reference_parts=["脸", ear_layer.name],
                    prompt_zh=f"{style_zh}，仅在{ear_layer.name}贴脸一侧补一小块衔接肤色，不画耳朵外形，透明底",
                    prompt_en=f"{style_en}, small skin patch behind {ear_layer.name} attachment only, transparent background",
                )
            )

    if face is not None and face.rgba is not None:
        canvas = _layer_canvas(face, doc)
        alpha = canvas[:, :, 3] > 8
        for ear_layer, side_label in ((ear_l, "左"), (ear_r, "右")):
            if ear_layer is None:
                continue
            box = layer_content_box(ear_layer)
            pad = max(8, int((box[2] - box[0]) * 0.15))
            x0 = max(0, box[0] - pad)
            x1 = min(doc.width, box[2] + pad)
            y0 = max(0, box[1] - pad)
            y1 = min(doc.height, box[3] + pad)
            zone = np.zeros_like(alpha, dtype=bool)
            zone[y0:y1, x0:x1] = True
            hole = ~alpha & zone
            if int(hole.sum()) > 80:
                items.append(
                    _item(
                        f"face_ear_socket_{side_label}",
                        "脸",
                        "must",
                        "耳朵单独旋转或 ParamAngleX 转头时",
                        f"在{side_label}耳附着区补完整肤色底（可与耳层边缘衔接，但不能留透明洞）",
                        bbox=[x0, y0, x1, y1],
                        reference_parts=["脸", ear_layer.name],
                        prompt_zh=f"{style_zh}，仅绘制脸部{side_label}侧耳后衔接的肤色补洞，透明底",
                        prompt_en=f"{style_en}, skin-tone patch behind {side_label} ear attachment zone only, transparent background",
                    )
                )

    back = _layer_by_base(by_name, "后发")
    if back is not None and back.rgba is not None:
        canvas = _layer_canvas(back, doc)
        mask = canvas[:, :, 3] > 8
        if mask.any():
            box = layer_content_box(back)
            bh = max(1, box[3] - box[1])
            y_start = min(doc.height, box[1] + int(bh * 0.12))
            y_end = min(doc.height, box[1] + int(bh * 0.62))
            x_start = max(0, box[0])
            x_end = min(doc.width, box[2])
            mid_band = mask[y_start:y_end, x_start:x_end]
            if mid_band.size and float(mid_band.mean()) < 0.22:
                items.append(
                    _item(
                        "back_hair_scalp_strand_gap",
                        back.name,
                        "must",
                        "低头、转头或后发摆动时",
                        "头皮区与下方背发束之间有空带：用与原件一致的发色填色连接，不要留下透明带",
                        bbox=[x_start, y_start, x_end, y_end],
                        reference_parts=[back.name, "前发", "前中", "前L", "前R"],
                        prompt_zh=f"{style_zh}，仅补后脑勺头皮与下方长发束之间的发丝连接带，发色/走向与原件一致，透明底",
                        prompt_en=f"{style_en}, hair bridge between scalp fill and lower back locks, match original hair color, transparent background",
                    )
                )
            labels, count = _label_components(mask)
            sizes = sorted(((int((labels == i).sum()), i) for i in range(1, count + 1)), reverse=True)
            if len(sizes) >= 2 and sizes[1][0] > max(800, int(sizes[0][0] * 0.05)):
                ys, _xs = np.where(mask)
                y_min = int(ys.min())
                scalp_band = mask & (np.arange(doc.height)[:, None] < y_min + max(120, int(bh * 0.35)))
                lower_band = mask & (np.arange(doc.height)[:, None] > y_min + max(200, int(bh * 0.55)))
                if scalp_band.any() and lower_band.any() and int((mask & ~scalp_band & ~lower_band).sum()) < int(mask.sum() * 0.35):
                    mid = mask & ~scalp_band & ~lower_band
                    if mid.any():
                        my, mx = np.where(mid)
                        gap_bbox = [int(mx.min()), int(my.min()), int(mx.max() + 1), int(my.max() + 1)]
                        items.append(
                            _item(
                                "back_hair_mid_gap",
                                back.name,
                                "must",
                                "低头、转头或后发物理摆动时",
                                "把头顶发区与下方背发束之间的空白补成连续发丝（颜色与走向接原件）",
                                bbox=gap_bbox,
                                reference_parts=[back.name, "前发", "前中"],
                                prompt_zh=f"{style_zh}，仅补后脑勺中间缺失的发丝区域，连接上方头皮/发顶与下方长发束，透明底",
                                prompt_en=f"{style_en}, fill missing hair between scalp block and lower back locks only, transparent background",
                            )
                        )

    for lip_name, thresh in (("上唇", 400), ("下唇", 400)):
        lip = _layer_by_base(by_name, lip_name) or by_name.get(lip_name)
        if lip is not None and lip.rgba is not None:
            px = int((lip.rgba[:, :, 3] > 8).sum())
            if px < thresh:
                box = layer_content_box(lip)
                items.append(
                    _item(
                        f"lip_thin_{lip_name}",
                        lip.name,
                        "should",
                        "张嘴 ParamMouthOpenY 较大时",
                        "加厚唇形闭合线与中缝填色，口腔仍由口腔层露出；上唇可加少量肤色压住口腔上沿",
                        bbox=box,
                        reference_parts=[lip.name, "口腔", "脸"],
                        prompt_zh=f"{style_zh}，仅加厚{lip.name}线稿与填色，保持闭合表情，透明底",
                        prompt_en=f"{style_en}, thicken {lip.name} line and fill only, closed mouth, transparent background",
                    )
                )

    hand_metrics: list[tuple[str, Layer, int, int, int]] = []
    for hand_name in ("手L", "手R"):
        hand = _layer_by_base(by_name, hand_name)
        if hand is not None and hand.rgba is not None:
            box = layer_content_box(hand)
            h = max(1, box[3] - box[1])
            w = max(1, box[2] - box[0])
            px = int((hand.rgba[:, :, 3] > 8).sum())
            hand_metrics.append((hand.name, hand, px, h, w))
    median_px = sorted(row[2] for row in hand_metrics)[len(hand_metrics) // 2] if hand_metrics else 0
    for hand_name, hand, px, h, w in hand_metrics:
        area = h * w
        sparse = px > 0 and px / area < 0.22
        small = h < 180 or w < 120
        much_smaller = median_px > 0 and px < int(median_px * 0.55)
        if small or sparse or much_smaller:
            box = layer_content_box(hand)
            items.append(
                _item(
                    f"hand_incomplete_{hand_name}",
                    hand.name,
                    "optional",
                    "手腕旋转或手臂 ParamAngle 幅度较大时",
                    "原稿手指较糊或填色偏稀：按需要补清指尖/手背结构，或减少该手的变形幅度",
                    bbox=box,
                    reference_parts=[hand.name],
                    prompt_zh=f"{style_zh}，仅修复{hand.name}区域的手背与指尖结构，肤色与线稿一致，透明底",
                    prompt_en=f"{style_en}, refine hand and fingers on {hand.name} only, transparent background",
                )
            )

    shirt = _layer_by_base(by_name, "衬衫") or _layer_by_base(by_name, "上衣")
    if shirt is not None and shirt.rgba is not None:
        canvas = _layer_canvas(shirt, doc)
        mask = canvas[:, :, 3] > 8
        if mask.any():
            ys, _ = np.where(mask)
            bottom = int(ys.max())
            foot = mask[max(0, bottom - 40) : bottom + 1, :]
            dark = foot & (canvas[max(0, bottom - 40) : bottom + 1, :, :3].astype(np.int16).sum(axis=2) < 120)
            if int(dark.sum()) > 30:
                sbox = layer_content_box(shirt)
                items.append(
                    _item(
                        "shirt_hem_specks",
                        shirt.name,
                        "optional",
                        "身体摆动或缩放查看贴图时",
                        "清理衣服下摆附近的杂线与深色碎点，保持衣摆轮廓跟随该层填色",
                        bbox=[sbox[0], bottom - 40, sbox[2], bottom + 4],
                        reference_parts=[shirt.name],
                        prompt_zh=f"{style_zh}，仅清理{shirt.name}下摆多余杂线碎点，不改动其他部件",
                        prompt_en=f"{style_en}, remove stray specks on {shirt.name} hem only, transparent background",
                    )
                )

    for ear_layer in (ear_l, ear_r):
        if ear_layer is None:
            continue
        ear_name = ear_layer.name
        box = layer_content_box(ear_layer)
        items.append(
            _item(
                f"ear_edge_clean_{ear_name}",
                ear_name,
                "optional",
                "耳部单独 Param 或近距离查看贴图时",
                "检查耳廓外是否仍拖着极细下颌线/线稿残片；有则擦掉，只留耳形",
                bbox=box,
                reference_parts=[ear_name, "脸"],
                prompt_zh=f"{style_zh}，仅修整{ear_name}外轮廓，去掉非耳朵的细线残片，透明底",
                prompt_en=f"{style_en}, clean {ear_name} outer contour, remove jaw-line shards only, transparent background",
            )
        )

    for white_name in [n for n in by_name if "眼白" in n]:
        white = by_name[white_name]
        if white.rgba is not None:
            pupil_guess = white_name.replace("眼白", "眼珠")
            refs = [white_name]
            if pupil_guess in by_name:
                refs.append(pupil_guess)
            items.append(
                _item(
                    f"eye_white_clip_{white_name}",
                    white_name,
                    "should",
                    "眼珠 ParamEyeBall 移动或眨眼变形时",
                    "确认眼白在眼珠下方为完整椭圆块，并在 Cubism 里把眼珠剪贴到眼白；若眼球会滚到边缘，可适当外延眼白",
                    bbox=layer_content_box(white),
                    reference_parts=refs,
                    prompt_zh=f"{style_zh}，仅补全{white_name}被虹膜挡住区域的白色眼底，不透明眼白",
                    prompt_en=f"{style_en}, complete sclera under iris for {white_name} only",
                    negative_prompt="文字, 水印, 睫毛, 虹膜",
                )
            )

    neck = _layer_by_base(by_name, "脖子")
    if neck is not None:
        box = layer_content_box(neck)
        min_neck = max(280, int(doc.height * 0.12))
        if box[3] - box[1] < min_neck:
            items.append(
                _item(
                    "neck_length",
                    neck.name,
                    "should",
                    "头部俯仰或衣领遮挡变化时",
                    "确认脖子填色连贯并延伸到衣领上方（官方建议接近嘴附近高度），与上衣接缝用胶水处理",
                    bbox=box,
                    reference_parts=[neck.name, "脸", shirt.name if shirt else "衬衫"],
                    prompt_zh=f"{style_zh}，仅向上延长颈部肤色填色一小块，与现有脖子同色，透明底",
                    prompt_en=f"{style_en}, extend neck skin tone upward slightly, transparent background",
                )
            )

    if warnings:
        for warn in warnings:
            if warn.get("id") == "R7" and warn.get("name"):
                name = str(warn["name"])
                layer = by_name.get(name) or _layer_by_base(by_name, name)
                if layer is None:
                    continue
                items.append(
                    _item(
                        f"warn_r7_{name}",
                        name,
                        "should",
                        "对应部件变形或露边时",
                        warn.get("message", "按 R7 补全遮挡。"),
                        bbox=layer_content_box(layer),
                        reference_parts=[name],
                        prompt_zh=f"{style_zh}，按清单补全 {name} 被遮挡区域，透明底",
                        prompt_en=f"{style_en}, inpaint occluded area for part {name} only, transparent background",
                    )
                )

    items.append(
        _item(
            "workflow_import_psd",
            "（流程）",
            "must",
            "准备导入 Cubism 前",
            "保留当前素材拆分稿；另做一份载入用 PSD：每部件一层、应用蒙版、删路径、无同名层。不要把合并稿覆盖拆分稿。",
            reference_parts=[],
            done_if="拆分稿与载入稿分开保存。",
            prompt_zh="",
            prompt_en="",
            negative_prompt="",
        )
    )

    if not any(i["priority"] == "must" for i in items if i["part"] not in {"（流程）"}):
        items.insert(
            0,
            _item(
                "manual_review",
                "（全稿）",
                "must",
                "任意中大幅度参数动画前",
                "自动扫描未命中明显空洞时，仍必须人工做一轮：转头、张嘴、眨眼、撩发预览，记录露洞再补。",
                reference_parts=["脸", "后发", "前发", "口腔"],
                done_if="在 Cubism 或合成预览里中大动作不露透明洞。",
                prompt_zh="",
                prompt_en="",
            ),
        )

    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        out.append(item)
    return out


def paint_gap_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    must = sum(1 for i in items if i["priority"] == "must")
    should = sum(1 for i in items if i["priority"] == "should")
    optional = sum(1 for i in items if i["priority"] == "optional")
    return {
        "disclaimer": DISCLAIMER,
        "must_count": must,
        "should_count": should,
        "optional_count": optional,
        "total_count": len(items),
        "red_line_r7": next((r for r in RED_LINES if r["id"] == "R7"), None),
    }


def checklist_to_markdown(items: list[dict[str, Any]], title: str, psd_path: str) -> str:
    summary = paint_gap_summary(items)
    lines = [
        f"# {title}",
        "",
        f"拆分稿：`{psd_path}`",
        "",
        summary["disclaimer"],
        "",
        f"- 必须补（must）：{summary['must_count']} 项",
        f"- 建议补（should）：{summary['should_count']} 项",
        f"- 可选（optional）：{summary['optional_count']} 项",
        "",
        "## 清单",
        "",
    ]
    for item in items:
        lines.append(f"### {item['part']} — {item['priority']}")
        lines.append(f"- **何时会出问题**：{item['when']}")
        lines.append(f"- **要补什么**：{item['what']}")
        if item.get("bbox"):
            b = item["bbox"]
            lines.append(f"- **大致区域 bbox**：`[{b[0]}, {b[1]}, {b[2]}, {b[3]}]`（画布坐标）")
        if item.get("reference_parts"):
            lines.append(f"- **参考部件**：{', '.join(item['reference_parts'])}")
        lines.append(f"- **完成标准**：{item['done_if']}")
        if item.get("prompt_zh"):
            lines.append(f"- **出图提示词（中文）**：{item['prompt_zh']}")
        if item.get("prompt_en"):
            lines.append(f"- **Image prompt (EN)**：{item['prompt_en']}")
        if item.get("negative_prompt"):
            lines.append(f"- **Negative**：{item['negative_prompt']}")
        if item.get("mcp_note"):
            lines.append(f"- **贴回注意**：{item['mcp_note']}")
        lines.append("")
    lines.extend(
        [
            "## 交给其他图像 MCP 时",
            "",
            "1. 用 `preview_layer` 或导出的部件 PNG 作参考图（若你的 MCP 支持图生图）。",
            "2. 提示词只用上面「单部件补丁」描述，要求 **透明背景 PNG**。",
            "3. 生成后贴回对应图层，再 `check_split`；补画不改变 `modeling_ready` 的拆层结论，但会决定动画是否穿帮。",
            "",
        ]
    )
    return "\n".join(lines)