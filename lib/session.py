from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from .paths import WORKSPACE_DIR, abs_path, ensure_workspace, resolve_psd, session_id_for
from .progress import log
from .psd_io import PsdDocument, find_layer, read_psd, write_psd


@dataclass
class Session:
    session_id: str
    source_path: str
    work_psd: str
    document: PsdDocument
    resumed: bool = False
    profile: dict | None = None
    profile_confirmed: bool = False


_CURRENT: Session | None = None
AUTO_PERSIST = True


def current() -> Session:
    if _CURRENT is None:
        raise RuntimeError("还没有打开 PSD。请先调用 open_psd。")
    return _CURRENT


def _session_dir(session_id: str) -> Path:
    ensure_workspace()
    path = WORKSPACE_DIR / "sessions" / session_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _legacy_session_matches(source: Path) -> Path | None:
    legacy = WORKSPACE_DIR / "sessions" / source.stem
    meta_path = legacy / "session.json"
    work_psd = legacy / "work.psd"
    if not work_psd.is_file() or not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    recorded = Path(str(meta.get("source_path", ""))).resolve() if meta.get("source_path") else None
    if recorded == source.resolve():
        return legacy
    return None


def open_material(path: str, reset: bool = False) -> Session:
    global _CURRENT
    source = resolve_psd(path)
    session_id = session_id_for(source)
    folder = WORKSPACE_DIR / "sessions" / session_id
    if not (folder / "work.psd").is_file():
        legacy = _legacy_session_matches(source)
        if legacy is not None:
            folder = legacy
            session_id = source.stem
    folder = _session_dir(session_id)
    work_psd = folder / "work.psd"
    resumed = work_psd.is_file() and not reset
    if not resumed:
        log(f"[打开] 复制原文件到工作副本 {work_psd.name}")
        shutil.copy2(source, work_psd)
    else:
        log(f"[打开] 继续已有工作副本 {work_psd.name}")
    document = read_psd(work_psd)
    document.source_path = str(source)
    from .psd_io import _assign_ids

    _assign_ids(document.layers)
    from .split_ops import tighten_document

    tightened = tighten_document(document)
    if tightened:
        log(f"[打开] 已把 {tightened} 个图层紧裁到部件像素")
    meta = _read_meta(work_psd)
    profile = meta.get("profile") if isinstance(meta.get("profile"), dict) else None
    confirmed = bool(meta.get("profile_confirmed")) and not reset
    if reset:
        profile = None
        confirmed = False
    _CURRENT = Session(
        session_id,
        str(source),
        str(work_psd),
        document,
        resumed=resumed,
        profile=profile if confirmed else None,
        profile_confirmed=confirmed,
    )
    _write_meta(_CURRENT)
    return _CURRENT


def save_work(target: str | None = None) -> str:
    session = current()
    dest = Path(target) if target else Path(session.work_psd)
    if not dest.is_absolute():
        dest = (WORKSPACE_DIR / "exports" / dest.name).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    from .split_ops import tighten_document

    tighten_document(session.document)
    write_psd(session.document, dest)
    if dest.resolve() != Path(session.work_psd).resolve():
        write_psd(session.document, session.work_psd)
    _write_meta(session)
    return abs_path(dest)


def persist() -> None:
    if not AUTO_PERSIST:
        return
    session = current()
    from .split_ops import tighten_document

    tighten_document(session.document)
    write_psd(session.document, session.work_psd)
    _write_meta(session)


def get_layer(layer_id: str):
    session = current()
    layer = find_layer(session.document.layers, layer_id)
    if layer is None:
        raise KeyError(f"找不到图层 {layer_id}。请先调用 list_layers。")
    return layer


def _write_meta(session: Session) -> None:
    meta = {
        "session_id": session.session_id,
        "source_path": abs_path(session.source_path),
        "work_psd": abs_path(session.work_psd),
        "width": session.document.width,
        "height": session.document.height,
        "resumed": session.resumed,
        "profile": session.profile,
        "profile_confirmed": session.profile_confirmed,
    }
    path = Path(session.work_psd).with_name("session.json")
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_meta(work_psd: Path | str) -> dict:
    path = Path(work_psd).with_name("session.json")
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def session_profile() -> dict:
    from .profile import resolve_profile

    session = current()
    return resolve_profile(session.document, session.profile, session.profile_confirmed)


def confirm_profile(override: dict | None = None) -> dict:
    from .profile import merge_profile, analyze_profile

    session = current()
    auto = analyze_profile(session.document)
    merged = merge_profile(auto, override or {})
    merged["confirmed"] = True
    merged["source"] = "confirmed"
    session.profile = merged
    session.profile_confirmed = True
    _write_meta(session)
    return merged
