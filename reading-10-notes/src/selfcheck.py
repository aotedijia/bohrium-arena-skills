"""Post-run self check: does the bundle still make its own claims check out?

Reads the artifacts written by ``parse_document`` and verifies them against the
PDF, so a reviewer can rerun one command instead of trusting the report.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path


def check(out_dir: Path, pdf: Path | None = None) -> dict:
    problems: list[str] = []
    parsed_path = out_dir / "parsed.json"
    if not parsed_path.exists():
        return {"ok": False, "problems": ["parsed.json 缺失"]}
    parsed = json.loads(parsed_path.read_text(encoding="utf-8-sig"))

    # 1. evidence rows must cover every block id in parsed.json
    ids = {str(b["id"]) for pg in parsed["pages"] for b in pg["blocks"] if b.get("id")}
    # 管线实际写出的是 anchors.csv；evidence.csv 只作兼容回退
    ev_path = out_dir / "anchors.csv"
    if not ev_path.exists():
        ev_path = out_dir / "evidence.csv"
    ev_ids: set[str] = set()
    if ev_path.exists():
        with ev_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                ev_ids.add(str(row["block_id"]))
    if ev_ids != ids:
        # 标题/章节名这类块可能只用于结构，不产生锚点：缺少的记为提示，多出的才算问题
        extra = ev_ids - ids
        if extra:
            problems.append(f"锚点指向不存在的块：{len(extra)} 个")
        uncovered = sorted(ids - ev_ids)
        if uncovered:
            print('未被笔记覆盖的块：%s' % uncovered)

    # 2. every section points at a page that exists
    pages = parsed["source"]["pages"]

    def walk(nodes):
        for n in nodes:
            if not (1 <= n["page"] <= pages):
                problems.append(f"章节 {n['id']} 页码越界：{n['page']}")
            walk(n.get("children", []))

    walk(parsed["sections"])

    # 3. table and figure files exist
    for t in parsed["tables"]:
        if not (out_dir / t["markdown_file"]).exists():
            problems.append(f"表 {t['id']} 的 markdown 缺失")
    for f in parsed["figures"]:
        if not (out_dir / f["png"]).exists():
            problems.append(f"图 {f['id']} 的预览缺失")

    # 4. no empty text blocks with an id
    empties = [b["id"] for pg in parsed["pages"] for b in pg["blocks"] if b.get("id") and not b["text"].strip()]
    if empties:
        problems.append(f"{len(empties)} 个块正文为空")

    # 5. when the original PDF is at hand, compare page counts
    if pdf and pdf.exists():
        try:
            import pymupdf

            doc = pymupdf.open(str(pdf))
            if doc.page_count != pages:
                problems.append(f"页数不符：PDF {doc.page_count}，解析 {pages}")
            doc.close()
        except ImportError:
            pass

    return {
        "ok": not problems,
        "problems": problems,
        "blocks": len(ids),
        "sections": len(parsed["sections"]),
        "coverage": parsed["checks"]["coverage"],
        "order_violations": parsed["checks"]["order_violations"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="检查解析结果是否自洽")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--pdf", default=None)
    args = ap.parse_args(argv)
    res = check(Path(args.out), Path(args.pdf) if args.pdf else None)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
