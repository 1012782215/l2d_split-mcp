from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import numpy as np
from PIL import Image

from .progress import log


BLEND_NAMES = {
    b"norm": "normal",
    b"mul ": "multiply",
    b"scrn": "screen",
    b"over": "overlay",
    b"dark": "darken",
    b"lite": "lighten",
    b"div ": "color_dodge",
    b"idiv": "color_burn",
    b"hLit": "hard_light",
    b"sLit": "soft_light",
    b"diff": "difference",
    b"smud": "exclusion",
    b"lddg": "linear_dodge",
    b"lbrn": "linear_burn",
    b"pass": "pass_through",
}


@dataclass
class Layer:
    layer_id: str
    name: str
    kind: str
    visible: bool
    opacity: int
    blend: str
    clipping: bool
    left: int
    top: int
    right: int
    bottom: int
    rgba: np.ndarray | None = None
    children: list["Layer"] = field(default_factory=list)

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)


@dataclass
class PsdDocument:
    width: int
    height: int
    channels: int
    layers: list[Layer]
    source_path: str = ""


def _read(f: BinaryIO, n: int) -> bytes:
    data = f.read(n)
    if len(data) != n:
        raise ValueError("PSD 文件不完整")
    return data


def _u16(f: BinaryIO) -> int:
    return struct.unpack(">H", _read(f, 2))[0]


def _i16(f: BinaryIO) -> int:
    return struct.unpack(">h", _read(f, 2))[0]


def _u32(f: BinaryIO) -> int:
    return struct.unpack(">I", _read(f, 4))[0]


def _i32(f: BinaryIO) -> int:
    return struct.unpack(">i", _read(f, 4))[0]


def _decode_packbits(data: bytes, expected: int) -> bytes:
    src = memoryview(data)
    out = bytearray(expected)
    i = 0
    o = 0
    n = len(src)
    while i < n and o < expected:
        header = src[i]
        i += 1
        if header < 128:
            count = min(header + 1, expected - o, n - i)
            out[o : o + count] = src[i : i + count]
            i += header + 1
            o += count
        elif header > 128:
            count = min(257 - header, expected - o)
            if i >= n:
                break
            out[o : o + count] = bytes([src[i]]) * count
            i += 1
            o += count
    return bytes(out)


