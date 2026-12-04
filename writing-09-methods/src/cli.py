"""Command line: prepare (extract + worksheet), finish (render + check), check (checks only)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import align
import checks
import extract
import gaps
import io_case
import render
import report
import util

EXIT = {"pass": 0, "warn": 0, "fail": 2}


def _load(case_path):
    return io_case.load(case_path)


def _merge(base, given):
    """Author-edited elements override extracted ones key by key; lists are replaced wholesale."""
    if not isinstance(given, dict):
        return base
    merged = dict(base)
    for key, value in given.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            inner = dict(merged[key])
            inner.update(value)
            merged[key] = inner
        else:
            merged[key] = value
    return merged


def _elements(case, elements_path=None):
    elements, errors, _notes = extract.extract(case["sources"], case.get("draft") or "")
    if elements_path:
        given = util.read_json(elements_path)
        elements = _merge(elements, given)
    return elements, errors


def _render_and_check(case, elements, errors, out_dir, language=None, methods_path="",
                      elements_path=""):
    language = language or case["language"]
    change_records = []
    if elements_path:
        change_records.append({"action": "elements_override", "path": str(elements_path)})
    authored_text = None
    if methods_path:
        mp = Path(methods_path)
        if mp.is_file():
            authored_text = util.read_text(mp)
            change_records.append({"action": "authored_methods", "path": str(mp)})
    align_target = authored_text if authored_text is not None else (case.get("draft") or "")
    align_rows, align_summary = align.align(align_target, elements)
    raw_gaps = gaps.build(elements, align_rows, language)
    ds_lines = render.dataset_table(elements, language)
    bl_lines = render.baseline_table(elements, language)
    gap_rows = report.merge_gaps(raw_gaps, align_rows, ds_lines, bl_lines, language)
    if authored_text is not None:
        section_lines = authored_text.splitlines()
        section_text = authored_text
        claims = []
    else:
        section_lines, claims = render.render_section(elements, gap_rows, language, align_rows)
        section_text = "\n".join(section_lines)
    result = checks.run(elements, gap_rows, align_rows, align_summary, section_text, language)
    payload = report.write_all(out_dir, case, elements, gap_rows, align_rows, align_summary,
                               result, section_lines, claims, language,
                               ds_lines=ds_lines, bl_lines=bl_lines,
                               change_records=change_records)
    return payload, result, gap_rows, align_rows, elements, errors


def cmd_prepare(args):
    case = _load(args.case)
    language = args.language or case["language"]
    elements, errors = _elements(case)
    align_rows, align_summary = align.align(case.get("draft") or "", elements)
    raw_gaps = gaps.build(elements, align_rows, language)
    ds_lines = render.dataset_table(elements, language)
    bl_lines = render.baseline_table(elements, language)
    gap_rows = report.merge_gaps(raw_gaps, align_rows, ds_lines, bl_lines, language)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    util.write_json(out / "elements.json", elements)
    util.write_json(out / "materials-inventory.json", {
        "case_id": case["case_id"], "language": language,
        "draft_chars": len(case.get("draft") or ""),
        "task_chars": len(case.get("task_text") or case.get("task") or ""),
        "materials": [{"name": s["name"], "kind": s["kind"], "chars": len(s["text"]),
                       "status": s["status"]} for s in case["sources"]],
        "parsed": {"params": len(elements.get("params") or {}),
                   "steps": len(elements.get("steps") or []),
                   "baselines": len(elements.get("baselines") or []),
                   "conflicts": len(elements.get("conflicts") or [])},
        "errors": errors,
    })
    util.write_text(out / "worksheet.md", _worksheet(case, elements, gap_rows, align_rows))
    print(json.dumps({"case_id": case["case_id"], "stage": "prepare",
                      "params": len(elements.get("params") or {}),
                      "steps": len(elements.get("steps") or []),
                      "gaps": len(gap_rows), "out": str(out)}, ensure_ascii=False))
    return 0


def _worksheet(case, elements, gap_rows, align_rows):
    zh = case["language"] == "zh"
    lines = ["# %s" % ("填写要点" if zh else "Worksheet"), "",
             ("- 案例：%s" if zh else "- Case: %s") % case["case_id"],
             ("- 材料：%s" if zh else "- Materials: %s") % ", ".join("%s(%s)" % (s["name"], s["kind"]) for s in case["sources"]),
             ("- 底稿：%d 字符" if zh else "- Draft: %d chars") % len(case.get("draft") or ""), "",
             "## %s" % ("已抽取参数" if zh else "Extracted parameters"), ""]
    for key, entries in sorted((elements.get("params") or {}).items())[:40]:
        shown = ("；" if zh else "; ").join("%s (%s:%s)" % (e.get("value"), e.get("source"), e.get("line")) for e in entries)
        lines.append("- `%s` = %s" % (key, shown))
    lines += ["", "## %s" % ("待补要素" if zh else "Missing elements"), ""]
    for gap in gap_rows[:30]:
        if zh:
            lines.append("- **%s**：%s（%s）" % (gap["item"], gap["question"], gap.get("where", "")))
        else:
            lines.append("- **%s**: %s (%s)" % (gap["item"], gap["question"], gap.get("where", "")))
    lines += ["", "## %s" % ("底稿数值" if zh else "Draft numbers"), ""]
    for row in align_rows[:30]:
        if zh:
            lines.append("- %s → %s（%s）" % (row["raw"], row["status"], row["source"] or "—"))
        else:
            lines.append("- %s -> %s (%s)" % (row["raw"], row["status"], row["source"] or "—"))
    return "\n".join(lines) + "\n"


def cmd_finish(args):
    case = _load(args.case)
    elements, errors = _elements(case, args.elements)
    payload, result, gap_rows, align_rows, elements, errors = _render_and_check(
        case, elements, errors, args.out, args.language,
        methods_path=args.methods, elements_path=args.elements)
    code = EXIT.get(result["status"], 2)
    if args.strict and result["status"] == "warn":
        code = 1
    print(json.dumps({"case_id": case["case_id"], "status": result["status"],
                      "params": result["stats"]["params"], "steps": result["stats"]["steps"],
                      "gaps": len(gap_rows), "blocking": len(result["blocking"]),
                      "warnings": len(result["warnings"]), "out": args.out}, ensure_ascii=False))
    return code


def cmd_check(args):
    case = _load(args.case)
    elements, errors = _elements(case, args.elements)
    language = args.language or case["language"]
    authored_text = None
    if getattr(args, "methods", "") and Path(args.methods).is_file():
        authored_text = util.read_text(args.methods)
    align_target = authored_text if authored_text is not None else (case.get("draft") or "")
    align_rows, align_summary = align.align(align_target, elements)
    raw_gaps = gaps.build(elements, align_rows, language)
    ds_lines = render.dataset_table(elements, language)
    bl_lines = render.baseline_table(elements, language)
    gap_rows = report.merge_gaps(raw_gaps, align_rows, ds_lines, bl_lines, language)
    if authored_text is not None:
        section_text = authored_text
    else:
        section_lines, _claims = render.render_section(elements, gap_rows, language, align_rows)
        section_text = "\n".join(section_lines)
    result = checks.run(elements, gap_rows, align_rows, align_summary, section_text, language)
    print(json.dumps({"case_id": case["case_id"], "status": result["status"],
                      "blocking": [b["id"] for b in result["blocking"]],
                      "warnings": [w["id"] for w in result["warnings"]]}, ensure_ascii=False))
    return EXIT.get(result["status"], 2)


def _infer_case_id(case_path, detail):
    if isinstance(detail, dict) and detail.get("case_id"):
        return str(detail["case_id"])
    try:
        p = Path(case_path)
        if p.is_file():
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and (raw.get("case_id") or raw.get("id")):
                return str(raw.get("case_id") or raw.get("id"))
        return p.stem
    except Exception:
        return Path(str(case_path)).stem if case_path else ""


def main(argv=None):
    parser = argparse.ArgumentParser(prog="methods-section")
    sub = parser.add_subparsers(dest="command")

    for name in ("prepare", "finish", "check"):
        p = sub.add_parser(name)
        p.add_argument("--case", required=True)
        p.add_argument("--out", default="output")
        p.add_argument("--elements", default="")
        p.add_argument("--language", default="")
        if name in ("finish", "check"):
            p.add_argument("--methods", default="")
        if name == "finish":
            p.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 3
    try:
        if args.command == "prepare":
            return cmd_prepare(args)
        if args.command == "finish":
            return cmd_finish(args)
        return cmd_check(args)
    except io_case.CaseError as exc:
        case_id = _infer_case_id(getattr(args, "case", ""), exc.detail)
        payload = {
            "case_id": case_id,
            "status": "failed",
            "error": {"code": exc.code, "message": str(exc), "detail": exc.detail},
            "sources": [],
            "uncertainty": [],
            "change_records": [],
        }
        out_dir = getattr(args, "out", "")
        if out_dir and args.command in ("prepare", "finish"):
            out_path = Path(out_dir) / "result.json"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            util.write_json(out_path, payload)
        print(json.dumps(payload, ensure_ascii=False))
        return 3


if __name__ == "__main__":
    sys.exit(main())
