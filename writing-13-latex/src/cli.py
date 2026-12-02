"""Command line: prepare / finish / check.

`prepare` writes an analysis bundle you can edit before delivering; `finish` runs the whole chain and
writes the deliverables; `check` validates that a delivered directory is internally consistent.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import io_case
import render
import report

EXIT = {"pass": 0, "warn": 1, "fail": 2, "no_case": 3, "bad_case": 3, "no_materials": 3}


def _options(args):
    return {"compiler": getattr(args, "compiler", None), "max_passes": getattr(args, "max_passes", 4),
            "compile": not getattr(args, "no_compile", False),
            "fix_kinds": getattr(args, "fix", None)}


def cmd_prepare(args):
    try:
        project = io_case.load(args.case, work_dir=args.work or (Path(args.out) / "work"))
    except io_case.CaseError as exc:
        Path(args.out).mkdir(parents=True, exist_ok=True)
        Path(args.out, "result.json").write_text(
            render.dumps({"case_id": None, "status": "failed", "error": exc.code,
                          "message": exc.message, "detail": exc.detail}), encoding="utf-8")
        print(json.dumps({"status": "error", "code": exc.code, "message": exc.message},
                         ensure_ascii=False))
        return 3
    bundle = {
        "case_id": project["case_id"],
        "main_name": project["main_name"],
        "lines": len(project["main_tex"].splitlines()),
        "bib_lines": len(project["bib_text"].splitlines()),
        "log_lines": len(project["log_text"].splitlines()),
        "template": project["template"],
        "language": project["language"],
        "contract": list(project["contract"]),
        "notes": project["notes"],
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "analysis.json").write_text(render.dumps(bundle), encoding="utf-8")
    print(json.dumps({"status": "prepared", "case_id": project["case_id"],
                      "lines": bundle["lines"], "out": str(out)}, ensure_ascii=False))
    return 0


def cmd_finish(args):
    try:
        project = io_case.load(args.case, work_dir=args.work or (Path(args.out) / "work"))
    except io_case.CaseError as exc:
        Path(args.out).mkdir(parents=True, exist_ok=True)
        Path(args.out, "result.json").write_text(
            render.dumps({"case_id": None, "status": "failed", "error": exc.code,
                          "message": exc.message, "detail": exc.detail}), encoding="utf-8")
        print(json.dumps({"status": "error", "code": exc.code, "message": exc.message},
                         ensure_ascii=False))
        return 3
    outcome = report.run(project, args.out, _options(args))
    result = outcome["result"]
    print(json.dumps({"case_id": result["case_id"], "status": result["status"],
                      "checks": result["checks"], "fixes": result["fixes"],
                      "errors": result["errors"], "warnings": result["warnings"],
                      "compiled": result["compile"]["status"] != "unavailable", "out": str(args.out)},
                     ensure_ascii=False))
    return EXIT.get(result["status"], 1)


def cmd_check(args):
    out = Path(args.out)
    problems = []
    need = ["main.tex", "build_report.md", "checks.json", "errors.json", "compile.json",
            "fixes.jsonl", "sources.json", "uncertainty.json", "result.json", "qa.md"]
    for name in need:
        if not (out / name).is_file():
            problems.append("缺文件：%s" % name)
    result = {}
    if (out / "result.json").is_file():
        try:
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        except Exception as exc:
            problems.append("result.json 解析失败：%s" % exc)
    if result:
        if result.get("status") not in ("pass", "warn", "fail"):
            problems.append("status 非法：%s" % result.get("status"))
        if not result.get("case_id"):
            problems.append("result.json 缺 case_id")
        if result.get("contract_fields_unmapped"):
            problems.append("未映射契约字段：%s" % result["contract_fields_unmapped"])
    print(json.dumps({"ok": not problems, "problems": problems, "status": result.get("status")},
                     ensure_ascii=False))
    return 0 if not problems else 2


def main(argv=None):
    parser = argparse.ArgumentParser(prog="latex-build", description="LaTeX 写作与编译 skill")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "finish"):
        p = sub.add_parser(name)
        p.add_argument("--case", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--work", default="")
        p.add_argument("--compiler", default=None)
        p.add_argument("--max-passes", type=int, default=4)
        p.add_argument("--no-compile", action="store_true")
        p.add_argument("--fix", action="append", default=None,
                       help="limit repairs: duplicate_label / cite_case / close_env")
        p.set_defaults(func=cmd_prepare if name == "prepare" else cmd_finish)
    p = sub.add_parser("check")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_check)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
