from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.classify import classify_layer
from lib.psd_io import Layer, PsdDocument
from lib.rules import check_document, validate_plan_names, validate_split_result
from lib.split_ops import preview_merge, preview_split, tighten_document
from lib.session import Session
import lib.session as session_mod


def _layer(name: str, rgba: np.ndarray, left: int = 0, top: int = 0) -> Layer:
    height, width = rgba.shape[:2]
    return Layer(
        layer_id="L1",
        name=name,
        kind="pixel",
        visible=True,
        opacity=255,
        blend="normal",
        clipping=False,
        left=left,
        top=top,
        right=left + width,
        bottom=top + height,
        rgba=rgba,
    )


def _doc(layer: Layer, width: int = 200, height: int = 120) -> PsdDocument:
    canvas = np.zeros((height, width, 4), dtype=np.uint8)
    y2 = min(height, layer.bottom)
    x2 = min(width, layer.right)
    canvas[layer.top:y2, layer.left:x2] = layer.rgba[: y2 - layer.top, : x2 - layer.left]
    full = _layer("canvas", canvas)
    full.layer_id = layer.layer_id
    full.name = layer.name
    return PsdDocument(width=width, height=height, channels=4, layers=[full])


def test_incomplete_eye_needs_split() -> None:
    rgba = np.zeros((40, 40, 4), dtype=np.uint8)
    rgba[10:30, 10:30] = (255, 255, 255, 255)
    layer = _layer("眼L", rgba, 20, 20)
    doc = _doc(layer)
    info = classify_layer(doc.layers[0], doc)
    assert info["needs_split"] is True, info


def test_fenmao_like_eye_white_skips() -> None:
    rgba = np.zeros((20, 30, 4), dtype=np.uint8)
    rgba[:, :] = (255, 255, 255, 255)
    layer = _layer("眼白", rgba, 20, 40)
    doc = _doc(layer)
    info = classify_layer(doc.layers[0], doc)
    assert info["needs_split"] is False, info


def test_reject_bare_eye_plan() -> None:
    violations = validate_plan_names(
        [{"name": "眼L"}, {"name": "眼R"}],
        [0, 0, 200, 120],
        200,
    )
    assert any(item["id"] == "R3" for item in violations), violations


def test_reject_asymmetric_pair() -> None:
    left = np.zeros((120, 200), dtype=bool)
    right = np.zeros((120, 200), dtype=bool)
    left[20:80, 20:90] = True
    right[40:60, 130:150] = True
    remain = np.zeros((120, 200), dtype=bool)
    alpha = np.zeros((120, 200), dtype=np.uint8)
    alpha[left | right] = 255
    violations = validate_split_result(
        [{"name": "耳L"}, {"name": "耳R"}],
        [left, right],
        [[20, 20, 90, 80], [130, 40, 150, 60]],
        remain,
        alpha,
        200,
        120,
    )
    assert any(item["id"] == "R2" for item in violations), violations


def test_preview_requires_polygon_and_blocks_swallow() -> None:
    canvas = np.zeros((120, 200, 4), dtype=np.uint8)
    canvas[50:55, 10:190] = (255, 0, 0, 255)
    canvas[40:70, 40:70] = (0, 0, 255, 255)
    canvas[40:70, 130:160] = (0, 0, 255, 255)
    layer = _layer("面线", canvas)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    session_mod._CURRENT = Session("test", "test.psd", "test.psd", doc, False)
    try:
        preview_split(
            "L1",
            [{"name": "眼白L", "bbox": [40, 40, 70, 70]}, {"name": "眼白R", "bbox": [130, 40, 160, 70]}],
        )
        raise AssertionError("缺少 polygon 时应拒绝")
    except ValueError as exc:
        assert "polygon" in str(exc)

    plan = preview_split(
        "L1",
        [
            {
                "name": "眼白L",
                "bbox": [40, 40, 70, 70],
                "polygon": [[40, 40], [70, 40], [70, 70], [40, 70]],
            },
            {
                "name": "眼白R",
                "bbox": [130, 40, 160, 70],
                "polygon": [[130, 40], [160, 40], [160, 70], [130, 70]],
            },
        ],
    )
    left = next(item for item in plan["parts"] if item["name"] == "眼白L")
    right = next(item for item in plan["parts"] if item["name"] == "眼白R")
    assert left["pixel_count"] < 2000, left
    assert right["pixel_count"] < 2000, right


