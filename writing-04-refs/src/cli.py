"""Command line entry point.

    python src/cli.py prepare --case /input/case.json --out /app/output
    python src/cli.py finish  --case /input/case.json --out /app/output [--merges merges.json]

`prepare` parses the manuscript and the library, resolves every citation and lists duplicate
clusters; it writes no manuscript. `finish` merges duplicates, renumbers numeric citations by first
appearance, formats the bibliography and runs the checks. Exit codes: 0 pass or warn, 1 warn under
--strict, 2 fail, 3 unusable input.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check  # noqa: E402
import cite  # noqa: E402
import dedupe  # noqa: E402
import io_case  # noqa: E402
import model  # noqa: E402
import renumber  # noqa: E402
import report  # noqa: E402
import styles  # noqa: E402
from util import read_json, write_json, write_text  # noqa: E402


def _default_out():
    if os.environ.get("OUTPUT_DIR"):
        return os.environ["OUTPUT_DIR"]
    return "/app/output" if Path("/app").parent.exists() else "out"


def _dedupe(analysis):
    clusters, review, pairs = dedupe.cluster(analysis["library"])
    return clusters, review, pairs, dedupe.stats(clusters, review, pairs)


def _worksheet(analysis, occurrences, clusters, review, summary, dedupe_stats):
    lines = ["# 引用整理工作表", "",
             "案例 `%s`｜目标格式 %s｜正文 %d 字｜引用 %d 处｜文献条目 %d 条" % (
                 analysis["case_id"], analysis["style"], len(analysis["text"]),
                 len(occurrences), len(analysis["library"])), "",
             "## 正文引用", "",
             "| 句 | 原文 | 形式 | 解析结果 | 状态 |", "|---|---|---|---|---|"]
    for occ in occurrences[:120]:
        lines.append("| %s | `%s` | %s | %s | %s |" % (
            occ["unit_id"], occ["raw"], occ["form"], ", ".join(occ.get("resolved") or []) or "-",
            occ["status"]))
    lines += ["", "## 重复候选（%d 簇，%d 待确认）" % (dedupe_stats["merged_clusters"],
                                                  dedupe_stats["review"]), ""]
    for c in clusters:
        if len(c["record_ids"]) > 1:
            lines.append("- %s: %s（保留 %s；依据 %s；置信度 %.2f%s）" % (
                c["cluster_id"], ", ".join(c["record_ids"]), c["keep"], ",".join(c["basis"]),
                c["confidence"], "；待确认" if c["review"] else ""))
    write_text(Path(analysis["out"]) / "worksheet.md", "\n".join(lines) + "\n")


def cmd_prepare(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    case = io_case.load(args.case, args.task)
    case["out"] = str(out)
    occurrences = cite.resolve(case["occurrences"], case["library"])
    clusters, review, pairs, dstats = _dedupe(case)

    write_json(out / "library.json", {
        "format": case["library_format"], "source": case["library_path"],
        "records": case["library"], "errors": case["parse_errors"],
        "stats": {"records": len(case["library"]),
                  "with_doi": sum(1 for r in case["library"] if r.get("doi")),
                  "warnings": sum(1 for r in case["library"] if r.get("warnings"))},
    })
    write_json(out / "dedupe.json", {"clusters": clusters, "review": review, "pairs": pairs,
                                     "stats": dstats})
    write_json(out / "citations.json", {"summary": cite.summary(occurrences),
                                        "occurrences": occurrences})
    write_json(out / "case-summary.json", {
        "case_id": case["case_id"], "style": case["style"], "language": case["language"],
        "format": case["format"], "text_field": case["text_path"],
        "library_field": case["library_path"], "library_format": case["library_format"],
        "contract": case["contract"], "stats": cite.summary(occurrences),
        "dedupe": dstats,
    })
    _worksheet(case, occurrences, clusters, review, cite.summary(occurrences), dstats)
    print(json.dumps({"case_id": case["case_id"], "records": len(case["library"]),
                      "occurrences": len(occurrences), "citations": cite.summary(occurrences),
                      "dedupe": dstats}, ensure_ascii=False))
    return 0


def _apply_decisions(clusters, path):
    decisions = {}
    if path and Path(path).is_file():
        data = read_json(path)
        if isinstance(data, dict):
            decisions = {str(k): str(v) for k, v in data.items() if str(v) in ("merge", "split")}
    return decisions


def _run(args):
    case = io_case.load(args.case, args.task)
    clusters, review, pairs, dstats = _dedupe(case)
    decisions = _apply_decisions(clusters, args.merges)
    library, mapping = dedupe.apply_clusters(case["library"], clusters, decisions)
    occurrences = cite.resolve(case["occurrences"], case["library"], mapping=mapping)

    style = case["style"]
    info = styles.STYLES[style]
    numbers, changes, skipped = renumber.plan(occurrences, style, info["system"] == "numeric",
                                              library=library)
    manuscript = renumber.rewrite(case["text"], occurrences)
    numbering_problems = renumber.verify_order(manuscript, occurrences)

    ordered = styles.sort_records(library, style)
    bibliography_lines, bib_warnings = styles.bibliography(
        ordered, style, numbers, {rid for occ in occurrences for rid in occ.get("resolved") or []})
    bibli_bib = report.bibtex(ordered, numbers)

    check_result = check.run(occurrences, library, numbers, numbering_problems,
                             info["system"], bibliography_lines)
    check_result["stats"]["bibliography"] = len(bibliography_lines)
    check_result["stats"]["bib_warnings"] = len(bib_warnings)

    result = report.write_all(Path(args.out), case, dict(case, library=library), manuscript,
                              bibliography_lines, bibli_bib, changes, check_result, clusters,
                              review, dstats, decisions, skipped, numbers, style)
    print(json.dumps({"case_id": case["case_id"], "status": result["status"],
                      "records": len(library), "numbers": len(numbers),
                      "changes": len(changes), "blocking": len(check_result["blocking"]),
                      "warnings": len(check_result["warnings"]),
                      "out": str(args.out)}, ensure_ascii=False))
    return _exit(result["status"], args.strict)


def _exit(status, strict=False):
    if status == "fail":
        return 2
    if status == "partial":
        return 1
    if status == "warn" and strict:
        return 1
    return 0


def cmd_finish(args):
    return _run(args)


def cmd_check(args):
    case = io_case.load(args.case, args.task)
    clusters, review, pairs, dstats = _dedupe(case)
    library, mapping = dedupe.apply_clusters(case["library"], clusters, _apply_decisions(clusters, args.merges))
    occurrences = cite.resolve(case["occurrences"], case["library"], mapping=mapping)
    numbers, changes, skipped = renumber.plan(
        occurrences, case["style"], styles.STYLES[case["style"]]["system"] == "numeric",
        library=library)
    manuscript = renumber.rewrite(case["text"], occurrences)
    problems = renumber.verify_order(manuscript, occurrences)
    cited = {rid for occ in occurrences for rid in occ.get("resolved") or []}
    lines, _ = styles.bibliography(styles.sort_records(library, case["style"]), case["style"],
                                   numbers, cited)
    result = check.run(occurrences, library, numbers, problems,
                       styles.STYLES[case["style"]]["system"], lines)
    print(json.dumps({"status": result["status"], "stats": result["stats"],
                      "blocking": result["blocking"][:8], "warnings": result["warnings"][:8]},
                     ensure_ascii=False, indent=1))
    return _exit(result["status"], args.strict)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="Reference and citation manager")
    parser.add_argument("command", choices=["prepare", "finish", "check"])
    parser.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    parser.add_argument("--task", default=None)
    parser.add_argument("--out", default=_default_out())
    parser.add_argument("--merges", default=None, help="JSON: {cluster_id: merge|split}")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            return cmd_prepare(args)
        if args.command == "check":
            return cmd_check(args)
        return cmd_finish(args)
    except io_case.CaseError as exc:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        contract, unmapped, case_id = {}, [], None
        try:
            raw = json.loads(Path(args.case).read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                case_id = raw.get("case_id") or raw.get("id")
                for key in ("output_contract", "outputs_contract", "deliverables", "outputs"):
                    if isinstance(raw.get(key), dict):
                        contract = raw[key]
                        unmapped = list(contract)
                        break
        except (OSError, json.JSONDecodeError):
            pass
        write_json(out / "result.json", {
            "case_id": case_id, "status": "failed",
            "error": {"code": exc.code, "message": str(exc), "detail": exc.detail},
            "manuscript": None, "bibliography": None, "change_log": None,
            "contract_fields": {}, "contract_fields_unmapped": unmapped,
            "limits": ["输入不可用，未产出稿件与文献表。"],
        })
        print("case error: %s (%s)" % (exc, exc.code), file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
