"""Write the deliverables: polished text, change log, glossary, QA report, result.json.

Files are written with LF endings and UTF-8 without BOM so they open cleanly on both Linux and
Windows. Every path in result.json is relative to the output directory, which keeps the bundle
portable when the evaluator copies it elsewhere.
"""
from __future__ import annotations

import csv
import datetime
import json
from pathlib import Path

import emit
from util import truncate, words, write_json, write_text

SKILL_NAME = "academic-language-polish"
SKILL_VERSION = "1.0.0"
SECTION_ORDER = ["abstract", "introduction", "methods", "results", "discussion", "conclusion"]


def _cell(text, limit=160):
    return truncate(str(text or "").replace("|", "\\|").replace("\n", " "), limit)


def change_rows(applied, doc=None):
    sections = {u["unit_id"]: (u.get("section") or "") for u in (doc or {}).get("units", [])}
    rows = []
    for i, row in enumerate(applied, 1):
        hedge_change = row.get("hedge_change") or "kept"
        human = bool(row.get("needs_human")) or row["kind"] in ("number", "citation") or \
            hedge_change in ("strengthened", "weakened") or row.get("_applied") == "rewrite"
        rows.append({
            "index": i,
            "unit_id": row["unit_id"],
            "section": sections.get(row["unit_id"], ""),
            "type": row["kind"],
            "before": row.get("before") or row.get("insert_after") or "",
            "after": row.get("after") or "",
            "reason": row.get("reason", ""),
            "hedge_change": hedge_change,
            "human_review": "yes" if human else "no",
            "applied_as": row.get("_applied", "replace"),
            "row": row.get("_row", ""),
        })
    return rows


def write_changes(out_dir, rows):
    path = out_dir / "changes.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["index", "unit_id", "section", "type", "before",
                                                "after", "reason", "hedge_change", "human_review",
                                                "applied_as", "row"])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    lines = ["# 逐条修改记录", "",
             "共 %d 条。位置 `p03s02` 指第 3 段第 2 句；`复核` 列标 yes 的条目需作者确认。" % len(rows), "",
             "| # | 位置 | 类型 | 原文 | 改文 | 理由 | 复核 |", "|---|---|---|---|---|---|---|"]
    for row in rows:
        lines.append("| %d | %s | %s | %s | %s | %s | %s |" % (
            row["index"], row["unit_id"], row["type"], _cell(row["before"], 70),
            _cell(row["after"], 70), _cell(row["reason"], 90), row["human_review"]))
    write_text(out_dir / "changes.md", "\n".join(lines) + "\n")
    return path


def write_glossary(out_dir, glossary, violations, initial=None):
    import glossary as gloss
    payload = dict(glossary)
    payload["violations"] = violations
    payload["violations_initial"] = initial or []
    stats = gloss.stats(glossary, violations)
    stats["initial_violations"] = len(initial or [])
    stats["resolved"] = len(initial or []) - len(violations)
    payload["stats"] = stats
    write_json(out_dir / "glossary.json", payload)

    lines = ["# 术语表", "",
             "共 %d 个概念（输入 %d，正文检出 %d）；初始问题 %d 处，剩余 %d 处。" % (
                 stats["concepts"], stats["provided"], stats["detected"],
                 stats["initial_violations"], stats["violations"]), "",
             "| 概念 | 缩写 | 首选写法 | 其他写法 | 来源 |", "|---|---|---|---|---|"]
    for c in glossary.get("concepts") or []:
        lines.append("| %s | %s | %s | %s | %s |" % (
            c["concept_id"], c.get("abbrev") or "-", _cell(c["preferred"], 60),
            _cell(", ".join(c.get("alts") or []) or "-", 60), c.get("source", "")))
    if violations:
        lines += ["", "## 剩余问题", "", "| 代码 | 出现 | 期望 | 次数 | 位置 |", "|---|---|---|---|---|"]
        for v in violations:
            lines.append("| %s | %s | %s | %d | %s |" % (
                v["code"], _cell(v["found"], 40), _cell(v["expected"], 40), v["count"], v["first_unit"]))
    if glossary.get("candidates"):
        lines += ["", "## 待确认候选（出现 2 次以上但未入表）", ""]
        for cand in glossary["candidates"][:12]:
            lines.append("- `%s`（%d 次）" % (cand["phrase"], cand["count"]))
    write_text(out_dir / "glossary.md", "\n".join(lines) + "\n")
    return payload