def _encode_packbits(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        run = 1
        while i + run < n and run < 128 and data[i] == data[i + run]:
            run += 1
        if run >= 3:
            out.append(257 - run)
            out.append(data[i])
            i += run
            continue
        start = i
        i += 1
        while i < n and (i - start) < 128:
            look = 1
            while i + look < n and look < 128 and data[i] == data[i + look]:
                look += 1
            if look >= 3:
                break
            i += 1
        count = i - start
        out.append(count - 1)
        out.extend(data[start:i])
    return bytes(out)


def _decode_channel(raw: bytes, width: int, height: int) -> np.ndarray:
    if width <= 0 or height <= 0:
        return np.zeros((0, 0), dtype=np.uint8)
    if not raw:
        return np.zeros((height, width), dtype=np.uint8)
    compression = struct.unpack(">H", raw[:2])[0]
    payload = raw[2:]
    expected = width * height
    if compression == 0:
        buf = payload[:expected].ljust(expected, b"\x00")
        return np.frombuffer(buf, dtype=np.uint8).reshape((height, width)).copy()
    if compression == 1:
        rows = []
        pos = 0
        counts = [struct.unpack(">H", payload[i : i + 2])[0] for i in range(0, height * 2, 2)]
        pos = height * 2
        for count in counts:
            row = _decode_packbits(payload[pos : pos + count], width)
            rows.append(np.frombuffer(row, dtype=np.uint8))
            pos += count
        return np.stack(rows, axis=0)
    raise ValueError(f"暂不支持的 PSD 压缩方式：{compression}")


def _encode_channel(plane: np.ndarray) -> bytes:
    height, width = plane.shape
    rows = []
    counts = []
    for y in range(height):
        packed = _encode_packbits(plane[y].tobytes())
        rows.append(packed)
        counts.append(len(packed))
    header = struct.pack(">H", 1)
    table = b"".join(struct.pack(">H", c) for c in counts)
    return header + table + b"".join(rows)


def _pascal_name(data: bytes, pos: int) -> tuple[str, int]:
    n = data[pos]
    pos += 1
    raw = data[pos : pos + n]
    pos += n
    pad = (4 - ((n + 1) % 4)) % 4
    pos += pad
    for encoding in ("utf-8", "gbk", "latin1"):
        try:
            return raw.decode(encoding), pos
        except UnicodeDecodeError:
            continue
    return raw.decode("latin1", "replace"), pos


def _parse_additional(extra: bytes) -> tuple[str | None, int | None]:
    pos = 0
    unicode_name = None
    section = None
    while pos + 12 <= len(extra):
        sig = extra[pos : pos + 4]
        if sig not in (b"8BIM", b"8B64"):
            break
        key = extra[pos + 4 : pos + 8]
        pos += 8
        ln = struct.unpack(">I", extra[pos : pos + 4])[0]
        pos += 4
        payload = extra[pos : pos + ln]
        pos += ln + (ln % 2)
        if key == b"luni" and len(payload) >= 4:
            ulen = struct.unpack(">I", payload[:4])[0]
            raw = payload[4 : 4 + ulen * 2]
            unicode_name = raw.decode("utf-16-be", "replace")
        elif key in (b"lsct", b"lsdk") and len(payload) >= 4:
            section = struct.unpack(">I", payload[:4])[0]
    return unicode_name, section


def _layer_rgba(record: dict, channel_blobs: dict[int, bytes]) -> np.ndarray:
    width = record["width"]
    height = record["height"]
    if width <= 0 or height <= 0:
        return np.zeros((0, 0, 4), dtype=np.uint8)
    planes = {}
    for cid, blob in channel_blobs.items():
        planes[cid] = _decode_channel(blob, width, height)
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[:, :, 0] = planes.get(0, np.zeros((height, width), dtype=np.uint8))
    rgba[:, :, 1] = planes.get(1, rgba[:, :, 0])
    rgba[:, :, 2] = planes.get(2, rgba[:, :, 0])
    rgba[:, :, 3] = planes.get(-1, np.full((height, width), 255, dtype=np.uint8))
    return rgba


def read_psd(path: str | Path) -> PsdDocument:
    path = Path(path)
    log(f"[读取] {path.name}")
    with path.open("rb") as f:
        if _read(f, 4) != b"8BPS":
            raise ValueError("不是 PSD 文件")
        version = _u16(f)
        if version != 1:
            raise ValueError("目前只支持普通 PSD，不支持 PSB")
        _read(f, 6)
        channels = _u16(f)
        height = _u32(f)
        width = _u32(f)
        depth = _u16(f)
        mode = _u16(f)
        if depth != 8 or mode != 3:
            raise ValueError("只支持 RGB 8bit PSD")
        f.seek(_u32(f), 1)
        f.seek(_u32(f), 1)
        layer_mask_len = _u32(f)
        layer_mask_end = f.tell() + layer_mask_len
        if layer_mask_len == 0:
            composite = _read_composite(f, width, height, channels)
            layer = Layer(
                layer_id="L1",
                name=path.stem,
                kind="pixel",
                visible=True,
                opacity=255,
                blend="normal",
                clipping=False,
                left=0,
                top=0,
                right=width,
                bottom=height,
                rgba=composite,
            )
            return PsdDocument(width, height, channels, [layer], str(path))

        layer_info_len = _u32(f)
        layer_info_end = f.tell() + layer_info_len
        count = abs(_i16(f))
        records = []
        for _ in range(count):
            top, left, bottom, right = _i32(f), _i32(f), _i32(f), _i32(f)
            nchan = _u16(f)
            chan_info = []
            for _c in range(nchan):
                cid = _i16(f)
                clen = _u32(f)
                chan_info.append((cid, clen))
            _read(f, 4)
            blend = _read(f, 4)
            opacity = _read(f, 1)[0]
            clipping = _read(f, 1)[0] != 0
            flags = _read(f, 1)[0]
            _read(f, 1)
            extra_len = _u32(f)
            extra = _read(f, extra_len)
            mask_len = struct.unpack(">I", extra[:4])[0] if extra_len >= 4 else 0
            epos = 4 + mask_len
            if epos + 4 <= len(extra):
                br_len = struct.unpack(">I", extra[epos : epos + 4])[0]
                epos += 4 + br_len
            pascal, epos = _pascal_name(extra, epos)
            unicode_name, section = _parse_additional(extra[epos:])
            records.append(
                {
                    "name": unicode_name or pascal or "layer",
                    "visible": (flags & 2) == 0,
                    "opacity": opacity,
                    "blend": BLEND_NAMES.get(blend, blend.decode("latin1", "replace")),
                    "clipping": clipping,
                    "left": left,
                    "top": top,
                    "right": right,
                    "bottom": bottom,
                    "width": max(0, right - left),
                    "height": max(0, bottom - top),
                    "channels": chan_info,
                    "section": section,
                }
            )

        parsed: list[Layer] = []
        total = len(records)
        for index, rec in enumerate(records, start=1):
            if index == 1 or index == total or index % 10 == 0:
                log(f"[读取] 解码图层 {index}/{total} {rec['name']}")
            blobs = {}
            for cid, clen in rec["channels"]:
                blobs[cid] = _read(f, clen)
            section = rec["section"]
            if section == 3:
                kind = "group_end"
                rgba = None
            elif section in (1, 2):
                kind = "group"
                rgba = None
            else:
                kind = "pixel"
                rgba = _layer_rgba(rec, blobs)
            parsed.append(
                Layer(
                    layer_id="",
                    name=rec["name"],
                    kind=kind,
                    visible=rec["visible"],
                    opacity=rec["opacity"],
                    blend=rec["blend"],
                    clipping=rec["clipping"],
                    left=rec["left"],
                    top=rec["top"],
                    right=rec["right"],
                    bottom=rec["bottom"],
                    rgba=rgba,
                )
            )
        f.seek(layer_info_end)
        f.seek(layer_mask_end)

    tree = _nest_layers(parsed)
    _assign_ids(tree)
    log(f"[读取] 完成 {path.name}，{len(parsed)} 层")
    return PsdDocument(width, height, channels, tree, str(path))


def _read_composite(f: BinaryIO, width: int, height: int, channels: int) -> np.ndarray:
    compression = _u16(f)
    planes = []
    if compression == 0:
        for _ in range(min(channels, 4)):
            buf = _read(f, width * height)
            planes.append(np.frombuffer(buf, dtype=np.uint8).reshape((height, width)))
    elif compression == 1:
        counts = [_u16(f) for _ in range(height * channels)]
        raw = f.read()
        pos = 0
        for c in range(min(channels, 4)):
            rows = []
            for y in range(height):
                count = counts[c * height + y]
                rows.append(np.frombuffer(_decode_packbits(raw[pos : pos + count], width), dtype=np.uint8))
                pos += count
            planes.append(np.stack(rows, axis=0))
    else:
        raise ValueError("无法读取压平预览")
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    if planes:
        rgba[:, :, 0] = planes[0]
        rgba[:, :, 1] = planes[1] if len(planes) > 1 else planes[0]
        rgba[:, :, 2] = planes[2] if len(planes) > 2 else planes[0]
        rgba[:, :, 3] = planes[3] if len(planes) > 3 else 255
    return rgba


def _nest_layers(flat: list[Layer]) -> list[Layer]:
    root: list[Layer] = []
    stack: list[list[Layer]] = [root]
    pending_group: Layer | None = None
    for layer in flat:
        if layer.kind == "group_end":
            pending_group = Layer(
                layer_id="",
                name="",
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
            stack.append(pending_group.children)
            continue
        if layer.kind == "group":
            children = stack.pop() if len(stack) > 1 else []
            layer.children = children
            stack[-1].append(layer)
            continue
        stack[-1].append(layer)
    return root


def _assign_ids(layers: list[Layer], prefix: str = "L") -> int:
    counter = 1

    def walk(items: list[Layer]) -> None:
        nonlocal counter
        for item in items:
            item.layer_id = f"{prefix}{counter}"
            counter += 1
            if item.children:
                walk(item.children)

    walk(layers)
    return counter


def flatten_layers(layers: list[Layer]) -> list[Layer]:
    out: list[Layer] = []

    def walk(items: list[Layer]) -> None:
        for item in items:
            out.append(item)
            if item.children:
                walk(item.children)

    walk(layers)
    return out


def find_layer(layers: list[Layer], layer_id: str) -> Layer | None:
    for item in flatten_layers(layers):
        if item.layer_id == layer_id:
            return item
    return None


def layer_shell(layer: Layer, depth: int = 0, doc: PsdDocument | None = None) -> dict:
    shell = {
        "layer_id": layer.layer_id,
        "name": layer.name,
        "kind": layer.kind,
        "visible": layer.visible,
        "opacity": layer.opacity,
        "blend": layer.blend,
        "clipping": layer.clipping,
        "bbox": [layer.left, layer.top, layer.right, layer.bottom],
        "depth": depth,
        "child_count": len(layer.children),
    }
    if doc is not None:
        from .classify import classify_layer

        shell.update(classify_layer(layer, doc))
    return shell


def iter_shells(layers: list[Layer], depth: int = 0, doc: PsdDocument | None = None) -> list[dict]:
    rows = []
    for layer in reversed(layers):
        rows.append(layer_shell(layer, depth, doc))
        if layer.children:
            rows.extend(iter_shells(layer.children, depth + 1, doc))
    return rows


def composite_document(doc: PsdDocument) -> Image.Image:
    canvas = Image.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))

    def paint(items: list[Layer], inherited_visible: bool = True) -> None:
        for layer in items:
            visible = inherited_visible and layer.visible
            if layer.kind == "group":
                paint(layer.children, visible)
                continue
            if not visible or layer.rgba is None or layer.width <= 0 or layer.height <= 0:
                continue
            tile = Image.fromarray(layer.rgba, "RGBA")
            if layer.opacity < 255:
                alpha = tile.getchannel("A").point(lambda v: int(v * layer.opacity / 255))
                tile.putalpha(alpha)
            canvas.alpha_composite(tile, (layer.left, layer.top))

    paint(doc.layers)
    return canvas


