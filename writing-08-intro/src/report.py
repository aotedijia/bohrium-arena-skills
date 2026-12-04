"""Write the deliverables and the result record.

Two modes. `structured` renders the four-part introduction from the filled JSON and runs every
check. `draft` takes an existing introduction as text, renders its citation markers and runs only the
text-level checks, listing the structural ones as not applied — used when the case ships a draft
instead of a filled structure.
"""
from __future__ import annotations

import datetime
import difflib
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
        raw = unit.get("raw", unit.get("text", ""))
        seen_ids = set()
        for _start, _end, keys in cites.markers(raw):
            for key in keys:
                rid = index.get(key.lower())
                if rid:
                    seen_ids.add(rid)
                rows.append({
                    "unit": unit["id"], "section": unit["section"], "key": key,
                    "record": rid, "rendered": cites.citation_text([rid], library, style, numbers, language)
                    if rid else None,
                })
        for rid in unit.get("refs") or []:
            if rid not in seen_ids and rid in index.values():
                rows.append({
                    "unit": unit["id"], "section": unit["section"], "key": rid,
                    "record": rid, "rendered": cites.citation_text([rid], library, style, numbers, language),
                    "inline": True,
                })
    return rows


def _coverage(library, cited):
    return [{"record": r["id"], "title": (r.get("title") or "")[:90], "year": r.get("year"),
             "cited": r["id"] in cited} for r in library]


def _change_records(case, rendered_text, check_result, language):
    existing = (case.get("existing_draft") or "").strip()
    stats = check_result["stats"]
    if existing:
        old_lines = existing.splitlines()
        new_lines = rendered_text.splitlines()
        diff = list(difflib.unified_diff(old_lines, new_lines, lineterm=""))
        added = sum(1 for ln in diff if ln.startswith("+") and not ln.startswith("+++"))
        removed = sum(1 for ln in diff if ln.startswith("-") and not ln.startswith("---"))
        summary = (
            "Revised existing draft (%d -> %d chars; +%d/-%d lines)" % (len(existing), len(rendered_text), added, removed)
            if language == "en" else
            "基于已有初稿修订（%d -> %d 字；新增 %d 行，删除 %d 行）" % (len(existing), len(rendered_text), added, removed)
        )
        return [{
            "kind": "revision",
            "before_chars": len(existing),
            "after_chars": len(rendered_text),
            "lines_added": added,
            "lines_removed": removed,
            "summary": summary,
        }]
    summary = (
        "Assembled 4-part introduction (%d background, %d groups/%d works, 1 gap, %d contributions; %d refs cited)"
        % (stats["background"], stats["groups"], stats["works"], stats["contributions"], stats["refs_cited"])
        if language == "en" else
        "按四部分结构组装引言（背景 %d 段、相关工作 %d 组/%d 项、空白 1 段、贡献 %d 条，引用文献 %d 条）"
        % (stats["background"], stats["groups"], stats["works"], stats["contributions"], stats["refs_cited"])
    )
    return [{"kind": "assembly", "summary": summary}]


