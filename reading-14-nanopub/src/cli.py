"""Entry point: paper -> claims with evidence -> validated nanopublications.

    prepare  PDF -> claims.json (drafts with evidence anchors) + parsed.json
    finish   claims.json -> validation.json + nanopubs.trig + claims.csv + result.json
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import assertion  # noqa: E402
from cli_common import find_pdfs, find_text_inputs  # noqa: E402
from emit import load_contract, map_field  # noqa: E402
from parse_document import parse, write_outputs  # noqa: E402
from prepare import build_claims, paper_meta, write_claims  # noqa: E402
from serialize import serialize, shape_report  # noqa: E402
from validate import validate  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="论文 -> 原子断言 + 证据锚点 + nanopublication(TriG)")
    ap.add_argument("phase", nargs="?", default="auto", choices=["auto", "prepare", "finish"])
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--timestamp", default=None, help="prov:generatedAtTime，缺省取当前时间")
    args = ap.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    Path(args.work).mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case)
    case = _read_case(case_path)

    phase = args.phase
    if phase == "auto":
        phase = "finish" if (out_dir / "claims.json").exists() else "prepare"
    return _prepare(args, case, case_path, out_dir) if phase == "prepare" else _finish(args, case, case_path, out_dir)


def _parse_text_input(text: str, name: str, out_dir: Path, title_hint: str | None = None) -> dict:
    """Build a parsed.json-compatible structure from .txt/.md or inline text."""
    paras = [p.strip() for p in re.split(r"\r?\n\s*\r?\n", text or "") if p.strip()]
    if not paras and (text or "").strip():
        paras = [text.strip()]
    title = title_hint or ""
    blocks = []
    sections = []
    cur_sec: dict | None = None
    for i, para in enumerate(paras, start=1):
        m_head = re.match(r"^(#{1,4})\s+(.+)$", para)
        if m_head and "\n" not in para:
            lvl = len(m_head.group(1))
            htxt = m_head.group(2).strip()
            if lvl == 1 and not title:
                title = htxt
            cur_sec = {"id": f"s{len(sections) + 1}", "level": lvl, "title": htxt,
                       "page": 1, "blocks": [], "children": []}
            sections.append(cur_sec)
            continue
        bid = len(blocks) + 1
        blocks.append({
            "id": bid, "page": 1, "column": 0, "order": bid,
            "bbox": [0.0, float(bid * 20), 600.0, float(bid * 20 + 18)],
            "text": para, "size": 10.0, "bold": False, "furniture": False,
        })
        if cur_sec is not None:
            cur_sec["blocks"].append(bid)
    if not title and blocks:
        title = blocks[0]["text"].splitlines()[0][:120]
    chars = sum(len("".join(b["text"].split())) for b in blocks)
    parsed = {
        "source": {
            "file": name,
            "sha256_16": hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16],
            "pages": 1 if blocks else 0,
            "engine": "text",
            "error": None,
            "pdf_metadata": {},
        },
        "title": title,
        "stats": {"body_size": 10.0, "pages": 1 if blocks else 0, "text_blocks": len(blocks)},
        "scanned_pages": [],
        "warnings": ["输入为纯文本/Markdown，未经过 PDF 版面解析"],
        "pages": [{"page": 1, "width": 612.0, "height": 792.0, "blocks": blocks}] if blocks else [],
        "sections": sections,
        "captions": [],
        "tables": [],
        "table_images": [],
        "figures": [],
        "references": [],
        "checks": {
            "chars_kept": chars, "chars_blocks": chars, "chars_on_page": chars,
            "coverage": 1.0 if chars else 0.0, "body_coverage": 1.0 if chars else 0.0,
            "order_violations": 0, "blocks_with_evidence": len(blocks),
            "tables": 0, "table_images": 0, "figures": 0,
            "sections": len(sections), "captions": 0, "references": 0,
        },
    }
    write_outputs(out_dir, parsed, [])
    return parsed


def _ocr_scanned_pdf(pdf_path: Path, parsed: dict, out_dir: Path) -> bool:
    """Attempt tesseract OCR on an all-scanned PDF; returns True if text blocks were recovered."""
    tess = shutil.which("tesseract")
    if not tess:
        return False
    try:
        import pymupdf  # type: ignore
    except ImportError:
        return False
    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception:
        return False
    gid = 0
    total_chars = 0
    new_pages = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for pno in range(doc.page_count):
            page = doc[pno]
            pix = page.get_pixmap(dpi=200)
            img = tmp_dir / f"p{pno + 1}.png"
            pix.save(str(img))
            proc = subprocess.run([tess, str(img), "stdout"], capture_output=True, text=True, timeout=60)
            raw = (proc.stdout or "").strip() if proc.returncode == 0 else ""
            paras = [p.strip() for p in re.split(r"\r?\n\s*\r?\n", raw) if p.strip()]
            blocks = []
            for idx, para in enumerate(paras, start=1):
                gid += 1
                total_chars += len("".join(para.split()))
                blocks.append({
                    "id": gid, "page": pno + 1, "column": 0, "order": idx,
                    "bbox": [0.0, float(idx * 20), round(page.rect.width, 1), float(idx * 20 + 18)],
                    "text": para, "size": 10.0, "bold": False, "furniture": False, "ocr": True,
                })
            new_pages.append({
                "page": pno + 1,
                "width": round(page.rect.width, 1),
                "height": round(page.rect.height, 1),
                "blocks": blocks,
            })
    doc.close()
    if gid == 0 or total_chars == 0:
        return False
    parsed["pages"] = new_pages
    parsed["source"]["engine"] = "tesseract-ocr"
    parsed.setdefault("warnings", []).append("扫描件通过 tesseract OCR 抽取文本，可能存在识别误差，需人工复核")
    parsed["checks"]["chars_kept"] = total_chars
    parsed["checks"]["chars_blocks"] = total_chars
    parsed["checks"]["chars_on_page"] = total_chars
    parsed["checks"]["coverage"] = 1.0
    parsed["checks"]["body_coverage"] = 1.0
    parsed["checks"]["blocks_with_evidence"] = gid
    write_outputs(out_dir, parsed, [])
    return True


def _prepare(args, case: dict, case_path: Path, out_dir: Path) -> int:
    pdfs = [Path(args.pdf)] if args.pdf else find_pdfs(case, case_path.parent, Path(args.input))
    pdfs = [p for p in pdfs if p.exists()]
    ocr_used = False
    if not pdfs:
        text_path, inline_text = find_text_inputs(case, case_path.parent, Path(args.input))
        if text_path is not None:
            raw_text = text_path.read_text(encoding="utf-8-sig")
            parsed = _parse_text_input(raw_text, text_path.name, out_dir, case.get("title"))
        elif inline_text is not None:
            parsed = _parse_text_input(inline_text, "inline_text.txt", out_dir, case.get("title"))
        else:
            limits = ["输入缺失：未找到 PDF 或文本文件"]
            _write_uncertainties(out_dir, limits, [])
            _write(out_dir, {"case_id": _case_id(case, case_path), "status": "failed",
                             "error": "no PDF or text input found", "limits": limits,
                             "stats": {"claims": 0}})
            print("failed: no input PDF or text")
            return 2
    else:
        parsed = parse(pdfs[0], out_dir)
        if parsed["source"]["pages"] == 0:
            err = (parsed.get("source") or {}).get("error")
            msg = {"encrypted": "PDF 有打开口令，未尝试破解",
                   "unreadable": "文件无法作为 PDF 打开（损坏或格式不符）"}.get(err, "未解析出任何页面")
            _write_uncertainties(out_dir, [msg], parsed.get("warnings", []))
            _write(out_dir, {"case_id": _case_id(case, case_path), "status": "failed",
                             "limits": [msg], "stats": {"claims": 0}})
            print(f"failed: {msg}")
            return 2

        pages_cnt = parsed["source"]["pages"]
        scanned = parsed.get("scanned_pages") or []
        text_blocks = sum(
            1 for pg in parsed.get("pages", []) for b in pg.get("blocks", [])
            if b.get("id") and (b.get("text") or "").strip()
        )
        if pages_cnt > 0 and (len(scanned) >= pages_cnt or text_blocks == 0):
            ocr_used = _ocr_scanned_pdf(pdfs[0], parsed, out_dir)
            if not ocr_used:
                msg = "扫描件无文字层且未能通过 tesseract OCR 抽取文本，未产出无证据断言"
                _write_uncertainties(out_dir, [msg], parsed.get("warnings", []))
                _write(out_dir, {"case_id": _case_id(case, case_path), "status": "failed",
                                 "title": parsed.get("title"),
                                 "limits": [msg],
                                 "stats": {"claims": 0, "pages": pages_cnt}})
                print(f"failed: {msg}")
                return 2

    claims = build_claims(parsed)
    write_claims(out_dir, parsed, claims)
    limits = ["草稿尚未确认：claims.json 中 draft=true，需复核 subject/relation/object 后运行 finish"]
    if ocr_used:
        limits.append("扫描件由 tesseract OCR 抽取文本，引文可能含 OCR 误差，需人工复核")
    _write_uncertainties(out_dir, limits, parsed.get("warnings", []), ocr_used=ocr_used)
    meta = paper_meta(parsed)
    result = {
        "case_id": _case_id(case, case_path),
        "status": "partial",
        "title": parsed.get("title"),
        "stats": {"claims": len(claims), "drafts": len(claims),
                  "pages": parsed["source"]["pages"]},
        "limits": limits,
        "claims": "claims.json",
        "uncertainties": "uncertainties.json",
        "next_step": "复核 claims.json（或 python src/claim_io.py show/apply），再运行 python src/cli.py finish",
    }
    for k, v in _contract(case, case_path, out_dir, result, meta).items():
        result.setdefault(k, v)
    _write(out_dir, result)
    print(f"prepared claims={len(claims)} -> {out_dir/'claims.json'}")
    return 0


def _finish(args, case: dict, case_path: Path, out_dir: Path) -> int:
    payload = json.loads((out_dir / "claims.json").read_text(encoding="utf-8-sig"))
    parsed = json.loads((out_dir / "parsed.json").read_text(encoding="utf-8-sig"))
    claims = payload["claims"]
    meta = payload.get("source") or paper_meta(parsed)

    # Persist stable assertion_id into claims.json
    for c in claims:
        c["assertion_id"] = assertion.assertion_id(c)
    payload["stats"] = payload.get("stats") or {}
    payload["stats"]["claims"] = len(claims)
    payload["stats"]["drafts"] = sum(1 for c in claims if c.get("draft"))
    (out_dir / "claims.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    report = validate(claims, parsed)
    (out_dir / "validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    ok_ids = {r["id"] for r in report["results"] if r["ok"]}
    good = [c for c in claims if c.get("id") in ok_ids]
    trig = serialize(payload.get("case_id") or _case_id(case, case_path), good, meta, args.timestamp)
    (out_dir / "nanopubs.trig").write_text(trig, encoding="utf-8")
    shape = shape_report(trig, good)
    rdf = _rdf_check(out_dir / "nanopubs.trig")

    with (out_dir / "claims.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "assertion_id", "confidence", "confidence_basis", "subject",
                    "subject_type", "relation", "object", "object_type", "condition",
                    "scope", "page", "block_id", "section", "evidence_type", "evidence", "status"])
        by_id = {r["id"]: r for r in report["results"]}
        for c in claims:
            r = by_id.get(c["id"], {})
            conf = assertion.confidence(c, r if r else None)
            ev = c.get("evidence") or {}
            w.writerow([c["id"], c["assertion_id"], conf["level"], conf["basis"],
                        c["subject"]["label"], c["subject"]["type"], c["relation"],
                        c["object"]["label"], c["object"]["type"],
                        (c.get("qualifiers") or {}).get("condition", ""),
                        (c.get("qualifiers") or {}).get("scope", ""),
                        ev.get("page", ""), ev.get("block_id", ""),
                        ev.get("section", ""), ev.get("type", ""),
                        ev.get("quote", ""),
                        "ok" if r.get("ok") else "rejected"])

    limits = []
    rejected = len(claims) - len(good)
    if rejected:
        limits.append(f"{rejected} 条断言未通过核验，未写入 nanopubs.trig，明细见 validation.json")
    drafts = sum(1 for c in claims if c.get("draft"))
    if drafts:
        limits.append(f"{drafts} 条断言仍为草稿（draft=true），其结构未经人工确认")
    if not shape["ok"]:
        limits.append("TriG 结构自检未通过：head/assertion/provenance/pubinfo 数量不一致或括号不配对")
    if rdf.get("parsed") is None:
        limits.append("未安装 rdflib，跳过 RDF 语法解析；结构自检仅检查图数与括号")
    elif not rdf.get("ok"):
        limits.append(f"rdflib 解析失败：{rdf.get('error')}")
    if (parsed.get("source") or {}).get("engine") == "tesseract-ocr":
        limits.append("输入源自扫描件 OCR，引文可能存在识别误差")
    limits.append("断言正确性由 relation 类型约束与证据子串匹配保证，语义仍需人工确认")

    _write_uncertainties(
        out_dir,
        limits,
        parsed.get("warnings", []),
        rejected_claims=[r for r in report["results"] if not r["ok"]],
        draft_claims=[c["id"] for c in claims if c.get("draft")],
        ocr_used=(parsed.get("source") or {}).get("engine") == "tesseract-ocr",
    )

    all_ok = report["ok"] and not drafts and shape["ok"] and (rdf.get("ok") is not False)
    status = "failed" if not claims else ("success" if all_ok else "partial")
    result = {
        "case_id": payload.get("case_id") or _case_id(case, case_path),
        "status": status,
        "title": meta.get("title"),
        "stats": {"claims": len(claims), "accepted": len(good), "rejected": rejected,
                  "drafts": drafts, "nanopublications": shape["heads"]},
        "checks": {"validation_ok": report["ok"], "blocking": report["blocking"],
                   "warnings": report["warnings"], "trig_ok": shape["ok"],
                   "rdf_ok": rdf.get("ok"), "triples": rdf.get("triples"),
                   "graphs": shape["graphs"], "by_reason": report["by_reason"]},
        "limits": limits,
        "claims": "claims.json",
        "nanopublications": "nanopubs.trig",
        "validation": "validation.json",
        "evidence": "claims.csv",
        "uncertainties": "uncertainties.json",
    }
    for k, v in _contract(case, case_path, out_dir, result, meta).items():
        result.setdefault(k, v)
    _write(out_dir, result)
    print(f"finished claims={len(claims)} accepted={len(good)} blocking={report['blocking']} -> {out_dir/'nanopubs.trig'}")
    return 0


def _write_uncertainties(
    out_dir: Path,
    limits: list[str],
    warnings: list[str],
    *,
    rejected_claims: list[dict] | None = None,
    draft_claims: list[str] | None = None,
    ocr_used: bool = False,
) -> None:
    doc = {
        "limits": limits,
        "parser_warnings": warnings,
        "ocr_used": ocr_used,
        "rejected_claims": rejected_claims or [],
        "draft_claims": draft_claims or [],
    }
    (out_dir / "uncertainties.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


def _rdf_check(path: Path) -> dict:
    """Optional: parse the TriG when rdflib is importable."""
    try:
        from rdflib import Dataset  # type: ignore
    except ImportError:
        return {"parsed": None, "ok": None, "error": None}
    try:
        ds = Dataset()
        ds.parse(str(path), format="trig")
        graphs = len(list(ds.graphs()))
        triples = sum(1 for _ in ds.quads((None, None, None, None)))
        return {"parsed": True, "ok": True, "graphs": graphs, "triples": triples}
    except Exception as exc:  # pragma: no cover - depends on rdflib version
        return {"parsed": True, "ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _contract(case: dict, case_path: Path, out_dir: Path, result: dict, meta: dict | None = None) -> dict:
    _case, contract = load_contract(case_path if case_path.exists() else None)
    out: dict = {}
    unmapped = []
    for name in contract:
        low = name.lower()
        if "status" in low:
            out[name] = result.get("status")
            continue
        if "title" in low:
            out[name] = result.get("title")
            continue
        if low == "limits":
            out[name] = result.get("limits")
            continue
        if low == "stats" or "summary_stats" in low or "counts" in low:
            out[name] = result.get("stats")
            continue
        if low == "checks" or "qa_checks" in low:
            out[name] = result.get("checks")
            continue
        if low in ("source", "paper_meta", "source_metadata"):
            out[name] = meta or {}
            continue
        ok, val = map_field(name, out_dir)
        if ok:
            out[name] = val
        else:
            unmapped.append(name)
            out[name] = None
    if unmapped:
        out["contract_fields_unmapped"] = unmapped
    return out


def _read_case(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        return {}


def _case_id(case: dict, path: Path) -> str:
    return case.get("case_id") or case.get("id") or path.stem


def _write(out_dir: Path, result: dict) -> None:
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
