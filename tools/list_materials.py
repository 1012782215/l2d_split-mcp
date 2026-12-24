from __future__ import annotations

from lib.paths import abs_path, discover_psds
from lib.result import ok


def run(directory: str = "", recursive: bool = True) -> dict:
    files, roots = discover_psds(directory=directory, recursive=bool(recursive))
    items = [
        {
            "name": path.name,
            "path": abs_path(path),
            "size_bytes": path.stat().st_size,
        }
        for path in files
    ]
    return ok(
        search_roots=[abs_path(root) for root in roots],
        count=len(items),
        files=items,
        hint="用户已经给出 PSD 路径时，直接 open_psd，不必先放进固定目录。",
    )