def test_unnamed_full_canvas_is_hard_fail() -> None:
    rgba = np.zeros((120, 200, 4), dtype=np.uint8)
    rgba[20:80, 30:90] = (255, 0, 0, 255)
    layer = _layer("图层12", rgba)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    info = classify_layer(doc.layers[0], doc)
    assert info["needs_split"] is True, info
    report = check_document(doc)
    assert report["modeling_ready"] is False
    assert report["unnamed_layers"], report
    assert any(item["id"] == "R1" for item in report["violations"]), report["violations"]


def test_reject_placeholder_and_outline_names() -> None:
    placeholder = validate_plan_names([{"name": "试拆块"}], [0, 0, 200, 120], 200)
    outline = validate_plan_names([{"name": "外套线"}], [0, 0, 200, 120], 200)
    assert any(item["id"] == "R1" for item in placeholder), placeholder
    assert any(item["id"] == "R6" for item in outline), outline


def test_tighten_and_merge_preview() -> None:
    fill = np.zeros((120, 200, 4), dtype=np.uint8)
    line = np.zeros((120, 200, 4), dtype=np.uint8)
    fill[40:80, 40:90] = (200, 40, 40, 255)
    line[38:42, 40:90] = (20, 20, 20, 255)
    fill_layer = _layer("外套", fill)
    line_layer = _layer("外套线", line)
    line_layer.layer_id = "L2"
    doc = PsdDocument(width=200, height=120, channels=4, layers=[fill_layer, line_layer])
    session_mod._CURRENT = Session("test-merge", "test.psd", "test.psd", doc, False)
    changed = tighten_document(doc)
    assert changed == 2, changed
    assert doc.layers[0].width < 200
    plan = preview_merge(["L1", "L2"], "外套")
    assert plan["name"] == "外套"
    assert plan["pixel_count"] > 0
    report = check_document(doc)
    assert any(item["id"] == "R6" for item in report["violations"]), report["violations"]


def test_full_eye_named_white_fails() -> None:
    rgba = np.zeros((40, 50, 4), dtype=np.uint8)
    rgba[8:32, 6:44] = (250, 250, 250, 255)
    rgba[8:16, 6:44] = (20, 16, 16, 255)
    rgba[16:28, 18:34] = (40, 40, 48, 255)
    left = _layer("眼白L", rgba, 20, 30)
    right = _layer("眼白R", rgba.copy(), 120, 30)
    right.layer_id = "L2"
    doc = PsdDocument(width=200, height=120, channels=4, layers=[left, right])
    report = check_document(doc)
    assert report["modeling_ready"] is False
    assert any("眼白" in item["message"] and item["id"] == "R3" for item in report["violations"]), report["violations"]
    info = classify_layer(left, doc)
    assert info["needs_split"] is True, info


def test_hidden_leftover_fails() -> None:
    visible = np.zeros((20, 30, 4), dtype=np.uint8)
    visible[:, :] = (255, 255, 255, 255)
    hidden = np.zeros((20, 30, 4), dtype=np.uint8)
    hidden[:, :] = (200, 40, 40, 255)
    keep = _layer("眼白L", visible, 20, 40)
    leftover = _layer("图层12", hidden, 20, 40)
    leftover.layer_id = "L2"
    leftover.visible = False
    doc = PsdDocument(width=200, height=120, channels=4, layers=[keep, leftover])
    report = check_document(doc)
    assert report["modeling_ready"] is False
    assert report["hidden_layers"], report
    assert any(item["id"] == "R9" and "隐藏层" in item["message"] for item in report["violations"]), report["violations"]


def test_face_covering_eyes_fails() -> None:
    eye = np.zeros((16, 24, 4), dtype=np.uint8)
    eye[:, :] = (255, 255, 255, 255)
    face = np.zeros((80, 90, 4), dtype=np.uint8)
    face[:, :] = (255, 220, 200, 255)
    layers = [
        _layer("眼白L", eye, 40, 40),
        _layer("眼白R", eye.copy(), 120, 40),
        _layer("脸", face, 50, 20),
    ]
    layers[1].layer_id = "L2"
    layers[2].layer_id = "L3"
    doc = PsdDocument(width=200, height=120, channels=4, layers=layers)
    report = check_document(doc)
    assert any(item["id"] == "R9" and "脸叠在" in item["message"] for item in report["violations"]), report["violations"]


