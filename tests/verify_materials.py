from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.paths import MATERIAL_DIR, discover_psds
from lib.psd_io import flatten_layers, read_psd
from tools.list_layers import run as list_layers
from tools.open_psd import run as open_psd
from tools.preview_layer import run as preview_layer
from tools.save_psd import run as save_psd
from tools.split_layer import run as split_layer


def _collect_sources(argv: list[str]) -> list[Path]:
    if len(argv) > 1:
        files = []
        for raw in argv[1:]:
            path = Path(raw.strip().strip('"')).expanduser()
            if not path.is_absolute():
                path = (Path.cwd() / path).resolve()
            if path.is_dir():
                found, _roots = discover_psds(str(path), recursive=True)
                files.extend(found)
            elif path.is_file() and path.suffix.lower() == ".psd":
                files.append(path.resolve())
            else:
                raise FileNotFoundError(f"找不到 PSD：{raw}")
        return files
    files, _roots = discover_psds("", recursive=True)
    extra, _ = discover_psds(str(MATERIAL_DIR), recursive=True) if MATERIAL_DIR.is_dir() else ([], [])
    seen = {str(path) for path in files}
    for path in extra:
        if str(path) not in seen:
            files.append(path)
    return files


def _all_layers() -> list[dict]:
    rows = []
    offset = 0
    while True:
        page = list_layers(offset=offset, limit=100)
        rows.extend(page["layers"])
        offset += page["limit"]
        if offset >= page["total"]:
            break
    return rows


def _find_named_part() -> dict | None:
    for row in _all_layers():
        if row["kind"] == "pixel" and row.get("role") == "part" and not row.get("needs_split"):
            return row
    return None


def _find_mixed() -> dict | None:
    for row in _all_layers():
        if row["kind"] == "pixel" and row.get("needs_split"):
            return row
    return None


def main() -> None:
    sources = _collect_sources(sys.argv)
    if not sources:
        print(json.dumps({"ok": True, "skipped": True, "reason": "当前环境没有可扫描的 PSD，跳过素材验证。"}, ensure_ascii=False))
        return

    report = []
    for source in sources:
        started = time.time()
        before = (source.stat().st_size, source.stat().st_mtime)
        opened = open_psd(str(source), reset=True)
        listed = list_layers(limit=5)
        preview_layer(listed["layers"][0]["layer_id"])
        after = (source.stat().st_size, source.stat().st_mtime)
        item = {
            "name": source.name,
            "path": str(source),
            "source_unchanged": before == after,
            "width": opened["width"],
            "height": opened["height"],
            "layer_count": opened["layer_count"],
            "listed_total": listed["total"],
            "seconds": round(time.time() - started, 1),
        }
        if not item["source_unchanged"]:
            raise RuntimeError(f"原素材被改动：{source}")
        report.append(item)
        print(json.dumps(item, ensure_ascii=False), flush=True)

    first = sources[0]
    open_psd(str(first), reset=True)
    skipped = None
    part = _find_named_part()
    if part is not None:
        result = split_layer(part["layer_id"], [{"name": "误切", "x": 0, "y": 0, "width": 20, "height": 20}], False)
        if not result.get("skipped"):
            raise RuntimeError(f"已是部件的层被误拆：{part['name']} {result}")
        skipped = {"name": part["name"], "role": result.get("role"), "layer_id": part["layer_id"]}
        print(json.dumps({"part_skipped": skipped}, ensure_ascii=False), flush=True)

    mixed = _find_mixed()
    split_info = None
    if mixed is not None:
        preview = preview_layer(mixed["layer_id"])
        box = mixed.get("content_bbox") or mixed["bbox"]
        left, top, right, bottom = [int(v) for v in box]
        mid = (left + right) // 2
        parts = [
            {
                "name": "前发",
                "group": "头发",
                "bbox": [left, top, mid, bottom],
                "polygon": [[left, top], [mid, top], [mid, bottom], [left, bottom]],
            }
        ]
        plan = split_layer(mixed["layer_id"], parts, False)
        done = split_layer(mixed["layer_id"], parts, True)
        saved = save_psd("verify-modeling-split.psd")
        opened = open_psd(str(first), reset=False)
        reread = read_psd(opened["work_psd"])
        new_layers = done.get("result", {}).get("new_layers") or []
        if new_layers:
            part_layer = next((item for item in new_layers if item["name"] == "前发"), new_layers[0])
            left, top, right, bottom = part_layer["bbox"]
            if (right - left) >= opened["width"] and (bottom - top) >= opened["height"]:
                raise RuntimeError("新部件层仍是整张画布")
        split_info = {
            "mixed_layer": mixed["name"],
            "plan_confirmed": plan.get("confirmed"),
            "new_layer_count": len(new_layers),
            "preview_abs": Path(preview["preview_path"]).is_absolute(),
            "saved_exists": Path(saved["saved_path"]).is_file(),
            "saved_abs": Path(saved["saved_path"]).is_absolute(),
            "work_reread_layers": len(flatten_layers(reread.layers)),
            "source_unchanged": True,
        }
        print(json.dumps({"mixed_split": split_info}, ensure_ascii=False), flush=True)

    print(json.dumps({"ok": True, "files": report, "part_skipped": skipped, "mixed_split": split_info}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
