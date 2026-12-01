"""Command line entry point.

    python src/cli.py prepare --case /input/case.json --out /app/output
    python src/cli.py report  --case /input/case.json --edits edits.jsonl --out /app/output

`prepare` writes the work sheet, the lint findings and the draft glossary. The agent edits
`edits.jsonl`, then `report` applies the edits, verifies them and writes the deliverables. Exit
codes: 0 pass, 1 warnings, 2 verification failure, 3 unusable input.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import diagnose  # noqa: E402
import edits as edit_mod  # noqa: E402
import glossary as gloss  # noqa: E402
import io_case  # noqa: E402
import report  # noqa: E402
import units as unit_mod  # noqa: E402
import verify  # noqa: E402
from protect import find_spans  # noqa: E402
from util import write_json, write_text  # noqa: E402


def _default_out():
    if os.environ.get("OUTPUT_DIR"):
        return os.environ["OUTPUT_DIR"]
    if Path("/app/output").parent.exists():
        return "/app/output"
    return "out"


def _dump_units(out_dir, case):
    payload = {
        "case_id": case["case_id"],
        "format": case["format"],
        "language": case["language"],
        "target_language": case["target_language"],
        "genre": case["genre"],
        "blocks": case["doc"]["blocks"],
        "units": case["doc"]["units"],
        "stats": case["doc"]["stats"],
    }
    write_json(Path(out_dir) / "units.json", payload)


def _dump_diagnose(out_dir, issues, summary):
    write_json(Path(out_dir) / "diagnose.json", {"summary": summary, "issues": issues})


def _protected(out_dir, doc):
    payload = {"units": {u["unit_id"]: find_spans(u["text"]) for u in doc["units"]}}
    totals = {}
    for spans in payload["units"].values():
        for span in spans:
            totals[span["kind"]] = totals.get(span["kind"], 0) + 1
    payload["totals"] = totals
    write_json(Path(out_dir) / "protected.json", payload)


def _template(out_dir, doc):
    unit = doc["units"][0]["unit_id"] if doc["units"] else "p01s01"
    text = doc["units"][0]["text"] if doc["units"] else ""
    lines = [
        "// edits.jsonl —— 每行一条最小修改；before 必须出现在原句，after 必须出现在改后句。",
        "// 删除本文件中的注释行后使用；kind 取 grammar/terminology/register/clarity/hedge/structure/format/translation/number/citation。",
        json.dumps({
            "unit_id": unit, "kind": "grammar",
            "before": text[:40], "after": text[:40],
            "reason": "示例：说明改了什么、为什么改、语义为什么不变",
            "hedge_change": "kept",
        }, ensure_ascii=False),
    ]
    write_text(Path(out_dir) / "edits.template.jsonl", "\n".join(lines) + "\n")


def cmd_prepare(args):
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case = io_case.load(args.case, args.task)
    doc = case["doc"]
    issues = diagnose.run(doc["units"], case["language"])
    summary = diagnose.summarize(issues, doc["units"])
    glossary = gloss.build(doc["units"], case["terms"])
    violations = gloss.evaluate(doc["units"], glossary)
    glossary["violations"] = violations
    glossary["stats"] = gloss.stats(glossary, violations)

    _dump_units(out_dir, case)
    _dump_diagnose(out_dir, issues, summary)
    _protected(out_dir, doc)
    write_json(out_dir / "glossary.json", glossary)
    _template(out_dir, doc)
    write_json(out_dir / "case-summary.json", {
        "case_id": case["case_id"], "genre": case["genre"], "audience": case["audience"],
        "language": case["language"], "target_language": case["target_language"],
        "format": case["format"], "text_field": case["text_path"],
        "other_text_fields": case["other_text_paths"], "contract": case["contract"],
        "terms": case["terms"], "term_conflicts": case["term_conflicts"],
        "stats": doc["stats"], "diagnose": summary,
        "glossary_stats": glossary["stats"],
    })

    total = max(1, (len(doc["units"]) + args.batch_size - 1) // args.batch_size)
    for i in range(total):
        chunk = doc["units"][i * args.batch_size:(i + 1) * args.batch_size]
        report.write_worksheet(out_dir, case, doc, issues, chunk, i + 1, total, violations)

    print("prepared case=%s units=%d issues=%d hard=%d glossary=%d/%d sheet_batches=%d" % (
        case["case_id"], len(doc["units"]), len(issues), summary["hard"],
        len(glossary["concepts"]), len(violations), total))
    return 0


def _load_all(args):
    case = io_case.load(args.case, args.task)
    doc = case["doc"]
    issues = diagnose.run(doc["units"], case["language"])
    summary = diagnose.summarize(issues, doc["units"])
    glossary = gloss.build(doc["units"], case["terms"])
    term_before = gloss.evaluate(doc["units"], glossary)
    return case, doc, issues, summary, glossary, term_before


def cmd_report(args):
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case, doc, issues, lint_before, glossary, term_before = _load_all(args)

    if args.revised:
        revised_text = Path(args.revised).read_text(encoding="utf-8-sig")
        rows, parse_errors = edit_mod.diff_units(doc, revised_text)
        rejected = parse_errors
    else:
        rows, parse_errors = edit_mod.load(args.edits, doc)
        rejected = list(parse_errors)

    texts, applied, apply_rejected = edit_mod.apply(doc, rows)
    rejected.extend(apply_rejected)
    revised = edit_mod.revised_units(doc, texts)
    polished = unit_mod.rebuild(doc, texts)

    verification = verify.run(doc, revised, rows, applied, rejected, glossary, {
        "language": case["language"],
        "target_language": case["target_language"],
        "format": case["format"],
        "term_before": term_before,
        "lint_before": lint_before,
        "out_dir": str(out_dir),
    })
    verification["coverage"] = edit_mod.coverage(doc, texts)
    if not applied:
        verification["status"] = "partial"
        verification["warnings"].append({
            "check": "no_edits", "unit_id": "-",
            "detail": "没有收到任何修改条目，输出的 polished 文件与原文一致"})

    payload = report.write_all(out_dir, case, doc, revised, applied, rejected, glossary,
                               term_before, verification, polished)
    _dump_units(out_dir, case)
    _dump_diagnose(out_dir, issues, lint_before)
    _protected(out_dir, doc)

    print(json.dumps({
        "case_id": case["case_id"], "status": payload["status"],
        "edits": len(applied), "rejected": len(rejected),
        "blocking": len(verification["blocking"]), "warnings": len(verification["warnings"]),
        "hard": "%d->%d" % (verification["stats"]["hard_before"], verification["stats"]["hard_after"]),
        "ops": verification["stats"]["ops_by_kind"],
        "out": str(out_dir),
    }, ensure_ascii=False))
    return _exit_code(verification["status"], args.strict)


def _exit_code(status, strict=False):
    """pass/warn are usable deliverables (0); partial means incomplete (1); fail means broken (2)."""
    if status == "fail":
        return 2
    if status == "partial":
        return 1
    if status == "warn" and strict:
        return 1
    return 0


def cmd_verify(args):
    out_dir = Path(args.out)
    case, doc, issues, lint_before, glossary, term_before = _load_all(args)
    rows, parse_errors = edit_mod.load(args.edits, doc)
    rejected = list(parse_errors)
    texts, applied, apply_rejected = edit_mod.apply(doc, rows)
    rejected.extend(apply_rejected)
    revised = edit_mod.revised_units(doc, texts)
    verification = verify.run(doc, revised, rows, applied, rejected, glossary, {
        "language": case["language"], "target_language": case["target_language"],
        "format": case["format"], "term_before": term_before, "lint_before": lint_before,
        "out_dir": str(out_dir),
    })
    print(json.dumps({"status": verification["status"],
                      "blocking": verification["blocking"][:10],
                      "warnings": verification["warnings"][:10]}, ensure_ascii=False, indent=1))
    return _exit_code(verification["status"], args.strict)


def cmd_check(args):
    case = io_case.load(args.case, args.task)
    rows, errors = edit_mod.load(args.edits, case["doc"])
    print(json.dumps({"rows": len(rows), "errors": errors}, ensure_ascii=False, indent=1))
    return 0 if not errors else 2


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="Academic language polish skill")
    parser.add_argument("command", choices=["prepare", "report", "verify", "check"])
    parser.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    parser.add_argument("--task", default=None)
    parser.add_argument("--edits", default="edits.jsonl")
    parser.add_argument("--revised", default=None, help="整稿改后文本（无逐条记录时的回退路径）")
    parser.add_argument("--out", default=_default_out())
    parser.add_argument("--batch-size", type=int, default=60)
    parser.add_argument("--strict", action="store_true", help="提醒项也返回非零退出码")
    args = parser.parse_args(argv)

    try:
        if args.command == "prepare":
            return cmd_prepare(args)
        if args.command == "report":
            return cmd_report(args)
        if args.command == "verify":
            return cmd_verify(args)
        return cmd_check(args)
    except io_case.CaseError as exc:
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        case_id, unmapped = None, []
        try:
            raw = json.loads(Path(args.case).read_text(encoding="utf-8-sig"))
            case_id = raw.get("case_id") or raw.get("id")
            for key in ("output_contract", "outputs_contract", "deliverables", "outputs"):
                if isinstance(raw.get(key), dict):
                    unmapped = list(raw[key])
                    break
        except (OSError, json.JSONDecodeError):
            pass
        write_json(out_dir / "result.json", {
            "case_id": case_id, "status": "failed",
            "error": {"code": exc.code, "message": str(exc), "detail": exc.detail},
            "polished_text": None, "change_log": None,
            "contract_fields": {}, "contract_fields_unmapped": unmapped,
            "limits": ["输入不可用，未产出润色文本；以上为 case.json 中声明的全部 contract 字段。"],
        })
        print("case error: %s (%s)" % (exc, exc.code), file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