def _checkerboard(width: int, height: int, cell: int = 32) -> Image.Image:
    ys = (np.arange(height)[:, None] // cell)
    xs = (np.arange(width)[None, :] // cell)
    dark = ((xs + ys) % 2) == 0
    rgb = np.empty((height, width, 4), dtype=np.uint8)
    rgb[:, :, 0] = np.where(dark, 200, 235)
    rgb[:, :, 1] = np.where(dark, 200, 235)
    rgb[:, :, 2] = np.where(dark, 200, 235)
    rgb[:, :, 3] = 255
    return Image.fromarray(rgb, "RGBA")


def layer_preview_image(doc: PsdDocument, layer: Layer) -> Image.Image:
    canvas = _checkerboard(doc.width, doc.height)
    overlay = Image.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))
    if layer.kind == "group":
        temp = PsdDocument(doc.width, doc.height, doc.channels, layer.children)
        overlay = composite_document(temp)
    elif layer.rgba is not None and layer.width > 0 and layer.height > 0:
        tile = Image.fromarray(layer.rgba, "RGBA")
        overlay.alpha_composite(tile, (layer.left, layer.top))
    canvas.alpha_composite(overlay)
    return canvas


def _write_pascal(name: str) -> bytes:
    raw = name.encode("utf-8", "replace")[:255]
    data = bytes([len(raw)]) + raw
    pad = (4 - (len(data) % 4)) % 4
    return data + (b"\x00" * pad)


