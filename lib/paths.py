from __future__ import annotations

import hashlib
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_PARENT = ROOT.parent
if (_PARENT / "doc" / "notes" / "02-art-split.md").is_file():
    PROJECT_ROOT = _PARENT
else:
    PROJECT_ROOT = ROOT
_DEFAULT_MATERIAL = PROJECT_ROOT / "material"
MATERIAL_DIR = Path(os.environ.get("L2D_MATERIAL_DIR", _DEFAULT_MATERIAL)).resolve()
WORKSPACE_DIR = Path(os.environ.get("L2D_WORKSPACE_DIR", ROOT / "workspace")).resolve()
CONFIG_PATH = Path(os.environ.get("L2D_SPLIT_CONFIG", ROOT / "config.json")).resolve()
SKIP_DIR_NAMES = {".git", ".venv", "__pycache__", "workspace", "node_modules"}


def ensure_workspace() -> Path:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    (WORKSPACE_DIR / "sessions").mkdir(parents=True, exist_ok=True)
    (WORKSPACE_DIR / "previews").mkdir(parents=True, exist_ok=True)
    (WORKSPACE_DIR / "exports").mkdir(parents=True, exist_ok=True)
    return WORKSPACE_DIR


def abs_path(path: Path | str) -> str:
    return str(Path(path).resolve())


def session_id_for(source: Path) -> str:
    resolved = source.resolve()
    digest = hashlib.sha1(str(resolved).encode("utf-8")).hexdigest()[:8]
    return f"{resolved.stem}-{digest}"


def resolve_psd(path: str) -> Path:
    raw = Path(path.strip().strip('"'))
    candidates = [raw]
    if not raw.is_absolute():
        candidates.extend(
            [
                Path.cwd() / raw,
                PROJECT_ROOT / raw,
                MATERIAL_DIR / raw,
            ]
        )
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.is_file():
            resolved = candidate.resolve()
            if resolved.suffix.lower() != ".psd":
                raise ValueError("只能打开 PSD 文件")
            return resolved
    raise FileNotFoundError(f"找不到 PSD：{path}。请给出可读取的绝对路径，或当前能找到的相对路径。")


def _iter_psd(root: Path, recursive: bool, skip_internal: bool) -> list[Path]:
    if not root.is_dir():
        return []
    pattern = "**/*.psd" if recursive else "*.psd"
    found: list[Path] = []
    for path in root.glob(pattern):
        if not path.is_file():
            continue
        if skip_internal:
            try:
                relative = path.resolve().relative_to(root.resolve())
            except ValueError:
                relative = path
            if any(part in SKIP_DIR_NAMES for part in relative.parts):
                continue
        found.append(path.resolve())
    return found


def discover_psds(directory: str = "", recursive: bool = True) -> tuple[list[Path], list[Path]]:
    roots: list[Path] = []
    if directory.strip():
        target = Path(directory.strip().strip('"'))
        if not target.is_absolute():
            for base in (Path.cwd(), PROJECT_ROOT, MATERIAL_DIR):
                candidate = (base / target).resolve()
                if candidate.exists():
                    target = candidate
                    break
        target = target.resolve()
        if target.is_file() and target.suffix.lower() == ".psd":
            return [target], [target.parent]
        if not target.is_dir():
            raise FileNotFoundError(f"找不到目录：{directory}")
        roots = [target]
        skip_internal = False
    else:
        skip_internal = True
        for root in (Path.cwd(), PROJECT_ROOT, MATERIAL_DIR):
            resolved = root.resolve()
            if resolved not in roots:
                roots.append(resolved)

    files: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        for path in _iter_psd(root, recursive=recursive, skip_internal=skip_internal):
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            files.append(path)
    files.sort(key=lambda item: str(item).lower())
    return files, roots
