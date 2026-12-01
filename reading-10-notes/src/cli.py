"""Entry point: PDF -> parsed structure -> structured notes -> result.json."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cli_common import find_pdfs  # noqa: E402
from emit import load_contract  # noqa: E402
from notes_build import NoteBuilder, collect_uncertainties, write_notes  # noqa: E402
from notes_check import check as check_notes  # noqa: E402
from parse_document import parse  # noqa: E402

# 合同字段名不确定（不同选题、不同案例用词不同），按语义关键词就近映射到实际产物。
RULES = [
    (("parsed", "parse"), "parsed.json"),
    (("note", "笔记", "summary", "summar"), "notes.json"),
    (("outline", "section", "章节", "骨架", "structure", "目录"), "outline.md"),
    (("card", "卡片"), "card.json"),
    (("anchor", "evidence", "citation", "source", "quote", "证据", "来源", "引用", "回链"), "anchors.csv"),
    (("fulltext", "full_text", "全文", "正文"), "fulltext.md"),
    (("table", "表"), "tables"),
    (("figure", "fig", "图"), "figures"),
    (("uncertain", "limit", "caveat", "不确定", "局限", "边界"), "uncertainties.json"),
]


def map_field(name: str, out_dir: Path) -> tuple[bool, object]:
    low = name.lower()
    for keys, target in RULES:
        if not any(k in low for k in keys):
            continue
        p = out_dir / target
        if p.is_file():
            return True, target
        if p.is_dir():
            return True, sorted(x.name for x in p.iterdir() if x.is_file())
    return False, None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PDF -> 结构化笔记 + 锚点 + result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--pdf", default=None, help="直接指定 PDF，优先于 case.json 与目录扫描")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    case: dict = {}
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            case = {}
    pdfs = [Path(args.pdf)] if args.pdf else find_pdfs(case, case_path.parent, Path(args.input))
    pdfs = [p for p in pdfs if p.exists()]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    Path(args.work).mkdir(parents=True, exist_ok=True)

    if not pdfs:
        result = {"case_id": case.get("case_id") or case_path.stem, "status": "failed",
                  "error": "no PDF found", "limits": ["输入缺失：未找到 PDF"],
                  "stats": {"notes": 0, "sections": 0, "with_anchor": 0, "pages": 0},
                  "checks": {"anchors_ok": False, "notes": 0, "checked": 0, "parse_coverage": 0.0}}
        (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print("failed: no input PDF")
        return 2

    parsed = parse(pdfs[0], out_dir)
    data = NoteBuilder(parsed).build()
    write_notes(out_dir, data)
    chk = check_notes(out_dir)
    uncertainties = collect_uncertainties(data, parsed, chk)
    (out_dir / "uncertainties.json").write_text(
        json.dumps(uncertainties, ensure_ascii=False, indent=1), encoding="utf-8")

    limits = []
    err = (parsed.get("source") or {}).get("error")
    if err == "encrypted":
        limits.append("PDF 有打开口令：未尝试破解，未产出笔记；需提供无口令版本")
    elif err == "unreadable":
        limits.append("文件无法作为 PDF 打开（损坏或格式不符）：未产出笔记")
    if not data["sections"]:
        limits.append("未识别出章节结构，笔记仅有论文卡片级条目")
    if parsed.get("scanned_pages"):
        limits.append(f"{len(parsed['scanned_pages'])} 页无文字层，未纳入笔记")
    no_anchor = [n for n in data["notes"] if not n.get("block_id")]
    if no_anchor:
        limits.append(f"{len(no_anchor)} 条笔记缺少锚点")
    if chk["problem_count"]:
        limits.append(f"{chk['problem_count']} 条笔记的引文/数值与原文不一致，已在 notes_check 中列出")
    limits.append("章节要点为抽取式（原文句子），未做改写；改写后需重跑 notes_check")

    status = "success"
    if not data["notes"]:
        total = parsed["source"]["pages"]
        scanned = parsed.get("scanned_pages") or []
        status = "failed" if total == 0 or (scanned and len(scanned) >= max(1, total)) else "partial"
        if not any("未产出笔记" in x for x in limits):
            limits.append("未产出任何笔记：文档无可用文字层或结构，需人工接手")
    elif not chk["ok"]:
        status = "partial"
    result: dict = {
        "case_id": case.get("case_id") or case.get("id") or case_path.stem,
        "status": status,
        "title": data.get("title"),
        "pages": parsed["source"]["pages"],
        "stats": data["stats"],
        "checks": {"anchors_ok": chk["ok"], "notes": chk["notes"], "checked": chk["checked"],
                   "parse_coverage": parsed["checks"]["coverage"]},
        "limits": limits,
        "artifacts": [p.name for p in out_dir.glob("*") if p.is_file()],
    }
    _case, contract = load_contract(case_path if case_path.exists() else None)
    computed = {"title": data.get("title"), "status": status, "case_id": result["case_id"],
                "pages": parsed["source"]["pages"], "page_count": parsed["source"]["pages"],
                "section_count": data["stats"]["sections"], "note_count": data["stats"]["notes"]}
    unmapped = []
    for name in contract:
        low = name.lower()
        hit = next((k for k in computed if k in low), None)
        if hit is not None:
            result[name] = computed[hit]
            continue
        ok, val = map_field(name, out_dir)
        if ok:
            result[name] = val
        else:
            unmapped.append(name)
            result[name] = None
    if unmapped:
        result["contract_fields_unmapped"] = unmapped

    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"ok pages={parsed['source']['pages']} notes={chk['notes']} anchors_ok={chk['ok']} -> {out_dir/'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