def test_eye_white_hole_fails() -> None:
    rgba = np.zeros((30, 40, 4), dtype=np.uint8)
    rgba[2:28, 2:38] = (255, 255, 255, 255)
    rgba[6:26, 8:32] = (0, 0, 0, 0)
    layer = _layer("眼白L", rgba, 20, 30)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R7" and "眼白" in item["message"] for item in report["violations"]), report["violations"]


def test_wide_nose_fails() -> None:
    rgba = np.zeros((12, 80, 4), dtype=np.uint8)
    rgba[4:8, 4:76] = (240, 210, 200, 255)
    layer = _layer("鼻", rgba, 40, 40)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any("鼻子" in item["message"] or "鼻" in item["message"] for item in report["violations"]), report["violations"]


def test_empty_nose_fails() -> None:
    nose = np.zeros((8, 8, 4), dtype=np.uint8)
    nose[3:5, 3:5] = (240, 200, 190, 255)
    layer = _layer("鼻", nose, 90, 50)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "像素太少" in item["message"] for item in report["violations"]), report["violations"]


def test_split_eye_white_fails() -> None:
    rgba = np.zeros((30, 40, 4), dtype=np.uint8)
    rgba[6:24, 3:14] = (255, 255, 255, 255)
    rgba[6:24, 26:37] = (255, 255, 255, 255)
    layer = _layer("眼白L", rgba, 20, 30)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R7" and "眼白" in item["message"] for item in report["violations"]), report["violations"]


def test_eye_ball_with_lashes_fails() -> None:
    white = np.zeros((20, 28, 4), dtype=np.uint8)
    white[:, :] = (255, 255, 255, 255)
    ball = np.zeros((36, 40, 4), dtype=np.uint8)
    ball[10:26, 8:32] = (80, 80, 90, 255)
    ball[2:10, 4:36] = (20, 16, 16, 255)
    ball[12:24, 12:28] = (230, 230, 235, 255)
    layers = [_layer("眼白L", white, 40, 44), _layer("眼珠L", ball, 34, 36)]
    layers[1].layer_id = "L2"
    doc = PsdDocument(width=200, height=120, channels=4, layers=layers)
    report = check_document(doc)
    assert any(item["id"] == "R3" and "眼珠" in item["message"] for item in report["violations"]), report["violations"]


def test_face_leftover_features_fails() -> None:
    face = np.zeros((80, 90, 4), dtype=np.uint8)
    face[:, :] = (255, 220, 200, 255)
    face[28:32, 20:70] = (30, 20, 20, 255)
    face[50:53, 34:56] = (30, 20, 20, 255)
    layer = _layer("脸", face, 50, 20)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "五官" in item["message"] for item in report["violations"]), report["violations"]


def test_ear_swallowing_face_fails() -> None:
    face = np.zeros((80, 90, 4), dtype=np.uint8)
    face[:, :] = (255, 220, 200, 255)
    ear = np.zeros((50, 50, 4), dtype=np.uint8)
    ear[:, :] = (255, 220, 200, 255)
    right = ear.copy()
    layers = [_layer("脸", face, 50, 20), _layer("耳L", ear, 60, 30), _layer("耳R", right, 90, 30)]
    layers[1].layer_id = "L2"
    layers[2].layer_id = "L3"
    doc = PsdDocument(width=200, height=120, channels=4, layers=layers)
    report = check_document(doc)
    assert any(item["id"] == "R8" and "耳朵" in item["message"] for item in report["violations"]), report["violations"]


def test_shirt_with_hands_fails() -> None:
    shirt = np.zeros((80, 40, 4), dtype=np.uint8)
    shirt[:, :] = (230, 230, 235, 255)
    shirt[60:78, 8:32] = (232, 186, 168, 255)
    layer = _layer("衬衫", shirt, 80, 20)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "手" in item["message"] for item in report["violations"]), report["violations"]


