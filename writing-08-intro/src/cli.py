"""Command line entry point.

    python src/cli.py prepare --case /input/case.json --out /app/work
    python src/cli.py finish  --case /input/case.json --out /app/output [--intro intro.json]

`prepare` reads the paper material and the reference library, writes the inventory, the reference
list and `intro.template.json` — the skeleton to fill. `finish` validates the filled structure,
renders the four-part introduction, formats citations in the requested style and runs the checks.
Exit codes: 0 pass or warn, 1 warn under --strict, 2 fail, 3 unusable input.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import checks  # noqa: E402
import cites  # noqa: E402
import io_case  # noqa: E402
import lint  # noqa: E402
import model  # noqa: E402
import render  # noqa: E402
import report  # noqa: E402
import schema  # noqa: E402
import styles  # noqa: E402
from util import read_json, write_json, write_text  # noqa: E402

TEMPLATE = {
    "language": "",
    "title": "",
    "background": [
        {"text": "", "refs": [], "kind": "evidence"}
    ],
    "groups": [
        {"dimension": "方法路线", "name": "", "comparison": "",
         "works": [{"ref": "", "problem": "", "method": "", "data": "", "finding": "", "limitation": "",
                    "text": ""}]}
    ],
    "gap": {"text": "", "from": [], "type": "common_limitation"},
    "contributions": [{"text": "", "evidence": [], "refs": []}],
}


def _default_out():
    if os.environ.get("OUTPUT_DIR"):
        return os.environ["OUTPUT_DIR"]
    return "/app/output" if Path("/app").exists() else "out"


def _inventory(paper):
    numbers = []
    seen = set()
    for num in lint.numbers(paper):
        key = num["raw"]
        if key in seen:
            continue
        seen.add(key)
        idx = paper.find(num["value"])
        numbers.append({"value": num["raw"], "context": paper[max(0, idx - 40):idx + 40].replace("\n", " ")})
    anchors = []
    for kind, pattern in (("fig", r"(?:fig(?:ure)?\.?|图)\s*(\w+)"),
                          ("tab", r"(?:tab(?:le)?\.?|表)\s*(\w+)"),
                          ("sec", r"(?:sec(?:tion)?\.?|节|§)\s*(\d+(?:\.\d+)*)")):
        for m in re.finditer(pattern, paper, re.I):
            anchors.append("%s:%s" % (kind, m.group(1)))
    headings = [line.strip("# \t") for line in paper.splitlines() if line.strip().startswith("#")]
    return {"numbers": numbers[:60], "anchors": sorted(set(anchors)), "headings": headings[:30],
            "chars": len(paper)}


def _refs_table(library):
    rows = []
    for rec in library:
        rows.append({
            "id": rec["id"], "cite": " ".join(filter(None, ["[@%s]" % rec["id"]])),
            "authors": model.authors_text(rec, limit=3), "year": model.year_of(rec),
            "title": rec.get("title", ""), "container": rec.get("container", ""),
            "doi": rec.get("doi", ""),
        })
    return rows


def cmd_prepare(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    case = io_case.load(args.case, args.task)
    inv = _inventory(case["paper"])
    write_json(out / "materials-inventory.json", inv)
    write_json(out / "refs.json", {"records": _refs_table(case["library"]),
                                   "format": case["library_format"], "source": case["library_path"],
                                   "warnings": ([] if case["library"] else ["empty_library"])})
    template = dict(TEMPLATE)
    template["language"] = case["language"]
    write_json(out / "intro.template.json", template)

    lines = ["# 引言写作工作表", "",
             "案例 `%s`｜材料 %d 字｜文献 %d 条｜目标语言 %s｜引用格式 %s" % (
                 case["case_id"], inv["chars"], len(case["library"]), case["language"], case["style"]),
             "", "## 材料里可核对的锚点", "",
             "- 图表/章节：%s" % ("、".join(inv["anchors"][:20]) or "（未识别）"),
             "- 数值（前 20 个）：%s" % ("、".join(n["value"] for n in inv["numbers"][:20]) or "（无）"),
             "", "## 文献库（引用写作 `[@id]`）", "",
             "| id | 作者 | 年份 | 题名 |", "|---|---|---|---|"]
    for row in _refs_table(case["library"]):
        lines.append("| `%s` | %s | %s | %s |" % (row["id"], row["authors"] or "-", row["year"],
                                                 (row["title"] or "")[:60]))
    if not case["library"]:
        lines.append("| - | - | - | （未提供文献库，finish 将以 partial 状态降级运行） |")
    lines += ["", "## 填写要点", "",
              "1. `background` 每段要指向具体问题；有出处写 `refs`，纯属作者判断写 `kind: \"author\"`。",
              "2. `groups` 至少两组，每组写 `dimension` 与 `comparison`；`works` 填 problem/method/data/finding/limitation。",
              "3. `gap.from` 列出推出空白的文献 id，且这些文献必须出现在 `groups` 里。",
              "4. `contributions[].evidence` 用 `fig:2`/`tab:1`/`sec:3.2`，数值必须能在材料中找到。",
              "5. 正文中的引用写成 `[@r001]`，处理时按目标格式渲染成 `[1]` 或 `(Zhang et al., 2020)`。",
              "", "填好后运行 `python src/cli.py finish --case ... --out ... --intro intro.json`。"]
    write_text(out / "worksheet.md", "\n".join(lines) + "\n")
    print(json.dumps({"case_id": case["case_id"], "paper_chars": inv["chars"],
                      "records": len(case["library"]), "anchors": len(inv["anchors"]),
                      "numbers": len(inv["numbers"]), "style": case["style"],
                      "warnings": ([] if case["library"] else ["empty_library"])}, ensure_ascii=False))
    return 0


def _resolve_intro(case, args, out):
    if args.intro and Path(args.intro).is_file():
        return json.loads(Path(args.intro).read_text(encoding="utf-8-sig")), args.intro
    if case.get("intro"):
        return case["intro"], case.get("intro_path")
    candidate = Path(out) / "intro.json"
    if candidate.is_file():
        return json.loads(candidate.read_text(encoding="utf-8-sig")), str(candidate)
    raise io_case.CaseError("no_intro", "没有可用的引言结构（intro.json）",
                            {"hint": "先运行 prepare 生成 intro.template.json，填写后用 --intro 传入"})


def _run(args):
    out = Path(args.out)
    case = io_case.load(args.case, args.task)
    intro, intro_path = _resolve_intro(case, args, out)
    case["intro_path"] = intro_path

    doc, errors, s_warnings = schema.normalize(intro, case["library"], case["language"])
    if not case["library"]:
        s_warnings.append({"path": "library", "issue": "文献库为空，已降级为 partial 模式输出"})
    language = doc["language"] if intro.get("language") else case["language"]
    doc["language"] = language
    index = schema.ref_index(case["library"])
    ids = cites.order(doc, index)
    numbers = cites.numbers_from_order(ids)
    bibliography_lines, _bib_warn = render.bibliography(case["library"], ids, case["style"],
                                                        numbers, language)

    check_result = checks.run(doc, case["library"], case["paper"], errors, s_warnings, language, case["style"])
    intro_lines, units = render.build_intro(doc, index, case["library"], case["style"], numbers, language)

    result = report.write_all(out, case, doc, case, check_result, units, bibliography_lines,
                              numbers, errors, intro_lines=intro_lines)
    print(json.dumps({"case_id": case["case_id"], "status": result["status"],
                      "groups": check_result["stats"]["groups"], "works": check_result["stats"]["works"],
                      "refs_cited": check_result["stats"]["refs_cited"],
                      "blocking": len(check_result["blocking"]),
                      "warnings": len(check_result["warnings"]), "out": str(out)}, ensure_ascii=False))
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
    intro, _ = _resolve_intro(case, args, Path(args.out))
    doc, errors, s_warnings = schema.normalize(intro, case["library"], case["language"])
    result = checks.run(doc, case["library"], case["paper"], errors, s_warnings, doc["language"], case["style"])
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
    parser = argparse.ArgumentParser(description="Introduction and related-work writer")
    parser.add_argument("command", choices=["prepare", "finish", "check"])
    parser.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    parser.add_argument("--task", default=None)
    parser.add_argument("--out", default=_default_out())
    parser.add_argument("--intro", default=None)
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
        contract, unmapped = {}, []
        case_id = None
        try:
            case_p = Path(args.case)
            raw = json.loads(case_p.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                case_id = str(raw.get("case_id") or raw.get("id") or case_p.stem)
                for key in ("output_contract", "outputs_contract", "deliverables", "outputs"):
                    if isinstance(raw.get(key), dict):
                        contract = raw[key]
                        unmapped = list(contract)
                        break
        except (OSError, json.JSONDecodeError):
            if args.case and Path(args.case).exists():
                case_id = Path(args.case).stem
        write_json(out / "result.json", {
            "case_id": case_id, "status": "failed",
            "error": {"code": exc.code, "message": str(exc), "detail": exc.detail},
            "introduction": None, "contract_fields": {}, "contract_fields_unmapped": unmapped,
            "limits": ["输入或结构不可用，未产出引言。"],
        })
        print("case error: %s (%s)" % (exc, exc.code), file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
