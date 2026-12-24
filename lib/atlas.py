from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .progress import log
from .psd_io import Layer, PsdDocument, flatten_layers

ALLOWED_SIZES = (1024, 2048, 4096, 8192)
DEFAULT_SIZE = 8192
PAD = 2


def _tight_rgba(layer: Layer) -> np.ndarray | None:
    if layer.rgba is None or layer.width <= 0 or layer.height <= 0:
        return None
    alpha = layer.rgba[:, :, 3]
    ys, xs = np.where(alpha > 0)
    if len(xs) == 0:
        return None
    return layer.rgba[int(ys.min()) : int(ys.max()) + 1, int(xs.min()) : int(xs.max()) + 1].copy()


def collect_parts(doc: PsdDocument, include_hidden: bool = False) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for layer in flatten_layers(doc.layers):
        if layer.kind != "pixel" or layer.name == "背景":
            continue
        if not include_hidden and not layer.visible:
            continue
        crop = _tight_rgba(layer)
        if crop is None:
            continue
        parts.append(
            {
                "layer_id": layer.layer_id,
                "name": layer.name,
                "visible": layer.visible,
                "width": int(crop.shape[1]),
                "height": int(crop.shape[0]),
                "rgba": crop,
            }
        )
    parts.sort(key=lambda item: (-item["height"], -item["width"], item["name"], item["layer_id"]))
    return parts


def pack_atlas(
    doc: PsdDocument,
    out_dir: Path,
    size: int = DEFAULT_SIZE,
    include_hidden: bool = False,
) -> dict[str, Any]:
    if size not in ALLOWED_SIZES:
        raise ValueError("图集边长只能是 1024、2048、4096 或 8192")
    log(f"[图集] 收集部件，边长 {size}")
    parts = collect_parts(doc, include_hidden=include_hidden)
    if not parts:
        raise ValueError("当前没有可导出的部件层")
    log(f"[图集] 共 {len(parts)} 个部件，开始排版")

    out_dir.mkdir(parents=True, exist_ok=True)
    sheets: list[dict[str, Any]] = []
    canvas = np.zeros((size, size, 4), dtype=np.uint8)
    x = PAD
    y = PAD
    row_h = 0
    sheet_index = 0
    placed: list[dict[str, Any]] = []

    def flush() -> None:
        nonlocal canvas, sheet_index, placed
        name = f"texture_{sheet_index:02d}.png"
        path = out_dir / name
        log(f"[图集] 写入 {name}，本张 {len(placed)} 个部件")
        Image.fromarray(canvas, "RGBA").save(path)
        sheets.append(
            {
                "name": name,
                "path": str(path.resolve()),
                "size": size,
                "part_count": len(placed),
                "parts": placed,
            }
        )
        canvas = np.zeros((size, size, 4), dtype=np.uint8)
        sheet_index += 1
        placed = []

    for part in parts:
        w = part["width"]
        h = part["height"]
        if w + PAD * 2 > size or h + PAD * 2 > size:
            raise ValueError(f"{part['name']} 尺寸 {w}x{h} 超过图集边长 {size}")
        if x + w + PAD > size:
            x = PAD
            y += row_h + PAD
            row_h = 0
        if y + h + PAD > size:
            flush()
            x = PAD
            y = PAD
            row_h = 0
        canvas[y : y + h, x : x + w] = part["rgba"]
        placed.append(
            {
                "layer_id": part["layer_id"],
                "name": part["name"],
                "x": x,
                "y": y,
                "width": w,
                "height": h,
            }
        )
        x += w + PAD
        row_h = max(row_h, h)

    if placed:
        flush()

    return {
        "atlas_size": size,
        "sheet_count": len(sheets),
        "part_count": sum(item["part_count"] for item in sheets),
        "include_hidden": include_hidden,
        "texture_00": sheets[0]["path"],
        "sheets": sheets,
    }