def test_lid_leftover_eye_fill_fails() -> None:
    white = np.zeros((20, 28, 4), dtype=np.uint8)
    white[:, :] = (255, 255, 255, 255)
    lid = np.zeros((24, 32, 4), dtype=np.uint8)
    lid[2:8, 2:30] = (20, 16, 16, 255)
    lid[10:18, 6:26] = (210, 210, 214, 255)
    layers = [_layer("眼白L", white, 40, 44), _layer("上眼睑L", lid, 38, 40)]
    layers[1].layer_id = "L2"
    doc = PsdDocument(width=200, height=120, channels=4, layers=layers)
    report = check_document(doc)
    assert any(item["id"] == "R3" and "上眼睑" in item["message"] for item in report["violations"]), report["violations"]


def test_ball_side_sclera_fails() -> None:
    white = np.zeros((20, 36, 4), dtype=np.uint8)
    white[:, :] = (255, 255, 255, 255)
    ball = np.zeros((20, 36, 4), dtype=np.uint8)
    ball[4:16, 12:24] = (90, 90, 100, 255)
    ball[5:15, 0:10] = (245, 245, 248, 255)
    ball[5:15, 26:36] = (245, 245, 248, 255)
    layers = [_layer("眼白L", white, 40, 44), _layer("眼珠L", ball, 40, 44)]
    layers[1].layer_id = "L2"
    doc = PsdDocument(width=200, height=120, channels=4, layers=layers)
    report = check_document(doc)
    assert any(item["id"] == "R3" and "眼白" in item["message"] for item in report["violations"]), report["violations"]


def test_necklace_with_skin_fails() -> None:
    rgba = np.zeros((40, 40, 4), dtype=np.uint8)
    rgba[4:16, 8:32] = (180, 180, 186, 255)
    rgba[16:36, 6:34] = (232, 186, 168, 255)
    layer = _layer("项链", rgba, 80, 30)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "项链" in item["message"] for item in report["violations"]), report["violations"]


def test_shirt_with_jacket_fails() -> None:
    shirt = np.zeros((80, 40, 4), dtype=np.uint8)
    shirt[:, :] = (230, 230, 235, 255)
    shirt[:, 0:10] = (60, 80, 150, 255)
    layer = _layer("衬衫", shirt, 80, 20)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "外套" in item["message"] for item in report["violations"]), report["violations"]


def test_shirt_with_lapel_fails() -> None:
    shirt = np.zeros((80, 40, 4), dtype=np.uint8)
    shirt[:, :] = (230, 230, 235, 255)
    shirt[8:70, 0:6] = (20, 20, 22, 255)
    layer = _layer("衬衫", shirt, 80, 20)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "外套" in item["message"] for item in report["violations"]), report["violations"]


def test_shirt_with_neck_fails() -> None:
    shirt = np.zeros((80, 40, 4), dtype=np.uint8)
    shirt[:, :] = (230, 230, 235, 255)
    shirt[0:16, 8:32] = (232, 186, 168, 255)
    layer = _layer("衬衫", shirt, 80, 20)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "脖子" in item["message"] for item in report["violations"]), report["violations"]


def test_jacket_with_shirt_fails() -> None:
    jacket = np.zeros((80, 40, 4), dtype=np.uint8)
    jacket[:, :] = (60, 80, 150, 255)
    jacket[:, 18:40] = (235, 235, 238, 255)
    layer = _layer("外套L", jacket, 40, 20)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "衬衫" in item["message"] for item in report["violations"]), report["violations"]


def test_neck_with_necklace_fails() -> None:
    neck = np.zeros((80, 40, 4), dtype=np.uint8)
    neck[:, :] = (232, 186, 168, 255)
    neck[28:36, 10:30] = (90, 70, 60, 255)
    neck[36:52, 16:24] = (40, 36, 34, 255)
    layer = _layer("脖子", neck, 80, 20)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "项链" in item["message"] for item in report["violations"]), report["violations"]


def test_ear_hair_shards_fails() -> None:
    ear = np.zeros((40, 28, 4), dtype=np.uint8)
    ear[8:34, 14:26] = (232, 186, 168, 255)
    ear[2:38, 0:8] = (106, 46, 44, 255)
    layer = _layer("耳L", ear, 40, 30)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R8" and "头发" in item["message"] for item in report["violations"]), report["violations"]


