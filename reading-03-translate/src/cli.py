"""Entry point for the translation skill.

Two phases, both deterministic:

    prepare  PDF -> segments.json (src) + glossary.csv (empty zh) + result.json
    finish   segments.json (zh filled by the agent) -> bilingual.md + checks + result.json

``prepare`` is the only phase that reads the PDF; ``finish`` can be rerun as often
as needed while translations are refined, and never touches the source text.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import glossary as gl  # noqa: E402
from assemble import build  # noqa: E402
from cli_common import find_pdfs  # noqa: E402
from emit import load_contract, map_field  # noqa: E402
from parse_document import parse  # noqa: E402
from prepare import build_segments, term_candidates, write_segments  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="文献翻译：分段 + 术语锁定 + 双语对照 + 核验")
    ap.add_argument("phase", nargs="?", default="auto", choices=["auto", "prepare", "finish"])
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    Path(args.work).mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case)
    case = _read_case(case_path)

    phase = args.phase
    if phase == "auto":
        phase = "finish" if (out_dir / "segments.json").exists() else "prepare"
    return _prepare(args, case, case_path, out_dir) if phase == "prepare" else _finish(case, case_path, out_dir)


def _prepare(args, case: dict, case_path: Path, out_dir: Path) -> int:
    pdfs = [Path(args.pdf)] if args.pdf else find_pdfs(case, case_path.parent, Path(args.input))
    pdfs = [p for p in pdfs if p.exists()]
    if not pdfs:
        _write(out_dir, {"case_id": _case_id(case, case_path), "status": "failed",
                         "error": "no PDF found", "limits": ["输入缺失：未找到 PDF"],
                         "stats": {"segments": 0, "translated": 0, "coverage": 0.0}})
        print("failed: no input PDF")
        return 2

    parsed = parse(pdfs[0], out_dir)
    if parsed["source"]["pages"] == 0:
        err = (parsed.get("source") or {}).get("error")
        msg = {"encrypted": "PDF 有打开口令，未尝试破解",
               "unreadable": "文件无法作为 PDF 打开（损坏或格式不符）"}.get(err, "未解析出任何页面")
        _write(out_dir, {"case_id": _case_id(case, case_path), "status": "failed",
                         "limits": [msg], "stats": {"segments": 0, "translated": 0, "coverage": 0.0}})
        print(f"failed: {msg}")
        return 2

    segments = build_segments(parsed)
    terms = term_candidates(segments)
    write_segments(out_dir, segments, terms, parsed)

    result = {
        "case_id": _case_id(case, case_path),
        "status": "partial",
        "title": parsed.get("title"),
        "stats": {"segments": len(segments), "translated": 0, "coverage": 0.0,
                  "pages": parsed["source"]["pages"], "chars": sum(s["chars"] for s in segments)},
        "limits": ["尚未翻译：segments.json 的 zh 为空，需填完后运行 finish"],
        "segments": "segments.json",
        "glossary": "glossary.csv",
        "next_step": "翻译 segments.json 的 zh 字段（可按 id 分批），再运行 python src/cli.py finish",
    }
    result.update(_contract(case, case_path, out_dir, result))
    _write(out_dir, result)
    print(f"prepared segments={len(segments)} terms={len(terms)} -> {out_dir/'segments.json'}")
    return 0


def _finish(case: dict, case_path: Path, out_dir: Path) -> int:
    seg_path = out_dir / "segments.json"
    payload = json.loads(seg_path.read_text(encoding="utf-8-sig"))
    terms = gl.load(out_dir / "glossary.csv")
    gl.promote(terms)
    gl.save(out_dir / "glossary.csv", terms)

    chk = build(out_dir, payload, terms)
    translated = chk["translated"]
    payload["stats"]["translated"] = translated
    payload["stats"]["coverage"] = chk["coverage"]
    seg_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    limits = []
    if chk["translated"] == 0:
        limits.append("未产生任何译文：segments.json 的 zh 字段为空")
    elif chk["translated"] < chk["segments"]:
        limits.append(f"{chk['segments'] - chk['translated']} 段未翻译，已在 bilingual.md 中标注")
    if chk["blocking"]:
        limits.append(f"{chk['blocking']} 处硬性核验未通过，明细见 checks.json")
    dup = gl.duplicates(terms)
    if dup:
        limits.append("术语表存在一名多词：" + "；".join(dup[:3]))
    limits.append("核验为机械检查（数字、引用、编号、否定、术语），流畅度与语义需人工确认")
    (out_dir / "uncertainties.json").write_text(
        json.dumps([{"kind": "limit", "issue": x, "action": "人工确认"} for x in limits],
                   ensure_ascii=False, indent=1), encoding="utf-8")

    status = "success" if chk["ok"] else ("failed" if chk["translated"] == 0 else "partial")
    result = {
        "case_id": payload.get("case_id") or _case_id(case, case_path),
        "status": status,
        "title": payload.get("title"),
        "stats": payload["stats"],
        "checks": {"coverage": chk["coverage"], "blocking": chk["blocking"],
                   "by_kind": chk["by_kind"], "ok": chk["ok"]},
        "limits": limits,
    }
    result.update(_contract(case, case_path, out_dir, result))
    _write(out_dir, result)
    print(f"finished translated={translated}/{chk['segments']} blocking={chk['blocking']} -> {out_dir/'result.json'}")
    return 0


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
