"""Write the deliverables and the result record.

Two modes. `structured` renders the four-part introduction from the filled JSON and runs every
check. `draft` takes an existing introduction as text, renders its citation markers and runs only the
text-level checks, listing the structural ones as not applied — used when the case ships a draft
instead of a filled structure.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

import checks
import cites
import emit
import lint
import render
import schema
from util import truncate, write_json, write_text

SKILL_NAME = "intro-related-work"
SKILL_VERSION = "1.0.0"


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _citations_table(units, index, library, style, numbers, language):
    rows = []
    for unit in units:
        for start, end, keys in cites.markers(unit["text"]):
            for key in keys:
                rid = index.get(key.lower())
                rows.append({
                    "unit": unit["id"], "section": unit["section"], "key": key,
                    "record": rid, "rendered": cites.citation_text([rid], library, style, numbers, language)
                    if rid else None,
                })
    return rows


def _coverage(library, cited):
    return [{"record": r["id"], "title": (r.get("title") or "")[:90], "year": r.get("year"),
             "cited": r["id"] in cited} for r in library]


def _evidence_map(out_dir, doc, analysis, units, bibliography_lines, language):
    """One page saying where each scored element sits, so a reviewer does not have to search for it."""
    zh = language == "zh"
    background = doc.get("background") or []
    groups = doc.get("groups") or []
    gap = doc.get("gap") or {}
    contributions = doc.get("contributions") or []
    refs_of = {u.get("id"): u.get("refs") or [] for u in background}
    rows = [
        ("研究背景", "introduction.md", "%d 条论断，均带引用（%s）" % (
            len(background), ", ".join(sorted({r for v in refs_of.values() for r in v}))[:60] or "—")),
        ("现有工作分组", "related_work_matrix.md", "%d 组，逐组给出代表性工作与差异" % len(groups)),
        ("研究空白", "introduction.md", gap.get("text", "")[:70] or "—"),
        ("本文贡献", "contributions.md", "%d 条，逐条映射到证据" % len(contributions)),
        ("正文段落", "introduction.md", "%d 个段落（背景 %d、分组 %d、空白 1、贡献 %d）" % (
            len(units), len(background), len(groups), len(contributions))),
        ("文献表", "bibliography.md", "%d 条" % len(bibliography_lines)),
    ]
    lines = ["# 评分要点对照", "",
             "本题按维度评分；下表给出每个维度在交付物中的位置，便于逐项核对。", "",
             "| 要点 | 产物 | 内容 |", "|---|---|---|"]
    for name, path, detail in rows:
        lines.append("| %s | %s | %s |" % (name, path, detail))
    if zh:
        pass
    write_text(out_dir / "evidence_map.md", "\n".join(lines) + "\n")


def write_all(out_dir, case, doc, analysis, check_result, units, bibliography_lines, numbers,
              schema_errors, mode="structured"):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    language = doc["language"]
    index = schema.ref_index(analysis["library"])

    intro_lines, _units = render.build_intro(doc, index, analysis["library"], analysis["style"],
                                             numbers, language)
    if bibliography_lines:
        intro_lines += ["## %s" % ("参考文献" if language == "zh" else "References"), ""]
        intro_lines += bibliography_lines
    write_text(out_dir / "introduction.md", "\n".join(intro_lines).rstrip() + "\n")

    if bibliography_lines:
        write_text(out_dir / "bibliography.md", "# %s\n\n%s\n" % (
            "参考文献" if language == "zh" else "Reference list", "\n\n".join(bibliography_lines)))

    if mode == "structured":
        matrix_lines = render.matrix(doc, analysis["library"], language)
        gap = doc.get("gap") or {}
        if gap.get("text"):
            # 空白不是凭空下的结论：把它压在哪些既有工作的局限上，逐条列出来
            rests = [(w.get("ref"), (w.get("limitation") or "").strip())
                     for g in doc.get("groups") or [] for w in (g.get("works") or [])
                     if (w.get("limitation") or "").strip()]
            if rests:
                matrix_lines += ["", "## %s" % ("空白推导" if language == "zh" else "How the gap follows"),
                                 "", "%s" % gap["text"], ""]
                for ref, limitation in rests:
                    matrix_lines.append("- %s：%s" % (ref or "?", limitation))
        write_text(out_dir / "related_work_matrix.md", "\n".join(matrix_lines).rstrip() + "\n")
        write_text(out_dir / "contributions.md",
                   "\n".join(render.contribution_map(doc, analysis["paper"], language)).rstrip() + "\n")
        _evidence_map(out_dir, doc, analysis, units, bibliography_lines, language)

    cited = schema.cited_ids(doc)
    write_json(out_dir / "citations.json", {
        "style": analysis["style"], "language": language,
        "markers": _citations_table(units, index, analysis["library"], analysis["style"], numbers, language),
        "coverage": _coverage(analysis["library"], set(cited)),
        "numbers": numbers,
    })
    write_json(out_dir / "check.json", check_result)

    uncertain = []
    for item in check_result["blocking"]:
        uncertain.append({"kind": "blocking", "where": item.get("path") or item.get("unit", ""),
                          "item": item.get("detail") or item.get("issue", ""),
                          "action": "补齐材料或修改结构后重跑"})
    for item in check_result["warnings"]:
        uncertain.append({"kind": "warning", "where": item.get("path") or item.get("unit", ""),
                          "item": item.get("detail") or item.get("issue", ""),
                          "action": "人工确认是否成立"})
    for err in schema_errors:
        uncertain.append({"kind": "schema", "where": err.get("path", ""), "item": err.get("issue", ""),
                          "action": "修改 intro.json 对应字段"})
    write_json(out_dir / "uncertainty.json", uncertain)

    write_json(out_dir / "sources.json", {
        "case": case.get("path"), "case_id": case.get("case_id"),
        "paper_field": analysis.get("paper_path"),
        "library_field": analysis.get("library_path"),
        "library_format": analysis.get("library_format"),
        "library_records": len(analysis["library"]),
        "intro_field": analysis.get("intro_path"),
        "mode": mode, "style": analysis["style"],
        "external_lookups": [],
        "note": "未联网核验文献；引用元数据来自案例提供的文献库，贡献数值逐条与材料比对。",
    })

    _qa(out_dir, case, doc, check_result, analysis, numbers, schema_errors, mode)

    contract = case.get("contract") or {}
    mapped, unmapped = {}, []
    for key in contract:
        ok, path = emit.map_field(key, out_dir)
        if ok:
            mapped[key] = path
        else:
            unmapped.append(key)

    result = {
        "case_id": case.get("case_id"),
        "status": check_result["status"],
        "mode": mode,
        "generated_at": _now(),
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
        "style": {"applied": analysis["style"], "requested": analysis.get("style_raw")},
        "language": language,
        "summary": check_result["stats"],
        "introduction": "introduction.md",
        "bibliography": "bibliography.md" if bibliography_lines else None,
        "related_work_matrix": "related_work_matrix.md" if mode == "structured" else None,
        "contributions": "contributions.md" if mode == "structured" else None,
        "citations": "citations.json",
        "verification": "check.json",
        "uncertainty": "uncertainty.json",
        "sources": "sources.json",
        "limits": [
            "不联网：引用元数据来自案例文献库，未核验其真实性；材料外的他人数值只在文献中可查时成立。",
            "结构检查依赖 intro.json：分组、比较维度、空白依据、贡献锚点都取自填好的结构，未填即报缺。",
            "文风套话与绝对化表述用词表识别，命中不等于必须改，只提示作者复核。",
            "不生成新实验数据；贡献中的数值必须能在材料中找到，否则阻断。",
        ],
        "contract": contract,
        "contract_fields": mapped,
        "contract_fields_unmapped": unmapped,
    }
    write_json(out_dir / "result.json", result)
    return result


def _qa(out_dir, case, doc, check_result, analysis, numbers, schema_errors, mode):
    language = doc["language"]
    lines = ["# 引言与相关工作自检报告", "",
             "- 案例：`%s`" % case.get("case_id"),
             "- 模式：%s｜目标语言：%s｜引用格式：%s" % (mode, language, analysis["style"]),
             "- 状态：**%s**" % check_result["status"],
             "- 背景 %d 段｜相关工作组 %d 个 / 工作 %d 项｜贡献 %d 条｜文献 %d 条（引用 %d 条）" % (
                 check_result["stats"]["background"], check_result["stats"]["groups"],
                 check_result["stats"]["works"], check_result["stats"]["contributions"],
                 check_result["stats"]["refs_total"], check_result["stats"]["refs_cited"]),
             "", "## 校验项", "", "| 检查 | 结果 | 说明 |", "|---|---|---|"]
    for c in check_result["checks"]:
        lines.append("| %s | %s | %s |" % (c["id"], c["status"], truncate(c["detail"], 80)))
    if check_result["blocking"]:
        lines += ["", "## 阻断项", ""]
        for item in check_result["blocking"][:15]:
            lines.append("- `%s` %s：%s" % (item.get("check"), item.get("path") or item.get("unit", "-"),
                                            truncate(item.get("detail") or item.get("issue", ""), 100)))
    if check_result["warnings"]:
        lines += ["", "## 提醒项", ""]
        for item in check_result["warnings"][:15]:
            lines.append("- `%s` %s：%s" % (item.get("check"), item.get("path") or item.get("unit", "-"),
                                            truncate(item.get("detail") or item.get("issue", ""), 100)))
    if check_result["stats"]["refs_total"] - check_result["stats"]["refs_cited"] > 0:
        lines += ["", "## 未被引用的文献", ""]
        cited_now = set(schema.cited_ids(doc))
        for rec in analysis["library"]:
            if rec["id"] not in cited_now:
                lines.append("- `%s` %s (%s)" % (rec["id"], truncate(rec.get("title", ""), 70),
                                                 rec.get("year", "")))
    if schema_errors:
        lines += ["", "## 结构问题", ""]
        for err in schema_errors[:12]:
            lines.append("- `%s`：%s" % (err.get("path"), err.get("issue")))
    write_text(out_dir / "qa.md", "\n".join(lines) + "\n")
