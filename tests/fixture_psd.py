"""Generate a tiny PSD for smoke tests. No sample art, no machine-specific paths."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.psd_io import Layer, PsdDocument, write_psd


def _pixel(name: str, rgba: np.ndarray, left: int, top: int, layer_id: str) -> Layer:
    height, width = rgba.shape[:2]
    return Layer(
        layer_id=layer_id,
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


def write_smoke_psd(path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 160, 120

    mixed = np.zeros((height, width, 4), dtype=np.uint8)
    mixed[20:70, 16:56] = (220, 80, 90, 255)
    mixed[24:78, 100:146] = (80, 120, 210, 255)

    face = np.zeros((48, 40, 4), dtype=np.uint8)
    face[4:44, 4:36] = (240, 210, 190, 255)

    doc = PsdDocument(
        width=width,
        height=height,
        channels=4,
        layers=[
            _pixel("图层1", mixed, 0, 0, "L1"),
            _pixel("脸", face, 60, 36, "L2"),
        ],
    )
    write_psd(doc, path)
    return path.resolve()
