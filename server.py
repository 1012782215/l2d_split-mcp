"""Standard MCP stdio server for one-layer Live2D splitting.

Host tools do the reasoning. This process only executes tools.
Never write to stdout except MCP frames.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.progress import log
from tools import (
    analyze_profile,
    check_split,
    export_texture,
    list_layers,
    list_materials,
    delete_layer,
    hide_layer,
    merge_layers,
    open_psd,
    preview_layer,
    rename_layer,
    analyze_profile,
    save_psd,
    split_knowledge,
    split_layer,
)

SERVER_NAME = "l2d-split-mcp"
SERVER_VERSION = "0.7.9"

SERVER_INSTRUCTIONS = (
    "面向 Live2D Cubism 建模前拆分的独立 MCP，与 Live2D Inc. 无官方关系。"
    "只处理用户有权使用的 PSD。一次只拆一层，拆成建模能单独驱动的部件。"
    "用户给出 PSD 路径后直接 open_psd。需要找文件时再用 list_materials。"
    "流程：open_psd → analyze_profile 给人设确认 → list_layers → preview_layer → "
    "split_layer(confirmed=false) 预览 → 用户确认后再 split_layer(confirmed=true) → "
    "未命名但已是单一部件的层用 rename_layer 改名；空层用 hide_layer；有像素的备份层和残留层用 delete_layer。"
    "线稿/阴影用 merge_layers 合并回对应部件 → check_split → save_psd → export_texture。"
    "原素材只读。open_psd 默认接着工作副本；要从原图重来时传 reset=true。"
    "拆分方案必须带 polygon。违反建模红线的方案会被直接拒绝。"
    "未命名层、试拆名、只拆出眼L/眼R、把衣服轮廓单独拆成可动层，都会被拒绝或判失败。"
    "左右必须成对且尺寸接近。人设分析后，只有人形才要求眼睛每侧至少睫毛/上眼睑、眼珠、眼白。"
    "动物、龙、吉祥物不要套人类头发和人耳规则。半身图不要求腿。"
    "衣服、头发、脸的轮廓线必须跟着对应部件走。配饰可以单独拆。"
    "已是单一部件的层会跳过。缺补只提示，不自动画。"
    "modeling_ready 不能只看名字。眼白必须是完整眼白，眼珠不能带走睫毛或两侧眼白，上眼睑不能带着眼珠或眼白，脸上不能留五官线或耳朵填色，耳朵不能吞脸、带脸颊填色或留灰残片、头发残片，前发不能吞侧发，侧发不能平切，手不能带着头发或衣服，衬衫不能带手、外套或脖子，外套不能带衬衫，项链不能带皮肤，脖子不能断开或留项链轮廓，隐藏残留层必须删除。"
    "modeling_ready 为 false 时，save_psd 和 export_texture 的结果都不能当作建模可用成品。"
    "modeling_ready 为 true 也只表示拆层红线通过，不表示遮挡已补完。check_split 会返回 paint_gap_checklist（含补画说明与 prompt_zh/prompt_en），未补画就大动作必露洞。"
    "本 MCP 不自动补画；用户应在 PS/CSP 手改，或用其他图像 MCP 按清单提示词生成透明底补丁贴回部件层。"
    "导出的是素材拆分稿和查看用图集，还不是 Live2D Cubism 载入用 PSD。"
    "版权与商标说明见 NOTICE.md。"
    "拆分标准与用户操作说明已内置在 docs/；不确定时调用 split_knowledge（list/read/search）。"
)

TOOLS: dict[str, dict[str, Any]] = {
    "list_materials": {
        "description": "查找可打开的 PSD。可传入任意目录；不传则搜索当前目录和项目目录。用户已给出路径时不必先调用。",
        "schema": {
            "type": "object",
            "properties": {
                "directory": {"type": "string", "description": "可选。要搜索的目录或单个 PSD 路径。"},
                "recursive": {"type": "boolean", "description": "是否递归搜索子目录。默认 true。"},
            },
            "additionalProperties": False,
        },
        "handler": lambda args: list_materials.run(
            str(args.get("directory", "") or ""),
            bool(args.get("recursive", True)),
        ),
    },
    "open_psd": {
        "description": "打开任意可读取的 PSD。默认接着上次工作副本；reset=true 时从原文件重新复制。原文件只读。",
        "schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "PSD 绝对路径，或当前能解析到的相对路径。"},
                "reset": {"type": "boolean", "description": "true 时丢弃工作副本，从原文件重新打开。默认 false。"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "handler": lambda args: open_psd.run(args.get("path", ""), bool(args.get("reset", False))),
    },
    "list_layers": {
        "description": "分页列出当前 PSD 的图层壳和建模分类，不返回像素。needs_split=true 必须继续拆；needs_merge=true 表示绘画碎层，导入前要合并。",
        "schema": {
            "type": "object",
            "properties": {
                "offset": {"type": "integer", "description": "起始下标，默认 0。"},
                "limit": {"type": "integer", "description": "返回条数，默认 50，最大 100。"},
                "keyword": {"type": "string", "description": "按图层名或 layer_id 过滤。"},
            },
            "additionalProperties": False,
        },
        "handler": lambda args: list_layers.run(
            int(args.get("offset", 0) or 0),
            int(args.get("limit", 50) or 50),
            str(args.get("keyword", "") or ""),
        ),
    },
    "preview_layer": {
        "description": "把指定图层导出成预览 PNG，并返回绝对路径、分类和是否需要拆分。",
        "schema": {
            "type": "object",
            "properties": {"layer_id": {"type": "string", "description": "list_layers 返回的 layer_id。"}},
            "required": ["layer_id"],
            "additionalProperties": False,
        },
        "handler": lambda args: preview_layer.run(str(args.get("layer_id", ""))),
    },
    "split_layer": {
        "description": "一次只拆一层。已是单一部件则跳过。方案必须带 polygon，且要通过建模红线；确认后再切开。",
        "schema": {
            "type": "object",
            "properties": {
                "layer_id": {"type": "string", "description": "要拆的像素图层 id。"},
                "parts": {
                    "description": "部件方案数组，或该数组的 JSON 字符串。每项含 name、polygon，以及 bbox 或 x,y,width,height；可选 group。禁止眼L/眼R 这类整眼名。",
                },
                "confirmed": {
                    "type": "boolean",
                    "description": "false 只预览；true 才写回工作副本。必须由用户确认。",
                },
            },
            "required": ["layer_id"],
            "additionalProperties": False,
        },
        "handler": lambda args: split_layer.run(
            str(args.get("layer_id", "")),
            args.get("parts"),
            bool(args.get("confirmed", False)),
        ),
    },
    "rename_layer": {
        "description": "把未命名但已经是单一部件的层改成建模部件名。confirmed=false 只预览。",
        "schema": {
            "type": "object",
            "properties": {
                "layer_id": {"type": "string", "description": "要改名的图层 id。"},
                "name": {"type": "string", "description": "建模部件名，例如 呆毛、唇钉、链。"},
                "confirmed": {"type": "boolean", "description": "false 只预览；true 才写回工作副本。"},
            },
            "required": ["layer_id", "name"],
            "additionalProperties": False,
        },
        "handler": lambda args: rename_layer.run(
            str(args.get("layer_id", "")),
            str(args.get("name", "") or ""),
            bool(args.get("confirmed", False)),
        ),
    },
    "hide_layer": {
        "description": "隐藏空层。有像素的备份层和残留层请用 delete_layer，因为 Cubism 会导入隐藏层。confirmed=false 只预览。",
        "schema": {
            "type": "object",
            "properties": {
                "layer_id": {"type": "string", "description": "要隐藏的图层 id。"},
                "confirmed": {"type": "boolean", "description": "false 只预览；true 才写回工作副本。"},
            },
            "required": ["layer_id"],
            "additionalProperties": False,
        },
        "handler": lambda args: hide_layer.run(
            str(args.get("layer_id", "")),
            bool(args.get("confirmed", False)),
        ),
    },
    "delete_layer": {
        "description": "删除备份层、重复层或残留层。Cubism 会导入隐藏层，所以有像素的残留层不能只隐藏。confirmed=false 只预览。",
        "schema": {
            "type": "object",
            "properties": {
                "layer_id": {"type": "string", "description": "要删除的图层 id。"},
                "confirmed": {"type": "boolean", "description": "false 只预览；true 才写回工作副本。"},
            },
            "required": ["layer_id"],
            "additionalProperties": False,
        },
        "handler": lambda args: delete_layer.run(
            str(args.get("layer_id", "")),
            bool(args.get("confirmed", False)),
        ),
    },
    "merge_layers": {
        "description": "把同一部件的线稿、填色、阴影合并成一层。轮廓线必须跟着对应部件走，不能单独留下。confirmed=false 只预览。",
        "schema": {
            "type": "object",
            "properties": {
                "layer_ids": {
                    "description": "要合并的图层 id 数组，或逗号分隔字符串。至少两个。",
                },
                "name": {"type": "string", "description": "合并后的建模部件名，例如 外套L、前发。不要用 外套线 这类线稿名。"},
                "group": {"type": "string", "description": "可选分组名。"},
                "confirmed": {"type": "boolean", "description": "false 只预览；true 才写回工作副本。必须由用户确认。"},
            },
            "required": ["layer_ids", "name"],
            "additionalProperties": False,
        },
        "handler": lambda args: merge_layers.run(
            args.get("layer_ids"),
            str(args.get("name", "") or ""),
            str(args.get("group", "") or ""),
            bool(args.get("confirmed", False)),
        ),
    },
    "analyze_profile": {
        "description": "根据当前 PSD 图层和内置拆分知识分析人设：画幅、体型、分层状态，以及将启用/跳过的校验。先把结果给用户看；确认后传 confirmed=true。判断错了可改 framing/body 或 disable_checks。",
        "schema": {
            "type": "object",
            "properties": {
                "confirmed": {"type": "boolean", "description": "true 时保存用户确认后的人设，后续检查都用这套配置。"},
                "framing": {"type": "string", "description": "可选覆盖：bust / full / portrait / unknown。"},
                "body": {"type": "string", "description": "可选覆盖：humanoid / sd / chibi / animal / creature / mascot / unknown。"},
                "enable_checks": {"type": "array", "items": {"type": "string"}, "description": "额外启用的校验名。"},
                "disable_checks": {"type": "array", "items": {"type": "string"}, "description": "要跳过的校验名，不能跳过 universal。"},
            },
            "additionalProperties": False,
        },
        "handler": lambda args: analyze_profile.run(
            bool(args.get("confirmed", False)),
            str(args.get("framing", "") or ""),
            str(args.get("body", "") or ""),
            args.get("enable_checks") or [],
            args.get("disable_checks") or [],
        ),
    },
    "check_split": {
        "description": "按当前人设启用对应建模红线。返回 modeling_ready、profile、enabled_checks、skipped_checks、violations、paint_gap_checklist。未确认人设时仍会按自动分析检查，但应先让用户确认。",
        "schema": {
            "type": "object",
            "properties": {
                "confirmed": {"type": "boolean", "description": "true 时同时确认当前人设。"},
                "framing": {"type": "string", "description": "可选覆盖画幅。"},
                "body": {"type": "string", "description": "可选覆盖体型。"},
                "enable_checks": {"type": "array", "items": {"type": "string"}},
                "disable_checks": {"type": "array", "items": {"type": "string"}},
            },
            "additionalProperties": False,
        },
        "handler": lambda args: check_split.run(
            bool(args.get("confirmed", False)),
            str(args.get("framing", "") or ""),
            str(args.get("body", "") or ""),
            args.get("enable_checks") or [],
            args.get("disable_checks") or [],
        ),
    },
    "save_psd": {
        "description": "保存当前工作副本，并附带建模红线检查结果。未通过时仍保存，但不能当作建模可用成品。",
        "schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "可选导出路径。"}},
            "additionalProperties": False,
        },
        "handler": lambda args: save_psd.run(str(args.get("path", "") or "")),
    },
    "split_knowledge": {
        "description": "读取内置拆分知识库 docs/。action=list 列 topic；read+topic 读全文；search+query 搜关键词。",
        "schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "list（默认）| read | search",
                },
                "topic": {
                    "type": "string",
                    "description": "read 时的条目 id，例如 user-guide、art-split、official-import。",
                },
                "query": {"type": "string", "description": "search 时的关键词。"},
                "limit": {"type": "integer", "description": "search 最多返回条数，默认 8。"},
            },
            "additionalProperties": False,
        },
        "handler": lambda args: split_knowledge.run(
            str(args.get("action", "list") or "list"),
            str(args.get("topic", "") or ""),
            str(args.get("query", "") or ""),
            int(args.get("limit", 8) or 8),
        ),
    },
    "export_texture": {
        "description": "把当前拆分结果的可见部件紧裁后排进 texture_00.png 图集，返回绝对路径，并附带建模红线检查结果。",
        "schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "可选导出目录或 PNG 路径。默认写到 workspace/exports/会话名/。"},
                "size": {"type": "integer", "description": "图集边长，默认 8192。可选 1024、2048、4096、8192。"},
                "include_hidden": {"type": "boolean", "description": "是否包含隐藏层。默认 false。"},
            },
            "additionalProperties": False,
        },
        "handler": lambda args: export_texture.run(
            str(args.get("path", "") or ""),
            int(args.get("size", 8192) or 8192),
            bool(args.get("include_hidden", False)),
        ),
    },
}


def _read_message() -> dict[str, Any] | None:
    header = sys.stdin.buffer.readline()
    if not header:
        return None
    if header.lower().startswith(b"content-length:"):
        length = int(header.split(b":", 1)[1].strip())
        while True:
            line = sys.stdin.buffer.readline()
            if line in (b"\r\n", b"\n", b""):
                break
        body = sys.stdin.buffer.read(length)
        return json.loads(body.decode("utf-8"))
    line = header.decode("utf-8").strip()
    if not line:
        return _read_message()
    return json.loads(line)


def _write_message(payload: dict[str, Any]) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
    sys.stdout.buffer.flush()


def _result(msg_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _tool_list() -> list[dict[str, Any]]:
    tools = []
    for name, spec in TOOLS.items():
        tools.append(
            {
                "name": name,
                "description": spec["description"],
                "inputSchema": spec["schema"],
            }
        )
    return tools


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    spec = TOOLS.get(name)
    if spec is None:
        raise KeyError(f"未知工具：{name}")
    handler: Callable = spec["handler"]
    log(f"[工具] {name} 开始")
    data = handler(arguments or {})
    log(f"[工具] {name} 完成")
    text = json.dumps(data, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "structuredContent": data, "isError": False}


def handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    msg_id = message.get("id")
    if method == "initialize":
        return _result(
            msg_id,
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": SERVER_INSTRUCTIONS,
            },
        )
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return _result(msg_id, {})
    if method == "tools/list":
        return _result(msg_id, {"tools": _tool_list()})
    if method == "tools/call":
        params = message.get("params") or {}
        try:
            result = _call_tool(params.get("name", ""), params.get("arguments") or {})
            return _result(msg_id, result)
        except Exception as exc:
            err = {
                "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)}],
                "isError": True,
            }
            return _result(msg_id, err)
    if msg_id is None:
        return None
    return _error(msg_id, -32601, f"Method not found: {method}")


def main() -> None:
    while True:
        try:
            message = _read_message()
        except Exception:
            traceback.print_exc(file=sys.stderr)
            break
        if message is None:
            break
        try:
            response = handle(message)
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            response = _error(message.get("id"), -32603, str(exc))
        if response is not None:
            _write_message(response)


if __name__ == "__main__":
    main()