def test_ear_cheek_slab_fails() -> None:
    ear = np.zeros((70, 40, 4), dtype=np.uint8)
    ear[6:64, 6:34] = (246, 222, 206, 255)
    ear[30:52, 10:26] = (210, 150, 132, 255)
    layer = _layer("耳L", ear, 40, 20)
    doc = PsdDocument(width=120, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R8" and "脸颊" in item["message"] for item in report["violations"]), report["violations"]


def test_ear_tail_fails() -> None:
    ear = np.zeros((50, 28, 4), dtype=np.uint8)
    ear[4:22, 8:22] = (232, 186, 168, 255)
    ear[40:50, 12:16] = (106, 46, 44, 255)
    layer = _layer("耳L", ear, 40, 30)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R8" and "下颌" in item["message"] for item in report["violations"]), report["violations"]


def test_hand_with_hair_fails() -> None:
    hand = np.zeros((40, 36, 4), dtype=np.uint8)
    hand[8:34, 8:28] = (232, 186, 168, 255)
    hand[2:38, 0:16] = (90, 40, 42, 255)
    layer = _layer("手L", hand, 40, 40)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "手" in item["message"] for item in report["violations"]), report["violations"]


def test_ear_gray_shards_fails() -> None:
    ear = np.zeros((40, 28, 4), dtype=np.uint8)
    ear[6:34, 6:22] = (232, 186, 168, 255)
    ear[4:18, 0:8] = (150, 150, 152, 255)
    layer = _layer("耳L", ear, 40, 30)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R8" and "耳朵" in item["message"] for item in report["violations"]), report["violations"]


