from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from .classify import classify_layer
from .psd_io import Layer, PsdDocument, find_layer
from .rules import (
    GROW_PAD,
    raise_if_violations,
    validate_plan_names,
    validate_split_result,
)
from .session import current, persist


def normalize_part(part: dict[str, Any], width: int, height: int) -> dict[str, Any]:
    name = str(part.get("name") or "").strip()
    if not name:
        raise ValueError("每个部件都必须有 name，例如 前中、眼白、上唇")
    group = str(part.get("group") or "").strip()
    polygon = part.get("polygon")
    box = _part_box(part, width, height)
    points = None
    if polygon:
        if not isinstance(polygon, list) or len(polygon) < 3:
            raise ValueError(f"{name} 的 polygon 至少要有 3 个点")
        points = [(int(p[0]), int(p[1])) for p in polygon]
    return {"name": name, "group": group, "box": box, "polygon": points}


def _part_box(part: dict[str, Any], width: int, height: int) -> tuple[int, int, int, int]:
    if all(key in part for key in ("x", "y")) and ("width" in part or "w" in part):
        return _clamp_xywh(part, width, height)
    bbox = part.get("bbox")
    if isinstance(bbox, dict):
        return _clamp_xywh(bbox, width, height)
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        a, b, c, d = [int(v) for v in bbox]
        if c > a and d > b:
            return _clamp_edges(a, b, c, d, width, height)
        return _clamp_xywh({"x": a, "y": b, "width": c, "height": d}, width, height)
    raise ValueError("部件需要 x,y,width,height，或 bbox")


def _clamp_xywh(box: dict[str, Any], width: int, height: int) -> tuple[int, int, int, int]:
    x = int(box.get("x", 0))
    y = int(box.get("y", 0))
    w = int(box.get("width", box.get("w", 0)))
    h = int(box.get("height", box.get("h", 0)))
    if w <= 0 or h <= 0:
        raise ValueError("拆分区域的 width/height 必须大于 0")
    return _clamp_edges(x, y, x + w, y + h, width, height)


def _clamp_edges(left: int, top: int, right: int, bottom: int, width: int, height: int) -> tuple[int, int, int, int]:
    left = max(0, min(width, left))
    top = max(0, min(height, top))
    right = max(0, min(width, right))
    bottom = max(0, min(height, bottom))
    if right <= left or bottom <= top:
        raise ValueError("拆分区域超出画布")
    return left, top, right, bottom


def _layer_canvas(doc: PsdDocument, layer: Layer) -> np.ndarray:
    canvas = np.zeros((doc.height, doc.width, 4), dtype=np.uint8)
    if layer.rgba is None or layer.width <= 0 or layer.height <= 0:
        return canvas
    y1 = max(0, layer.top)
    x1 = max(0, layer.left)
    y2 = min(doc.height, layer.bottom)
    x2 = min(doc.width, layer.right)
    src_y1 = y1 - layer.top
    src_x1 = x1 - layer.left
    canvas[y1:y2, x1:x2] = layer.rgba[src_y1 : src_y1 + (y2 - y1), src_x1 : src_x1 + (x2 - x1)]
    return canvas


def tighten_layer_inplace(layer: Layer) -> bool:
    if layer.kind != "pixel" or layer.rgba is None or layer.width <= 0 or layer.height <= 0:
        return False
    alpha = layer.rgba[:, :, 3]
    ys, xs = np.where(alpha > 0)
    if len(xs) == 0:
        return False
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    if x0 == 0 and y0 == 0 and x1 == layer.width and y1 == layer.height:
        return False
    layer.rgba = layer.rgba[y0:y1, x0:x1].copy()
    layer.left += x0
    layer.top += y0
    layer.right = layer.left + (x1 - x0)
    layer.bottom = layer.top + (y1 - y0)
    return True


def tighten_document(doc: PsdDocument) -> int:
    changed = 0

    def walk(items: list[Layer]) -> None:
        nonlocal changed
        for item in items:
            if item.kind == "group":
                walk(item.children)
                continue
            if tighten_layer_inplace(item):
                changed += 1

    walk(doc.layers)
    return changed


def _layer_index_map(doc: PsdDocument) -> dict[str, int]:
    from .psd_io import flatten_layers

    return {layer.layer_id: index for index, layer in enumerate(flatten_layers(doc.layers))}


