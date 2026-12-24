from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

import httpx

from .paths import CONFIG_PATH


def load_config() -> dict[str, Any]:
    data: dict[str, Any] = {}
    if CONFIG_PATH.is_file():
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    vision = dict(data.get("vision") or {})
    vision["base_url"] = os.environ.get("L2D_VISION_BASE_URL", vision.get("base_url", "")).rstrip("/")
    vision["api_key"] = os.environ.get("L2D_VISION_API_KEY", vision.get("api_key", ""))
    vision["model"] = os.environ.get("L2D_VISION_MODEL", vision.get("model", ""))
    return vision


def vision_ready() -> bool:
    cfg = load_config()
    return bool(cfg.get("base_url") and cfg.get("api_key") and cfg.get("model"))


def propose_parts(preview_path: str, layer_name: str, role: str = "mixed") -> list[dict[str, Any]]:
    cfg = load_config()
    if not vision_ready():
        raise RuntimeError("未配置视觉模型。请在 split_layer 里直接传入 parts，或填写 config.json / 环境变量。")
    image_b64 = base64.b64encode(Path(preview_path).read_bytes()).decode("ascii")
    prompt = (
        "这是 Live2D 建模前的单层预览。拆分是为了让建模能单独驱动可动部件。\n"
        "如果这一层已经是单一部件（例如完整的脸、一只眼白、一片刘海），返回空数组 []。\n"
        "如果一层里混了多个可动部件，返回 JSON 数组。每项必须包含：\n"
        "name: 部件名，优先用 脸、脖子、眼白L、眼白R、眼珠L、眼珠R、上眼睑L、上眼睑R、眉毛L、眉毛R、上唇、下唇、口腔、前中、前L、前R、后发、手L、手R；\n"
        "group: 可选分组，如 前发、五官、后发、身体；\n"
        "bbox: [left, top, right, bottom]，像素坐标，原点在左上；\n"
        "polygon: 必填，贴着该部件轮廓的点 [[x,y], ...]。\n"
        "左右对称部件必须成对拆开，禁止输出 眼L、眼R、眼睛 这种整眼名。"
        "眼睛每侧至少给出上眼睑或睫毛、眼珠、眼白。不要只给矩形切块，不要输出其他文字。\n"
        f"图层名：{layer_name}\n"
        f"当前粗分类：{role}"
    )
    url = cfg["base_url"] + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
                ],
            }
        ],
        "temperature": 0,
    }
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
    with httpx.Client(timeout=120) as client:
        response = client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
    text = data["choices"][0]["message"]["content"]
    start = text.find("[")
    end = text.rfind("]")
    if start < 0 or end < 0:
        raise RuntimeError("视觉模型没有返回部件方案 JSON")
    parts = json.loads(text[start : end + 1])
    if not isinstance(parts, list):
        raise RuntimeError("视觉模型返回的不是数组")
    return parts