def test_neck_gap_fails() -> None:
    neck = np.zeros((80, 40, 4), dtype=np.uint8)
    neck[2:28, 4:36] = (232, 186, 168, 255)
    neck[50:78, 4:36] = (232, 186, 168, 255)
    layer = _layer("脖子", neck, 80, 20)
    doc = PsdDocument(width=200, height=120, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R7" and "脖子" in item["message"] for item in report["violations"]), report["violations"]


def test_face_keeps_ear_art_fails() -> None:
    face = np.zeros((80, 90, 4), dtype=np.uint8)
    face[8:72, 10:80] = (248, 226, 214, 255)
    face[28:58, 12:28] = (214, 162, 146, 255)
    ear = np.zeros((80, 90, 4), dtype=np.uint8)
    ear[28:58, 12:28] = (214, 162, 146, 255)
    face_layer = _layer("脸", face, 40, 20)
    ear_layer = _layer("耳L", ear, 40, 20)
    ear_layer.layer_id = "L2"
    doc = PsdDocument(width=200, height=140, channels=4, layers=[face_layer, ear_layer])
    report = check_document(doc)
    assert any(item["id"] == "R1" and "耳朵" in item["message"] for item in report["violations"]), report["violations"]


def test_side_hair_wide_top_fails() -> None:
    hair = np.zeros((90, 160, 4), dtype=np.uint8)
    hair[4:12, 70:80] = (140, 36, 40, 255)
    hair[12:28, 20:140] = (140, 36, 40, 255)
    hair[28:84, 48:78] = (140, 36, 40, 255)
    layer = _layer("侧发L", hair, 20, 16)
    doc = PsdDocument(width=200, height=140, channels=4, layers=[layer])
    report = check_document(doc)
    assert any(item["id"] == "R8" and "平切" in item["message"] for item in report["violations"]), report["violations"]


def test_front_hair_swallowing_side_fails() -> None:
    face = np.zeros((80, 70, 4), dtype=np.uint8)
    face[8:72, 10:60] = (248, 226, 214, 255)
    front = np.zeros((80, 150, 4), dtype=np.uint8)
    front[6:50, 4:146] = (140, 36, 40, 255)
    face_layer = _layer("脸", face, 80, 20)
    front_layer = _layer("前发", front, 0, 10)
    front_layer.layer_id = "L2"
    doc = PsdDocument(width=220, height=140, channels=4, layers=[face_layer, front_layer])
    report = check_document(doc)
    assert any(item["id"] == "R5" and "侧" in item["message"] for item in report["violations"]), report["violations"]


def test_animal_skips_human_hair_checks() -> None:
    body = np.zeros((80, 90, 4), dtype=np.uint8)
    body[10:70, 10:80] = (240, 240, 240, 255)
    ear = np.zeros((24, 18, 4), dtype=np.uint8)
    ear[:, :] = (250, 250, 250, 255)
    doc = PsdDocument(
        width=200,
        height=140,
        channels=4,
        layers=[_layer("身体", body, 50, 40), _layer("猫耳L", ear, 40, 16), _layer("猫耳R", ear, 140, 16)],
    )
    doc.layers[1].layer_id = "L2"
    doc.layers[2].layer_id = "L3"
    from lib.profile import analyze_profile

    profile = analyze_profile(doc)
    assert profile["body"] == "animal", profile
    report = check_document(doc, profile)
    assert not any(item["id"] == "R5" for item in report["violations"]), report["violations"]
    assert "human_hair" in report["skipped_checks"]


def test_humanoid_short_override_can_skip_sides() -> None:
    front = np.zeros((30, 80, 4), dtype=np.uint8)
    front[:, :] = (40, 40, 40, 255)
    back = np.zeros((40, 90, 4), dtype=np.uint8)
    back[:, :] = (30, 30, 30, 255)
    face = np.zeros((50, 50, 4), dtype=np.uint8)
    face[:, :] = (240, 210, 190, 255)
    doc = PsdDocument(
        width=200,
        height=140,
        channels=4,
        layers=[_layer("脸", face, 70, 40), _layer("前发", front, 60, 20), _layer("后发", back, 55, 30)],
    )
    doc.layers[1].layer_id = "L2"
    doc.layers[2].layer_id = "L3"
    from lib.profile import analyze_profile, merge_profile

    auto = analyze_profile(doc)
    strict = check_document(doc, auto)
    assert any(item["id"] == "R5" and "侧发" in item["message"] for item in strict["violations"]), strict["violations"]
    relaxed = merge_profile(auto, {"disable_checks": ["require_hair_sides"], "confirmed": True})
    report = check_document(doc, relaxed)
    assert not any(item["id"] == "R5" and "侧发" in item["message"] for item in report["violations"]), report["violations"]


def test_hongfa_like_document_fails() -> None:
    left = np.zeros((80, 120, 4), dtype=np.uint8)
    right = np.zeros((30, 40, 4), dtype=np.uint8)
    left[:, :] = (255, 255, 255, 255)
    right[:, :] = (255, 255, 255, 255)
    doc = PsdDocument(
        width=200,
        height=120,
        channels=4,
        layers=[_layer("眼L", left, 10, 20), _layer("眼R", right, 140, 40)],
    )
    doc.layers[1].layer_id = "L2"
    report = check_document(doc)
    assert report["modeling_ready"] is False
    ids = {item["id"] for item in report["violations"]}
    assert "R3" in ids
    assert "R2" in ids


def main() -> None:
    test_incomplete_eye_needs_split()
    test_fenmao_like_eye_white_skips()
    test_reject_bare_eye_plan()
    test_reject_asymmetric_pair()
    test_preview_requires_polygon_and_blocks_swallow()
    test_unnamed_full_canvas_is_hard_fail()
    test_reject_placeholder_and_outline_names()
    test_tighten_and_merge_preview()
    test_full_eye_named_white_fails()
    test_hidden_leftover_fails()
    test_face_covering_eyes_fails()
    test_eye_white_hole_fails()
    test_wide_nose_fails()
    test_empty_nose_fails()
    test_split_eye_white_fails()
    test_eye_ball_with_lashes_fails()
    test_face_leftover_features_fails()
    test_ear_swallowing_face_fails()
    test_shirt_with_hands_fails()
    test_lid_leftover_eye_fill_fails()
    test_ball_side_sclera_fails()
    test_necklace_with_skin_fails()
    test_shirt_with_jacket_fails()
    test_shirt_with_lapel_fails()
    test_shirt_with_neck_fails()
    test_jacket_with_shirt_fails()
    test_neck_with_necklace_fails()
    test_ear_gray_shards_fails()
    test_ear_hair_shards_fails()
    test_ear_cheek_slab_fails()
    test_ear_tail_fails()
    test_hand_with_hair_fails()
    test_neck_gap_fails()
    test_face_keeps_ear_art_fails()
    test_side_hair_wide_top_fails()
    test_front_hair_swallowing_side_fails()
    test_hongfa_like_document_fails()
    test_animal_skips_human_hair_checks()
    test_humanoid_short_override_can_skip_sides()
    print("ok")


if __name__ == "__main__":
    main()