def preview_merge(layer_ids: list[str], name: str) -> dict[str, Any]:
    from .psd_io import find_layer
    from .rules import is_paint_name, is_placeholder_part_name, raise_if_violations

    session = current()
    ids = [str(item).strip() for item in layer_ids if str(item).strip()]
    if len(ids) < 2:
        raise ValueError("合并至少需要两个图层。把同一部件的线稿、填色、阴影放在一起。")
    result_name = (name or "").strip()
    if not result_name:
        raise ValueError("合并结果必须有建模部件名，例如 外套L、前发。")
    violations = []
    if is_placeholder_part_name(result_name):
        violations.append({"id": "R1", "message": f"{result_name} 不是建模部件名。"})
    if is_paint_name(result_name):
        violations.append({"id": "R6", "message": f"{result_name} 仍是线稿/阴影名。合并后请用部件名。"})
    raise_if_violations(violations, "合并方案违反建模红线。")

    layers: list[Layer] = []
    for layer_id in ids:
        layer = find_layer(session.document.layers, layer_id)
        if layer is None:
            raise KeyError(f"找不到图层 {layer_id}")
        if layer.kind != "pixel":
            raise ValueError(f"{layer.name} 不是像素层，不能合并。")
        layers.append(layer)
    order = _layer_index_map(session.document)
    layers.sort(key=lambda item: order.get(item.layer_id, 0))
    canvas = np.zeros((session.document.height, session.document.width, 4), dtype=np.uint8)
    image = Image.fromarray(canvas, "RGBA")
    for layer in layers:
        if layer.rgba is None or layer.width <= 0 or layer.height <= 0:
            continue
        tile = Image.fromarray(layer.rgba, "RGBA")
        if layer.opacity < 255:
            alpha = tile.getchannel("A").point(lambda v: int(v * layer.opacity / 255))
            tile.putalpha(alpha)
        image.alpha_composite(tile, (layer.left, layer.top))
    merged = np.array(image)
    built = _tight_layer(result_name, merged, layers[-1])
    if built is None:
        raise ValueError("这些图层合并后没有像素。")
    return {
        "name": result_name,
        "layer_ids": [layer.layer_id for layer in layers],
        "source_names": [layer.name for layer in layers],
        "bbox": [built.left, built.top, built.right, built.bottom],
        "pixel_count": int((built.rgba[:, :, 3] > 0).sum()) if built.rgba is not None else 0,
        "merged_layer": built,
    }


def apply_merge(layer_ids: list[str], name: str, group: str = "") -> dict[str, Any]:
    from .psd_io import _assign_ids, find_layer

    session = current()
    preview = preview_merge(layer_ids, name)
    built: Layer = preview.pop("merged_layer")
    sources = []
    for layer_id in preview["layer_ids"]:
        layer = find_layer(session.document.layers, layer_id)
        if layer is None:
            raise KeyError(f"找不到图层 {layer_id}")
        sources.append(layer)
    parent_list = _find_parent_list(session.document.layers, sources[-1].layer_id)
    if parent_list is None:
        raise RuntimeError("无法定位合并图层所在列表")
    index = next(i for i, item in enumerate(parent_list) if item.layer_id == sources[-1].layer_id)
    insert_at = index + 1
    group_name = (group or "").strip()
    if group_name:
        group_layer = Layer(
            layer_id="",
            name=group_name,
            kind="group",
            visible=True,
            opacity=255,
            blend="pass_through",
            clipping=False,
            left=0,
            top=0,
            right=0,
            bottom=0,
            children=[built],
        )
        parent_list.insert(insert_at, group_layer)
    else:
        parent_list.insert(insert_at, built)
    for source in sources:
        source_parent = _find_parent_list(session.document.layers, source.layer_id)
        if source_parent is not None:
            source_parent[:] = [item for item in source_parent if item.layer_id != source.layer_id]
    _assign_ids(session.document.layers)
    persist()
    preview["new_layer"] = {
        "layer_id": built.layer_id,
        "name": built.name,
        "bbox": [built.left, built.top, built.right, built.bottom],
    }
    preview["removed_source_layers"] = preview["source_names"]
    preview["hidden_source_layers"] = preview["source_names"]
    preview["export_note"] = "线稿填色已合并到部件层。这仍是素材拆分稿，还不是载入用 PSD。"
    return preview


