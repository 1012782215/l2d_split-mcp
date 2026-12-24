from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from fixture_psd import write_smoke_psd

EXPECTED_TOOLS = [
    "list_materials",
    "open_psd",
    "analyze_profile",
    "list_layers",
    "preview_layer",
    "split_layer",
    "rename_layer",
    "hide_layer",
    "delete_layer",
    "merge_layers",
    "check_split",
    "save_psd",
    "split_knowledge",
    "export_texture",
]


def step(message: str) -> None:
    print(message, flush=True)


def send(proc: subprocess.Popen, payload: dict) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    proc.stdin.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
    proc.stdin.flush()


def recv(proc: subprocess.Popen) -> dict:
    headers = {}
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP 进程已退出")
        if line in (b"\r\n", b"\n"):
            break
        key, value = line.decode("ascii").split(":", 1)
        headers[key.strip().lower()] = value.strip()
    length = int(headers["content-length"])
    body = proc.stdout.read(length)
    return json.loads(body.decode("utf-8"))


def call(proc: subprocess.Popen, msg_id: int, method: str, params: dict | None = None) -> dict:
    payload = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        payload["params"] = params
    send(proc, payload)
    return recv(proc)


def tool(proc: subprocess.Popen, msg_id: int, name: str, arguments: dict | None = None) -> dict:
    step(f"[冒烟] 调用 {name}")
    result = call(proc, msg_id, "tools/call", {"name": name, "arguments": arguments or {}})
    text = result["result"]["content"][0]["text"]
    data = json.loads(text)
    if result["result"].get("isError") or not data.get("ok", True):
        raise RuntimeError(f"{name} 失败：{data}")
    return data


def _find_layer(proc: subprocess.Popen, msg_id: int, predicate) -> dict | None:
    offset = 0
    current_id = msg_id
    while True:
        page = tool(proc, current_id, "list_layers", {"offset": offset, "limit": 100})
        for item in page["layers"]:
            if predicate(item):
                return item
        offset += page["limit"]
        if offset >= page["total"]:
            return None
        current_id += 1


def resolve_smoke_psd(argv: list[str], tmp_dir: Path) -> tuple[Path, bool]:
    candidates = []
    if len(argv) > 1 and argv[1].strip():
        candidates.append(Path(argv[1].strip().strip('"')))
    env_path = os.environ.get("L2D_SMOKE_PSD", "").strip().strip('"')
    if env_path:
        candidates.append(Path(env_path))
    for candidate in candidates:
        resolved = candidate.expanduser()
        if not resolved.is_absolute():
            resolved = (Path.cwd() / resolved).resolve()
        else:
            resolved = resolved.resolve()
        if resolved.is_file() and resolved.suffix.lower() == ".psd":
            return resolved, False
        raise FileNotFoundError(f"找不到冒烟 PSD：{candidate}")
    fixture = write_smoke_psd(tmp_dir / "smoke-fixture.psd")
    return fixture, True


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="l2d-smoke-"))
    source, generated = resolve_smoke_psd(sys.argv, tmp)
    before = (source.stat().st_size, source.stat().st_mtime)
    proc = subprocess.Popen(
        [PYTHON, str(ROOT / "server.py")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=None,
        env={**os.environ, "L2D_WORKSPACE_DIR": str(tmp / "workspace")},
    )
    assert proc.stdin and proc.stdout
    step(f"[冒烟] 使用 {source}" + ("（自动生成）" if generated else ""))
    try:
        init = call(
            proc,
            1,
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "smoke", "version": "0.2"},
            },
        )
        assert init["result"]["serverInfo"]["name"] == "l2d-split-mcp"
        send(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        listed = call(proc, 2, "tools/list")
        names = [item["name"] for item in listed["result"]["tools"]]
        missing = [name for name in EXPECTED_TOOLS if name not in names]
        assert not missing, {"missing": missing, "tools": names}

        knowledge = tool(proc, 3, "split_knowledge", {"action": "list"})
        assert knowledge.get("topics"), knowledge

        materials = tool(proc, 4, "list_materials", {"directory": str(source.parent), "recursive": False})
        assert materials["count"] >= 1, materials

        opened = tool(proc, 5, "open_psd", {"path": str(source), "reset": True})
        assert opened["layer_count"] > 0
        profile = tool(proc, 26, "analyze_profile")
        assert profile.get("profile"), profile
        confirmed = tool(proc, 27, "analyze_profile", {"confirmed": True})
        assert confirmed.get("confirmed") is True
        after = (source.stat().st_size, source.stat().st_mtime)
        assert before == after, "原 PSD 被改动"

        mixed = _find_layer(
            proc,
            6,
            lambda item: item.get("kind") == "pixel" and item.get("visible") and item.get("needs_split"),
        )
        preview_id = mixed["layer_id"] if mixed else _find_layer(
            proc, 16, lambda item: item.get("kind") == "pixel"
        )["layer_id"]
        preview = tool(proc, 20, "preview_layer", {"layer_id": preview_id})
        preview_path = Path(preview["preview_path"])
        assert preview_path.is_file(), preview_path
        assert preview_path.is_absolute()

        if mixed is not None:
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
            plan = tool(proc, 21, "split_layer", {"layer_id": mixed["layer_id"], "parts": parts, "confirmed": False})
            assert plan["confirmed"] is False
            done = tool(proc, 22, "split_layer", {"layer_id": mixed["layer_id"], "parts": parts, "confirmed": True})
            if not done.get("skipped"):
                new_layers = done["result"]["new_layers"]
                assert new_layers, done
                part_layer = next(item for item in new_layers if item["name"] == "前发")
                part_left, part_top, part_right, part_bottom = part_layer["bbox"]
                assert (part_right - part_left) < opened["width"] or (part_bottom - part_top) < opened["height"]

        checked = tool(proc, 25, "check_split")
        assert "modeling_ready" in checked
        assert "paint_gap_checklist" in checked
        saved = tool(proc, 23, "save_psd", {"path": str(tmp / "smoke-split.psd")})
        assert Path(saved["saved_path"]).is_file()
        assert Path(saved["saved_path"]).is_absolute()
        atlas = tool(proc, 24, "export_texture", {"size": 1024, "path": str(tmp / "smoke-atlas")})
        atlas_path = Path(atlas["texture_00"])
        assert atlas_path.is_file(), atlas_path
        assert atlas_path.is_absolute()
        assert atlas_path.name == "texture_00.png"
        print(
            json.dumps(
                {
                    "ok": True,
                    "generated_fixture": generated,
                    "source": str(source),
                    "tools": names,
                    "saved": saved["saved_path"],
                    "texture_00": atlas["texture_00"],
                },
                ensure_ascii=False,
            )
        )
    finally:
        proc.kill()


if __name__ == "__main__":
    main()