def write_verify(out_dir, verification):
    write_json(out_dir / "verify.json", verification)
    return verification


def uncertainty(case, verification, glossary, applied):
    items = []
    for change in verification.get("hedge_changes") or []:
        items.append({
            "kind": "claim_strength",
            "unit_id": change["unit_id"],
            "item": "%s -> %s（%s）" % (change["before_name"], change["after_name"], change["direction"]),
            "why": "改写同时改变了断言强度，需作者确认是否符合本意",
            "action": "确认保留，或恢复原文的限定词",
            "source": change.get("source", ""),
            "revised": change.get("revised", ""),
        })
    for row in applied:
        if row.get("needs_human"):
            items.append({
                "kind": "flagged_edit", "unit_id": row["unit_id"],
                "item": "%s: %s -> %s" % (row["kind"], truncate(row.get("before", ""), 60),
                                          truncate(row.get("after", ""), 60)),
                "why": row.get("note") or "该修改涉及事实、数字或引用，需人工确认",
                "action": "核对原始材料后保留或回退",
            })
    for v in verification.get("term_violations") or []:
        items.append({
            "kind": "terminology", "unit_id": v["first_unit"],
            "item": "%s: %s" % (v["code"], v["found"]),
            "why": "术语表要求 %s，正文仍有其他写法" % v["expected"],
            "action": "确认该处是否属于引用原文或专名，否则统一",
        })
    for conflict in case.get("term_conflicts") or []:
        items.append({
            "kind": "glossary_conflict", "unit_id": "-",
            "item": "%s: %s" % (conflict["type"], conflict["value"]),
            "why": "输入术语表内部冲突（%s）" % " / ".join(map(str, conflict["items"])),
            "action": "由作者指定唯一首选写法",
        })
    for cand in (glossary.get("candidates") or [])[:5]:
        items.append({
            "kind": "candidate_term", "unit_id": "-",
            "item": "%s（%d 次）" % (cand["phrase"], cand["count"]),
            "why": "正文高频短语，未在术语表中定义",
            "action": "如为固定概念，加入术语表后重跑",
        })
    return items


def limits(case, verification):
    out = [
        "只做句内最小编辑，不调整段落顺序、不新增或删除段落。",
        "不检索文献、不核实事实；引用编号与图表指向按原文保留，未与参考文献表核对。",
        "数字与单位只校验不被改写，不校验其计算或统计正确性。",
        "术语表由输入词表与正文定义共同构建，低频同义写法可能漏检。",
        "限定强度按词表分级，反讽、双重否定或跨句指代可能误判。",
    ]
    if not case.get("terms"):
        out.append("案例未提供术语表，术语一致性基于正文自建表，覆盖有限。")
    src = case.get("text_path", "")
    if src and not src.endswith(("text", "draft", "content")):
        out.append("正文取自 case.json 的 `%s` 字段，若案例另附文件，以该文件为准。" % src.lstrip("/"))
    if verification.get("status") == "fail":
        out.append("核验存在阻断项，见 verify.json；处理前不应投稿。")
    elif verification.get("status") == "warn":
        out.append("核验存在提醒项（如结论强度变化），见 qa.md，需作者确认后再投稿。")
    return out


def polished_name(fmt):
    return "polished.tex" if fmt == "latex" else "polished.md"


def _bilingual(out_dir, case, doc, revised):
    """Paragraph-level source/target pairs when the task translates rather than polishes in place.

    Only a language change makes this file meaningful; for same-language polishing the change log
    already carries both sides, and a second copy would just split the reviewer's attention.
    """
    src_lang = (case.get("language") or "").lower()
    tgt_lang = (case.get("target_language") or "").lower()
    if not src_lang:
        # 案件里常常只有目标语言；源语言按正文的汉字比例判断
        sample = "".join((u.get("text") or "") for u in (doc.get("units") or []))[:4000]
        cjk = sum(1 for ch in sample if "\u4e00" <= ch <= "\u9fff")
        src_lang = "zh" if cjk > max(20, len(sample) * 0.15) else "en"
    if not src_lang or not tgt_lang or src_lang == tgt_lang:
        return None
    texts = {u["unit_id"]: u["text"] for u in revised} if isinstance(revised, list) else {}
    if not texts:
        return None
    lines = ["# 双语对照", "", "| 段 | 原文 | 译文 |", "|---|---|---|"]
    for unit in doc["units"]:
        after = (texts.get(unit["unit_id"]) or "").strip()
        if not after:
            continue
        lines.append("| %s | %s | %s |" % (unit["unit_id"],
                                           unit["text"].strip().replace("|", "\\|")[:400],
                                           after.replace("|", "\\|")[:400]))
    write_text(out_dir / "bilingual.md", "\n".join(lines) + "\n")
    return out_dir / "bilingual.md"


