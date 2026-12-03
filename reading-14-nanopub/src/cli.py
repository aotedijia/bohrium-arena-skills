"""Entry point: paper -> claims with evidence -> validated nanopublications.

    prepare  PDF -> claims.json (drafts with evidence anchors) + parsed.json
    finish   claims.json -> validation.json + nanopubs.trig + claims.csv + result.json
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import assertion  # noqa: E402
from cli_common import find_pdfs  # noqa: E402
from emit import load_contract, map_field  # noqa: E402
from parse_document import parse  # noqa: E402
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


def _prepare(args, case: dict, case_path: Path, out_dir: Path) -> int:
    pdfs = [Path(args.pdf)] if args.pdf else find_pdfs(case, case_path.parent, Path(args.input))
    pdfs = [p for p in pdfs if p.exists()]
    if not pdfs:
        _write(out_dir, {"case_id": _case_id(case, case_path), "status": "failed",
                         "error": "no PDF found", "limits": ["输入缺失：未找到 PDF"],
                         "stats": {"claims": 0}})
        print("failed: no input PDF")
        return 2

    parsed = parse(pdfs[0], out_dir)
    if parsed["source"]["pages"] == 0:
        err = (parsed.get("source") or {}).get("error")
        msg = {"encrypted": "PDF 有打开口令，未尝试破解",
               "unreadable": "文件无法作为 PDF 打开（损坏或格式不符）"}.get(err, "未解析出任何页面")
        _write(out_dir, {"case_id": _case_id(case, case_path), "status": "failed",
                         "limits": [msg], "stats": {"claims": 0}})
        print(f"failed: {msg}")
        return 2

    claims = build_claims(parsed)
    write_claims(out_dir, parsed, claims)
    result = {
        "case_id": _case_id(case, case_path),
        "status": "partial",
        "title": parsed.get("title"),
        "stats": {"claims": len(claims), "drafts": len(claims),
                  "pages": parsed["source"]["pages"]},
        "limits": ["草稿尚未确认：claims.json 中 draft=true，需复核 subject/relation/object 后运行 finish"],
        "claims": "claims.json",
        "next_step": "复核 claims.json（或 python src/claim_io.py show/apply），再运行 python src/cli.py finish",
    }
    result.update(_contract(case, case_path, out_dir, result))
    _write(out_dir, result)
    print(f"prepared claims={len(claims)} -> {out_dir/'claims.json'}")
    return 0


def _finish(args, case: dict, case_path: Path, out_dir: Path) -> int:
    payload = json.loads((out_dir / "claims.json").read_text(encoding="utf-8-sig"))
    parsed = json.loads((out_dir / "parsed.json").read_text(encoding="utf-8-sig"))
    claims = payload["claims"]
    meta = payload.get("source") or paper_meta(parsed)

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
                    "scope", "page", "block_id", "evidence", "status"])
        by_id = {r["id"]: r for r in report["results"]}
        for c in claims:
            r = by_id.get(c["id"], {})
            conf = assertion.confidence(c, r if r else None)
            w.writerow([c["id"], assertion.assertion_id(c), conf["level"], conf["basis"],
                        c["subject"]["label"], c["subject"]["type"], c["relation"],
                        c["object"]["label"], c["object"]["type"],
                        (c.get("qualifiers") or {}).get("condition", ""),
                        (c.get("qualifiers") or {}).get("scope", ""),
                        c["evidence"]["page"], c["evidence"]["block_id"],
                        c["evidence"]["quote"][:120],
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
    limits.append("断言正确性由 relation 类型约束与证据子串匹配保证，语义仍需人工确认")

    status = "failed" if not claims else ("success" if report["ok"] and not drafts else "partial")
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
    }
    result.update(_contract(case, case_path, out_dir, result))
    _write(out_dir, result)
    print(f"finished claims={len(claims)} accepted={len(good)} blocking={report['blocking']} -> {out_dir/'nanopubs.trig'}")
    return 0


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


def _contract(case: dict, case_path: Path, out_dir: Path, result: dict) -> dict:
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