def _tight_layer(name: str, canvas: np.ndarray, template: Layer) -> Layer | None:
    alpha = canvas[:, :, 3]
    ys, xs = np.where(alpha > 0)
    if len(xs) == 0:
        return None
    left, right = int(xs.min()), int(xs.max()) + 1
    top, bottom = int(ys.min()), int(ys.max()) + 1
    crop = canvas[top:bottom, left:right].copy()
    return Layer(
        layer_id="",
        name=name,
        kind="pixel",
        visible=True,
        opacity=template.opacity,
        blend=template.blend if template.blend != "pass_through" else "normal",
        clipping=False,
        left=left,
        top=top,
        right=right,
        bottom=bottom,
        rgba=crop,
    )


def _region_mask(height: int, width: int, part: dict[str, Any]) -> np.ndarray:
    region = np.zeros((height, width), dtype=bool)
    if part["polygon"]:
        image = Image.new("L", (width, height), 0)
        ImageDraw.Draw(image).polygon(part["polygon"], fill=1)
        region = np.array(image, dtype=np.uint8) > 0
    else:
        left, top, right, bottom = part["box"]
        region[top:bottom, left:right] = True
    return region


def _label_components(mask: np.ndarray) -> tuple[np.ndarray, int]:
    height, width = mask.shape
    labels = np.zeros((height, width), dtype=np.int32)
    current = 0
    ys, xs = np.where(mask)
    for y, x in zip(ys.tolist(), xs.tolist()):
        if labels[y, x]:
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


def _dilate(mask: np.ndarray) -> np.ndarray:
    grown = mask.copy()
    grown[1:, :] |= mask[:-1, :]
    grown[:-1, :] |= mask[1:, :]
    grown[:, 1:] |= mask[:, :-1]
    grown[:, :-1] |= mask[:, 1:]
    return grown


def _limit_region(region: np.ndarray, pad: int) -> np.ndarray:
    limit = region.copy()
    for _ in range(max(0, pad)):
        limit = _dilate(limit)
    return limit


def _include_fringe(
    alpha: np.ndarray,
    mask: np.ndarray,
    blocked: np.ndarray | None = None,
    grow_connected: bool = True,
    limit: np.ndarray | None = None,
) -> np.ndarray:
    if not mask.any():
        return mask
    walkable = alpha > 0
    if blocked is not None:
        walkable &= ~blocked
    if limit is not None:
        walkable &= limit
    grown = mask & walkable
    steps = 2 if not grow_connected else GROW_PAD
    for _ in range(steps):
        nxt = _dilate(grown) & walkable
        if int(nxt.sum()) == int(grown.sum()):
            return nxt
        grown = nxt
    return grown


def _part_mask(alpha: np.ndarray, part: dict[str, Any]) -> np.ndarray:
    height, width = alpha.shape
    region = _region_mask(height, width, part)
    opaque = (alpha > 8) & region
    if part["polygon"]:
        return opaque if opaque.any() else ((alpha > 0) & region)
    if not opaque.any():
        return (alpha > 0) & region
    left, top, right, bottom = part["box"]
    crop = opaque[top:bottom, left:right]
    labels, count = _label_components(crop)
    keep = np.zeros_like(crop, dtype=bool)
    for idx in range(1, count + 1):
        ys, xs = np.where(labels == idx)
        if len(xs) == 0:
            continue
        cy = top + int(ys.mean())
        cx = left + int(xs.mean())
        if region[cy, cx]:
            keep[labels == idx] = True
    mask = np.zeros((height, width), dtype=bool)
    mask[top:bottom, left:right] = keep if keep.any() else crop
    return mask


def inspect_layer(layer_id: str) -> dict[str, Any]:
    session = current()
    layer = find_layer(session.document.layers, layer_id)
    if layer is None:
        raise KeyError(f"找不到图层 {layer_id}")
    info = classify_layer(layer, session.document)
    info["layer_id"] = layer.layer_id
    info["layer_name"] = layer.name
    info["kind"] = layer.kind
    return info


