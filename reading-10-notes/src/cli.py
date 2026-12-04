"""Entry point: PDF -> parsed structure -> structured notes -> result.json."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cli_common import find_pdfs, find_text_inputs  # noqa: E402
from emit import field_names, load_contract  # noqa: E402
from notes_build import NoteBuilder, collect_uncertainties, sync_notes, write_notes  # noqa: E402
from notes_check import check as check_notes  # noqa: E402
from parse_document import parse, parse_text_source  # noqa: E402

# 合同字段名不确定（不同选题、不同案例用词不同），按语义关键词就近映射到实际产物。
FILE_RULES = [
    (("summary_md", "notes_md", "markdown", "md_report"), "notes.md"),
    (("parsed", "parse"), "parsed.json"),
    (("note", "笔记", "summary", "summar"), "notes.json"),
    (("outline", "section", "章节", "骨架", "structure", "目录"), "outline.md"),
    (("card", "卡片"), "card.json"),
    (("anchor", "evidence", "citation", "source", "quote", "证据", "来源", "引用", "回链"), "anchors.csv"),
    (("fulltext", "full_text", "全文", "正文"), "fulltext.md"),
    (("table", "表"), "tables"),
    (("figure", "fig", "图"), "figures"),
    (("uncertain", "caveat", "不确定", "边界"), "uncertainties.json"),
]

EXACT_SCALARS = {
    "title": ("title", "paper_title", "doc_title", "document_title"),
    "status": ("status", "run_status"),
    "case_id": ("case_id", "id"),
    "pages": ("pages", "page_count", "num_pages"),
    "section_count": ("section_count", "num_sections"),
    "note_count": ("note_count", "num_notes"),
}


def map_field(name: str, out_dir: Path, data: dict) -> tuple[bool, object]:
    low = name.lower().strip()
    card = data.get("card") or {}

    # Semantic data fields first (when not asking for a file/path)
    if any(k in low for k in ("knowledge", "concept", "glossary", "term", "知识点")):
        return True, data.get("knowledge") or []
    if any(k in low for k in ("figures_and_tables", "figure_table", "图表索引")):
        return True, data.get("figures_and_tables") or []
    if any(k in low for k in ("conclusion", "结论")):
        return True, card.get("conclusions") or []
    if any(k in low for k in ("condition", "prerequisite", "前提", "条件")):
        return True, card.get("conditions") or []
    if any(k in low for k in ("finding", "主要发现", "发现")):
        return True, card.get("findings") or []
    if any(k in low for k in ("research_question", "question", "研究问题")):
        return True, card.get("research_question") or []
    if any(k in low for k in ("method", "方法")):
        return True, card.get("method") or []
    if any(k in low for k in ("dataset", "data", "数据")) and "metadata" not in low:
        return True, card.get("data") or []
    if any(k in low for k in ("limitation", "局限")) and "uncertain" not in low:
        return True, card.get("limitations") or []
    if "answer" in low or "回答" in low:
        parts = [n["text"] for k in ("conclusions", "findings", "research_question") for n in (card.get(k) or []) if n.get("text")]
        if parts:
            return True, " ".join(parts)
        md_path = out_dir / "notes.md"
        if md_path.is_file():
            return True, md_path.read_text(encoding="utf-8")
        return False, None

    for keys, target in FILE_RULES:
        if not any(k in low for k in keys):
            continue
        p = out_dir / target
        if p.is_file():
            return True, target
        if p.is_dir():
            return True, sorted(x.name for x in p.iterdir() if x.is_file())
    if "limit" in low:
        p = out_dir / "uncertainties.json"
        if p.is_file():
            return True, "uncertainties.json"
    return False, None


def _assemble_result(case: dict, case_path: Path, out_dir: Path, parsed: dict, data: dict, chk: dict) -> dict:
    uncertainties = collect_uncertainties(data, parsed, chk)
    (out_dir / "uncertainties.json").write_text(
        json.dumps(uncertainties, ensure_ascii=False, indent=1), encoding="utf-8")

    limits = []
    err = (parsed.get("source") or {}).get("error")
    if err == "encrypted":
        limits.append("PDF 有打开口令：未尝试破解，未产出笔记；需提供无口令版本")
    elif err == "unreadable":
        limits.append("文件无法作为 PDF 打开（损坏或格式不符）：未产出笔记")
    if not data.get("sections"):
        limits.append("未识别出章节结构，笔记仅有论文卡片级条目")
    if parsed.get("ocr_pages"):
        limits.append(f"{len(parsed['ocr_pages'])} 页无文字层，经 OCR 识别，需人工复核数值与公式")
    if parsed.get("scanned_pages"):
        limits.append(f"{len(parsed['scanned_pages'])} 页无文字层，未纳入笔记")
    no_anchor = [n for n in (data.get("notes") or []) if not n.get("block_id")]
    if no_anchor:
        limits.append(f"{len(no_anchor)} 条笔记缺少锚点")
    if chk.get("problem_count"):
        limits.append(f"{chk['problem_count']} 条笔记的引文/数值与原文不一致，已在 notes_check 中列出")
    limits.append("章节要点初始为抽取式（原文句子）；语义精炼后须经 --sync 同步并重跑 notes_check")

    total_pages = (parsed.get("source") or {}).get("pages", 0)
    scanned = parsed.get("scanned_pages") or []
    ocr_pages = parsed.get("ocr_pages") or []
    status = "success"
    if not data.get("notes"):
        status = "failed" if total_pages == 0 or (scanned and len(scanned) >= max(1, total_pages)) else "partial"
        if not any("未产出笔记" in x for x in limits):
            limits.append("未产出任何笔记：文档无可用文字层或结构，需人工接手")
    elif not chk.get("ok") or not data.get("sections") or scanned or ocr_pages:
        status = "partial"

    case_id = case.get("case_id") or case.get("id") or case_path.stem
    _case, contract = load_contract(case_path if case_path.exists() else None)
    computed = {
        "title": data.get("title"),
        "status": status,
        "case_id": case_id,
        "pages": total_pages,
        "section_count": (data.get("stats") or {}).get("sections", 0),
        "note_count": (data.get("stats") or {}).get("notes", 0),
    }

    mapped: dict[str, object] = {}
    unmapped: list[str] = []
    for name in field_names(contract):
        low = name.lower().strip()
        scalar_hit = next((k for k, aliases in EXACT_SCALARS.items() if low in aliases), None)
        if scalar_hit is not None:
            mapped[name] = computed[scalar_hit]
            continue
        ok, val = map_field(name, out_dir, data)
        if ok:
            mapped[name] = val
        else:
            unmapped.append(name)
            mapped[name] = None

    if unmapped and status == "success":
        status = "partial"
        if "status" in mapped:
            mapped["status"] = status

    result: dict = {
        "case_id": case_id,
        "status": status,
        "title": data.get("title"),
        "pages": total_pages,
        "stats": data.get("stats") or {},
        "checks": {
            "anchors_ok": bool(chk.get("ok")),
            "notes": chk.get("notes", 0),
            "checked": chk.get("checked", 0),
            "parse_coverage": (parsed.get("checks") or {}).get("coverage", 0.0),
        },
        "limits": limits,
        "artifacts": sorted(p.name for p in out_dir.glob("*") if p.is_file()),
    }
    for name, val in mapped.items():
        result.setdefault(name, val)
    if unmapped:
        result["contract_fields_unmapped"] = unmapped

    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PDF/文本 -> 结构化笔记 + 锚点 + result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--pdf", default=None, help="直接指定 PDF 或文本文件，优先于 case.json 与目录扫描")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--no-figures", action="store_true", help="跳过图块裁剪，加速解析")
    ap.add_argument("--sync", action="store_true", help="从已修订的 notes.json 同步重生 notes.md / card.json / anchors.csv 并刷新校验与 result.json")
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    case: dict = {}
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            case = {}

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    Path(args.work).mkdir(parents=True, exist_ok=True)

    if args.sync:
        try:
            data = sync_notes(out_dir)
        except FileNotFoundError as exc:
            print(f"failed: {exc}")
            return 2
        chk = check_notes(out_dir)
        parsed_path = out_dir / "parsed.json"
        if parsed_path.exists():
            parsed = json.loads(parsed_path.read_text(encoding="utf-8-sig"))
        else:
            parsed = {
                "source": data.get("source") or {"pages": (data.get("stats") or {}).get("pages", 0)},
                "checks": {"coverage": 1.0},
                "scanned_pages": [],
                "ocr_pages": [],
            }
        result = _assemble_result(case, case_path, out_dir, parsed, data, chk)
        print(f"synced status={result['status']} notes={chk['notes']} anchors_ok={chk['ok']} -> {out_dir/'result.json'}")
        return 0 if chk["ok"] else 1

    explicit = Path(args.pdf) if args.pdf else None
    if explicit and explicit.exists() and explicit.suffix.lower() in (".md", ".markdown", ".txt"):
        parsed = parse_text_source(explicit.read_text(encoding="utf-8-sig"), explicit.name, out_dir)
    else:
        pdfs = [explicit] if explicit else find_pdfs(case, case_path.parent, Path(args.input))
        pdfs = [p for p in pdfs if p.exists()]
        if pdfs:
            parsed = parse(pdfs[0], out_dir, render_figures=not args.no_figures)
        else:
            text_files, inline_text = find_text_inputs(case, case_path.parent, Path(args.input))
            if text_files:
                tf = text_files[0]
                parsed = parse_text_source(tf.read_text(encoding="utf-8-sig"), tf.name, out_dir)
            elif inline_text:
                parsed = parse_text_source(inline_text, f"{case.get('case_id') or case_path.stem}.txt", out_dir)
            else:
                result = {"case_id": case.get("case_id") or case_path.stem, "status": "failed",
                          "error": "no PDF or text input found", "limits": ["输入缺失：未找到 PDF 或文本材料"],
                          "stats": {"notes": 0, "sections": 0, "with_anchor": 0, "pages": 0},
                          "checks": {"anchors_ok": False, "notes": 0, "checked": 0, "parse_coverage": 0.0}}
                (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
                print("failed: no input PDF or text")
                return 2

    data = NoteBuilder(parsed).build()
    write_notes(out_dir, data)
    chk = check_notes(out_dir)
    result = _assemble_result(case, case_path, out_dir, parsed, data, chk)
    print(f"ok status={result['status']} pages={parsed['source']['pages']} notes={chk['notes']} anchors_ok={chk['ok']} -> {out_dir/'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