def write_all(out_dir, case, doc, analysis, check_result, units, bibliography_lines, numbers,
              schema_errors, mode="structured", intro_lines=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    language = doc["language"]
    index = schema.ref_index(analysis["library"])

    if intro_lines is None:
        intro_lines, units = render.build_intro(doc, index, analysis["library"], analysis["style"],
                                                numbers, language)
    else:
        intro_lines = list(intro_lines)
    if bibliography_lines:
        intro_lines += ["## %s" % ("参考文献" if language == "zh" else "References"), ""]
        intro_lines += bibliography_lines
    rendered_text = "\n".join(intro_lines).rstrip() + "\n"
    write_text(out_dir / "introduction.md", rendered_text)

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

    cited = schema.cited_ids(doc)
    write_json(out_dir / "citations.json", {
        "style": analysis["style"], "language": language,
        "markers": _citations_table(units, index, analysis["library"], analysis["style"], numbers, language),
        "coverage": _coverage(analysis["library"], set(cited)),
        "numbers": numbers,
    })
    write_json(out_dir / "check.json", check_result)

    uncertain = []
    if not analysis["library"]:
        uncertain.append({
            "kind": "warning",
            "where": "library",
            "item": ("Reference library is empty; citations and bibliography cannot be verified."
                     if language == "en" else "文献库为空，无法核验引用并生成参考文献表。"),
            "action": ("Provide a BibTeX/RIS/CSL-JSON reference library and re-run."
                       if language == "en" else "补齐 BibTeX/RIS/CSL-JSON 文献库后重跑"),
        })
    if analysis.get("style_defaulted"):
        reason = analysis.get("style_default_reason") or "unspecified"
        req = analysis.get("style_raw") or ""
        if language == "en":
            msg = ("Target citation style '%s' is unrecognized; defaulted to gbt7714." % req
                   if reason == "unknown" and req else
                   "Target citation style was not specified; defaulted to gbt7714.")
            act = "Confirm target journal citation style"
        else:
            msg = ("目标引用格式 '%s' 未识别，已默认按 gbt7714 处理。" % req
                   if reason == "unknown" and req else
                   "未指定目标引用格式，已默认按 gbt7714 处理。")
            act = "确认目标期刊引用格式"
        uncertain.append({"kind": "warning", "where": "style", "item": msg, "action": act})
    for item in check_result["blocking"]:
        uncertain.append({"kind": "blocking", "where": item.get("path") or item.get("unit", ""),
                          "item": item.get("detail") or item.get("issue", ""),
                          "action": "补齐材料或修改结构后重跑" if language == "zh" else "Fix material or structure and re-run"})
    for item in check_result["warnings"]:
        uncertain.append({"kind": "warning", "where": item.get("path") or item.get("unit", ""),
                          "item": item.get("detail") or item.get("issue", ""),
                          "action": "人工确认是否成立" if language == "zh" else "Review and confirm manually"})
    for err in schema_errors:
        uncertain.append({"kind": "schema", "where": err.get("path", ""), "item": err.get("issue", ""),
                          "action": "修改 intro.json 对应字段" if language == "zh" else "Fix corresponding field in intro.json"})
    write_json(out_dir / "uncertainty.json", uncertain)

    source_note = (
        "No external web lookup performed; citation metadata comes from the case reference library, and contribution numbers are checked against the provided manuscript."
        if language == "en" else
        "未联网核验文献；引用元数据来自案例提供的文献库，贡献数值逐条与材料比对。"
    )
    write_json(out_dir / "sources.json", {
        "case": case.get("path"), "case_id": case.get("case_id"),
        "paper_field": analysis.get("paper_path"),
        "library_field": analysis.get("library_path"),
        "library_format": analysis.get("library_format"),
        "library_records": len(analysis["library"]),
        "intro_field": analysis.get("intro_path"),
        "mode": mode, "style": analysis["style"],
        "external_lookups": [],
        "note": source_note,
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

    status = "partial" if not analysis["library"] else check_result["status"]
    limits = (
        [
            "Offline only: citation metadata comes from the case library and is not externally verified; numbers from cited works are not checked against external papers.",
            "Structural checks rely on intro.json: grouping, comparison dimensions, gap provenance, and contribution anchors are validated from the structured input.",
            "Hollow framing and absolute claims are detected via lexical patterns; matches are surfaced as warnings for author review rather than rewritten automatically.",
            "No experimental data is fabricated; numeric values in contributions must appear in the provided manuscript material.",
        ]
        if language == "en" else
        [
            "不联网：引用元数据来自案例文献库，未核验其真实性；材料外的他人数值只在文献中可查时成立。",
            "结构检查依赖 intro.json：分组、比较维度、空白依据、贡献锚点都取自填好的结构，未填即报缺。",
            "文风套话与绝对化表述用词表识别，命中不等于必须改，只提示作者复核。",
            "不生成新实验数据；贡献中的数值必须能在材料中找到，否则阻断。",
        ]
    )

    result = {
        "case_id": case.get("case_id"),
        "status": status,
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
        "change_records": _change_records(case, rendered_text, check_result, language),
        "limits": limits,
        "contract": contract,
        "contract_fields": mapped,
        "contract_fields_unmapped": unmapped,
    }
    for key, val in mapped.items():
        result.setdefault(key, val)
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