def _additional_unicode(name: str) -> bytes:
    encoded = name.encode("utf-16-be")
    payload = struct.pack(">I", len(name)) + encoded
    if len(payload) % 2:
        payload += b"\x00"
    return b"8BIM" + b"luni" + struct.pack(">I", len(payload)) + payload


def _additional_section(kind: int) -> bytes:
    payload = struct.pack(">I", kind)
    return b"8BIM" + b"lsct" + struct.pack(">I", len(payload)) + payload


def _flatten_for_write(layers: list[Layer]) -> list[Layer]:
    out: list[Layer] = []

    def walk(items: list[Layer]) -> None:
        for layer in items:
            if layer.kind == "group":
                closer = Layer(
                    layer_id="",
                    name="</Layer group>",
                    kind="group_end",
                    visible=True,
                    opacity=255,
                    blend="normal",
                    clipping=False,
                    left=0,
                    top=0,
                    right=0,
                    bottom=0,
                )
                out.append(closer)
                walk(layer.children)
                out.append(layer)
            else:
                out.append(layer)

    walk(layers)
    return out


def write_psd(doc: PsdDocument, path: str | Path) -> None:
    path = Path(path)
    flat = _flatten_for_write(doc.layers)
    records = bytearray()
    channel_data = bytearray()
    blend_rev = {v: k for k, v in BLEND_NAMES.items()}
    total = len(flat)
    log(f"[保存] 开始写入 {path.name}，{total} 层")

    for index, layer in enumerate(flat, start=1):
        if index == 1 or index == total or index % 10 == 0:
            log(f"[保存] 压缩图层 {index}/{total} {layer.name}")
        width = layer.width
        height = layer.height
        records += struct.pack(">iiii", layer.top, layer.left, layer.bottom, layer.right)
        if layer.kind == "pixel" and layer.rgba is not None and width > 0 and height > 0:
            planes = {
                0: layer.rgba[:, :, 0],
                1: layer.rgba[:, :, 1],
                2: layer.rgba[:, :, 2],
                -1: layer.rgba[:, :, 3],
            }
            encoded = {cid: _encode_channel(plane) for cid, plane in planes.items()}
            records += struct.pack(">H", 4)
            for cid in (0, 1, 2, -1):
                records += struct.pack(">hI", cid, len(encoded[cid]))
                channel_data += encoded[cid]
        else:
            records += struct.pack(">H", 0)
        records += b"8BIM" + blend_rev.get(layer.blend, b"norm")
        records += bytes([layer.opacity, 1 if layer.clipping else 0, 0 if layer.visible else 2, 0])
        extra = bytearray()
        extra += struct.pack(">I", 0)
        extra += struct.pack(">I", 0)
        extra += _write_pascal(layer.name)
        extra += _additional_unicode(layer.name)
        if layer.kind == "group_end":
            extra += _additional_section(3)
        elif layer.kind == "group":
            extra += _additional_section(1 if layer.visible else 2)
        records += struct.pack(">I", len(extra))
        records += extra

    layer_info = struct.pack(">h", len(flat)) + records + channel_data
    if len(layer_info) % 2:
        layer_info += b"\x00"
    layer_mask = struct.pack(">I", len(layer_info)) + layer_info + struct.pack(">I", 0)

    composite = np.array(composite_document(doc))
    image_data = struct.pack(">H", 0)
    for c in range(4):
        image_data += composite[:, :, c].tobytes()

    log(f"[保存] 正在落盘 {path.name}")
    with path.open("wb") as f:
        f.write(b"8BPS")
        f.write(struct.pack(">H", 1))
        f.write(b"\x00" * 6)
        f.write(struct.pack(">HIIHH", 4, doc.height, doc.width, 8, 3))
        f.write(struct.pack(">I", 0))
        f.write(struct.pack(">I", 0))
        f.write(struct.pack(">I", len(layer_mask)))
        f.write(layer_mask)
        f.write(image_data)
    log(f"[保存] 完成 {path.name}")