def preview_split(layer_id: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
    session = current()
    layer = find_layer(session.document.layers, layer_id)
    if layer is None:
        raise KeyError(f"找不到图层 {layer_id}")
    if layer.kind != "pixel":
        raise ValueError("一次只能拆像素图层，不能直接拆分组")
    if not parts:
        raise ValueError("至少提供一个部件方案")
    canvas = _layer_canvas(session.document, layer)
    claimed = np.zeros(canvas.shape[:2], dtype=bool)
    preview_parts = []
    normalized = [normalize_part(part, session.document.width, session.document.height) for part in parts]
    for part in normalized:
        if not part["polygon"]:
            raise ValueError(f"{part['name']} 必须提供贴着部件的 polygon。只给矩形不能算建模可用拆分。")
    alpha = canvas[:, :, 3]
    source_box = [
        int(layer.left),
        int(layer.top),
        int(layer.right),
        int(layer.bottom),
    ]
    raise_if_violations(
        validate_plan_names(normalized, source_box, session.document.width),
        "拆分方案违反建模红线。",
    )
    masks: list[np.ndarray] = []
    requested_boxes: list[list[int]] = []
    for part in normalized:
        region = _region_mask(alpha.shape[0], alpha.shape[1], part)
        mask = _include_fringe(
            alpha,
            _part_mask(alpha, part),
            claimed,
            grow_connected=not part["polygon"],
            limit=_limit_region(region, GROW_PAD),
        )
        claimed |= mask
        masks.append(mask)
        requested_boxes.append(list(part["box"]))
        preview_parts.append(
            {
                "name": part["name"],
                "group": part["group"],
                "bbox": list(part["box"]),
                "pixel_count": int(mask.sum()),
                "used_polygon": bool(part["polygon"]),
            }
        )
    remain_mask = (alpha > 0) & ~claimed
    remain = int(remain_mask.sum())
    raise_if_violations(
        validate_split_result(
            normalized,
            masks,
            requested_boxes,
            remain_mask,
            alpha,
            session.document.width,
            session.document.height,
        ),
        "拆分结果违反建模红线。",
    )
    return {
        "layer_id": layer.layer_id,
        "layer_name": layer.name,
        "parts": preview_parts,
        "unassigned_pixel_count": remain,
        "gap_hints": gap_hints_from_preview(preview_parts, remain),
    }


def apply_split(layer_id: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
    session = current()
    layer = find_layer(session.document.layers, layer_id)
    if layer is None:
        raise KeyError(f"找不到图层 {layer_id}")
    preview = preview_split(layer_id, parts)
    canvas = _layer_canvas(session.document, layer)
    claimed = np.zeros(canvas.shape[:2], dtype=bool)
    built_parts: list[tuple[dict[str, Any], Layer]] = []
    normalized = [normalize_part(part, session.document.width, session.document.height) for part in parts]
    alpha = canvas[:, :, 3]
    for part in normalized:
        region = _region_mask(alpha.shape[0], alpha.shape[1], part)
        mask = _include_fringe(
            alpha,
            _part_mask(alpha, part),
            claimed,
            grow_connected=not part["polygon"],
            limit=_limit_region(region, GROW_PAD),
        )
        piece = np.zeros_like(canvas)
        piece[mask] = canvas[mask]
        claimed |= mask
        built = _tight_layer(part["name"], piece, layer)
        if built is not None:
            built_parts.append((part, built))
    remain = canvas.copy()
    remain[claimed] = 0
    leftover = _tight_layer("未分配", remain, layer)
    if not built_parts and leftover is None:
        raise ValueError("这些部件方案里没有可拆像素")

    parent_list = _find_parent_list(session.document.layers, layer_id)
    if parent_list is None:
        raise RuntimeError("无法定位图层所在列表")
    index = next(i for i, item in enumerate(parent_list) if item.layer_id == layer_id)
    insert_at = index + 1
    groups: dict[str, Layer] = {}
    new_layers: list[Layer] = []
    for part, built in built_parts:
        group_name = part["group"]
        if group_name:
            group = groups.get(group_name)
            if group is None:
                group = Layer(
                    layer_id="",
                    name=group_name,
                    kind="group",
                    visible=True,
                    opacity=255,
                    blend="pass_through",
                    clipping=False,
                    left=0,
                    top=0,
                    right=0,
                    bottom=0,
                    children=[],
                )
                groups[group_name] = group
                parent_list.insert(insert_at, group)
                insert_at += 1
            group.children.append(built)
        else:
            parent_list.insert(insert_at, built)
            insert_at += 1
        new_layers.append(built)
    if leftover is not None:
        parent_list.insert(insert_at, leftover)
        new_layers.append(leftover)
    parent_list[:] = [item for item in parent_list if item.layer_id != layer_id]

    from .psd_io import _assign_ids

    _assign_ids(session.document.layers)
    persist()
    refreshed = []
    wanted = {item.name for item in new_layers}
    for item in session.document.layers:
        stack = [item]
        while stack:
            cur = stack.pop()
            if cur.name in wanted and cur.kind == "pixel" and cur.visible:
                refreshed.append(
                    {
                        "layer_id": cur.layer_id,
                        "name": cur.name,
                        "bbox": [cur.left, cur.top, cur.right, cur.bottom],
                    }
                )
            stack.extend(cur.children)
    preview["new_layers"] = refreshed
    preview["removed_source_layer"] = layer.name
    preview["hidden_source_layer"] = layer.name
    preview["gap_hints"] = gap_hints(new_layers, session.document)
    preview["export_note"] = "这是素材拆分稿，还不是载入用 PSD。载入前仍需合并线稿上色、清同名层。"
    return preview


def gap_hints_from_preview(parts: list[dict[str, Any]], remain: int) -> list[str]:
    hints = []
    if remain > 0:
        hints.append("还有未分配像素，拆完后会单独放进“未分配”层。")
    names = [str(part.get("name") or "") for part in parts]
    if any("脸" in name or name == "轮廓" for name in names) is False and any("眼" in name for name in names):
        hints.append("方案里有眼睛，但没有完整脸/轮廓。转头时可能缺额头或后脑。")
    return hints


def gap_hints(layers: list[Layer], doc: PsdDocument) -> list[str]:
    hints: list[str] = []
    by_name = {layer.name: layer for layer in layers if layer.kind == "pixel"}
    if "未分配" in by_name:
        hints.append("还有未分配像素，已单独放进“未分配”层。")
    for layer in layers:
        if layer.kind != "pixel" or layer.rgba is None:
            continue
        name = layer.name
        alpha = layer.rgba[:, :, 3] > 8
        if not alpha.any():
            continue
        if name in {"脸", "轮廓"} or name.endswith("脸"):
            top_band = alpha[: max(1, alpha.shape[0] // 4)]
            if top_band.mean() < 0.15:
                hints.append(f"{name} 上沿像素偏少，额头或被头发挡住的区域可能还没补全。")
        if "脖" in name and layer.height < layer.width * 1.3:
            hints.append(f"{name} 偏短，转头时脖子可能断开，官方建议加长到嘴附近。")
        if "后发" in name:
            cy0, cy1 = alpha.shape[0] // 3, (alpha.shape[0] * 2) // 3
            cx0, cx1 = alpha.shape[1] // 3, (alpha.shape[1] * 2) // 3
            center = alpha[cy0:cy1, cx0:cx1]
            if center.size and center.mean() < 0.2:
                hints.append(f"{name} 中间空洞偏大，后脑或发心可能还没补全。")
        if layer.width >= doc.width * 0.95 and layer.height >= doc.height * 0.95:
            hints.append(f"{name} 仍接近整张画布，自动网格可能不好贴合。")
    whites = [layer for name, layer in by_name.items() if "眼白" in name]
    pupils = [layer for name, layer in by_name.items() if "眼珠" in name or "瞳孔" in name]
    if pupils and not whites:
        hints.append("有眼珠但没有眼白。眼珠移动后需要完整眼白，并作为剪贴。")
    for white in whites:
        for pupil in pupils:
            white_area = int((white.rgba[:, :, 3] > 8).sum()) if white.rgba is not None else 0
            pupil_area = int((pupil.rgba[:, :, 3] > 8).sum()) if pupil.rgba is not None else 0
            if pupil_area and white_area < pupil_area:
                hints.append(f"{white.name} 面积小于 {pupil.name}，眼白可能没有补全被挡住的部分。")
    if not hints:
        hints.append("未发现明显缺补。补画仍需人工确认，这一步不会自动画。")
    return hints


def _find_parent_list(layers: list[Layer], layer_id: str) -> list[Layer] | None:
    for item in layers:
        if item.layer_id == layer_id:
            return layers
        if item.children:
            found = _find_parent_list(item.children, layer_id)
            if found is not None:
                return found
    return None


def save_preview_png(image: Image.Image, path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return str(path.resolve())
