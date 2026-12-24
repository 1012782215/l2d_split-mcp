"""从拆分稿 PSD 导出补画清单 JSON/MD。用法：python scripts/export_paint_gap_checklist.py <拆分稿.psd>"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.paint_gaps import build_paint_gap_checklist, checklist_to_markdown, paint_gap_summary
from lib.psd_io import read_psd
from lib.rules import check_document


def main() -> None:
    if len(sys.argv) < 2:
        print("用法: python scripts/export_paint_gap_checklist.py <拆分稿.psd> [输出前缀]")
        raise SystemExit(2)
    psd_path = Path(sys.argv[1]).resolve()
    stem = Path(sys.argv[2]).stem if len(sys.argv) > 2 else psd_path.stem
    out_dir = psd_path.parent
    doc = read_psd(psd_path)
    from lib.profile import analyze_profile

    report = check_document(doc, analyze_profile(doc))
    items = report.get("paint_gap_checklist") or build_paint_gap_checklist(doc, report.get("warnings"))
    summary = paint_gap_summary(items)
    md_path = out_dir / f"{stem}-补画清单.md"
    json_path = out_dir / f"{stem}-补画清单.json"
    title = f"{stem} 补画清单"
    md_path.write_text(checklist_to_markdown(items, title, str(psd_path)), encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "psd": str(psd_path),
                "modeling_ready": report.get("modeling_ready"),
                "paint_gap_summary": summary,
                "paint_gap_checklist": items,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(md_path)
    print(json_path)


if __name__ == "__main__":
    main()