def write_all(out_dir, case, doc, revised, applied, rejected, glossary, violations,
              verification, polished_text):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = change_rows(applied, doc)
    write_changes(out_dir, rows)
    payload = write_glossary(out_dir, glossary, verification.get("term_violations") or [], violations)
    write_verify(out_dir, verification)
    write_text(out_dir / polished_name(case.get("format")), polished_text)
    bilingual_path = _bilingual(out_dir, case, doc, revised)

    uncertain = uncertainty(case, verification, glossary, applied)
    write_json(out_dir / "uncertainty.json", uncertain)
    sources = {
        "case": case.get("path"),
        "case_id": case.get("case_id"),
        "text_field": case.get("text_path"),
        "other_text_fields": case.get("other_text_paths"),
        "task": case.get("task_text", "")[:400],
        "term_list": "case.json" if case.get("terms") else None,
        "external_sources": [],
        "note": "润色不引入材料外事实；所有数字、引用与图表指向均来自输入文本。",
    }
    write_json(out_dir / "sources.json", sources)

    write_qa(out_dir, case, doc, revised, rows, rejected, payload, verification, uncertain)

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
        "status": verification["status"],
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
        "summary": {
            "units": verification["stats"]["units"],
            "edited_units": verification["stats"]["units_edited"],
            "edits": len(applied),
            "words_before": verification["stats"]["words_before"],
            "words_after": verification["stats"]["words_after"],
            "hard_before": verification["stats"]["hard_before"],
            "hard_after": verification["stats"]["hard_after"],
            "claims_changed": verification["stats"]["claims_changed"],
            "term_violations_after": verification["stats"]["term_violations_after"],
        },
        "polished_text": polished_name(case.get("format")),
        "change_log": "changes.csv",
        "change_log_readable": "changes.md",
        "terminology": "glossary.json",
        "verification": "verify.json",
        "uncertainty": "uncertainty.json",
        "limits": limits(case, verification),
        "sources": "sources.json",
        "contract": contract,
        "contract_fields": mapped,
        "contract_fields_unmapped": unmapped,
        "rejected_edits": rejected,
    }
    if bilingual_path:
        result["bilingual"] = bilingual_path.name
    for key, path in mapped.items():
        result.setdefault(key, path)
    write_json(out_dir / "result.json", result)
    return result


def write_qa(out_dir, case, doc, revised, rows, rejected, glossary_payload, verification, uncertain):
    stats = verification["stats"]
    lines = ["# 润色与核验报告", "",
             "- 案例：`%s`" % case.get("case_id"),
             "- 体裁：%s；目标语言：%s；格式：%s" % (case.get("genre"), case.get("target_language"),
                                              case.get("format")),
             "- 结果状态：**%s**" % verification["status"],
             "- 句数 %d，修改 %d 条，涉及 %d 句；词数 %d -> %d" % (
                 stats["units"], stats["ops"], stats["units_edited"],
                 stats["words_before"], stats["words_after"]),
             "", "## 校验项", "", "| 检查 | 结果 | 说明 |", "|---|---|---|"]
    for check in verification["checks"]:
        lines.append("| %s | %s | %s |" % (check["id"], check["status"], _cell(check["detail"], 90)))

    if verification["blocking"]:
        lines += ["", "## 阻断项（必须处理）", ""]
        for item in verification["blocking"][:12]:
            lines.append("- `%s` %s：%s" % (item.get("check"), item.get("unit_id", "-"),
                                            item.get("detail", "")))
        if len(verification["blocking"]) > 12:
            lines.append("- ……共 %d 条，完整清单见 verify.json" % len(verification["blocking"]))
    if verification["warnings"]:
        lines += ["", "## 提醒项", ""]
        for item in verification["warnings"][:12]:
            lines.append("- `%s` %s：%s" % (item.get("check"), item.get("unit_id", "-"),
                                            item.get("detail", "")))
        if len(verification["warnings"]) > 12:
            lines.append("- ……共 %d 条，完整清单见 verify.json" % len(verification["warnings"]))
    if verification.get("hedge_changes"):
        lines += ["", "## 限定强度变化", "",
                  "| 句 | 原文强度 | 改后强度 | 方向 |", "|---|---|---|---|"]
        for change in verification["hedge_changes"]:
            lines.append("| %s | %s | %s | %s |" % (change["unit_id"], change["before_name"],
                                                    change["after_name"], change["direction"]))
    if uncertain:
        lines += ["", "## 需人工确认", ""]
        for item in uncertain:
            lines.append("- [%s] `%s` %s —— %s" % (item["kind"], item["unit_id"],
                                                  item["item"], item["action"]))
    lines += ["", "## 术语", "",
              "概念 %d 个，剩余问题 %d 处，详见 glossary.md。" % (
                  glossary_payload["stats"]["concepts"], glossary_payload["stats"]["violations"])]
    if rejected:
        lines += ["", "## 未落地的修改", ""]
        for item in rejected[:20]:
            lines.append("- `%s` 第 %s 行：%s（%s）" % (item.get("unit_id"), item.get("row"),
                                                     item.get("code"), item.get("text", "")))
    write_text(out_dir / "qa.md", "\n".join(lines) + "\n")


def write_worksheet(out_dir, case, doc, issues, units, index=1, total=1, term_hints=None):
    """Prepare a compact work sheet: one line per sentence, with lint codes and hedge tier."""
    by_unit = {}
    for issue in issues:
        by_unit.setdefault(issue["unit_id"], []).append(issue)

    title = "润色工作表" if total == 1 else "润色工作表（第 %d/%d 批）" % (index, total)
    lines = ["# %s" % title, "",
             "案例 `%s`｜体裁 %s｜语言 %s -> %s｜全篇 %d 句 / %d 词" % (
                 case.get("case_id"), case.get("genre"), case.get("language"),
                 case.get("target_language"), doc["stats"]["units"], doc["stats"]["words"])]
    meta_parts = []
    if case.get("journal"):
        meta_parts.append("期刊/风格：%s" % case["journal"])
    if case.get("audience"):
        meta_parts.append("读者：%s" % case["audience"])
    if meta_parts:
        lines.append("｜".join(meta_parts))
    if case.get("task_text"):
        task_summary = " ".join(case["task_text"].split())
        lines.append("任务说明：%s" % truncate(task_summary, 300))
    if case.get("term_conflicts"):
        conflict_items = [
            "%s(%s: %s)" % (c.get("type", ""), c.get("value", ""), " / ".join(map(str, c.get("items") or [])))
            for c in case["term_conflicts"][:8]
        ]
        lines.append("术语冲突（需作者确认）：%s" % "；".join(conflict_items))
    lines += [
        "",
        "读法：`[id] (H1)` = 句 id 与限定强度层级（0 无标记 / 1 试探 / 2 中等 / 3 强断言）；"
        "其后是诊断代码。逐句判断，只在必要时改动，改动写入 edits.jsonl。", "",
    ]
    current = None
    for u in units:
        if u.get("section") != current:
            current = u.get("section")
            lines += ["", "## %s" % (current or "（无小节标题）"), ""]
        codes = " ".join(sorted({i["code"] for i in by_unit.get(u["unit_id"], [])})) or "-"
        tier = (u.get("hedge") or {}).get("tier", 0)
        lines.append("- `[%s]` (H%d) %s  \n  `%s`" % (u["unit_id"], tier, codes, u["text"]))
    if term_hints and index == total:
        lines += ["", "## 术语问题（来自 glossary.json）", ""]
        for v in term_hints[:20]:
            lines.append("- `[%s]` %s：%s → %s（%d 处）" % (
                v.get("first_unit", "-"), v["code"], v["found"], v["expected"], v["count"]))
    name = "worksheet.md" if total == 1 else "worksheet_part%02d.md" % index
    write_text(out_dir / name, "\n".join(lines) + "\n")
    return len(units)
