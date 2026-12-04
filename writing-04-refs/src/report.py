"""Write the deliverables: renumbered manuscript, formatted bibliography, change and check records."""
from __future__ import annotations

import csv
import datetime
import json
import re
from pathlib import Path

import emit
import model
import styles
from util import truncate, write_json, write_text

SKILL_NAME = "citation-manager"
SKILL_VERSION = "1.0.0"
REF_HEADING = re.compile(r"(?im)^(?:#{1,6}\s*)?(?:references?|bibliography|参考文献|引用文献)\s*$")


def manuscript_name(fmt):
    return "manuscript.tex" if fmt == "latex" else "manuscript.md"


def split_references(text):
    """Separate body from an existing reference list, if any."""
    m = REF_HEADING.search(text)
    if not m:
        return text.rstrip(), ""
    return text[:m.start()].rstrip(), text[m.end():].strip()


def build_manuscript(text, bibliography_lines, style, language, fmt="md"):
    """LaTeX keeps its own bibliography machinery: the .bib is the deliverable, not an appendix."""
    body, _ = split_references(text)
    if fmt == "latex":
        return body.rstrip() + "\n"
    title = "参考文献" if language == "zh" else "References"
    lines = [body, "", "## " + title, ""]
    lines.extend(bibliography_lines)
    return "\n".join(lines).rstrip() + "\n"


def bibtex(records, numbers):
    out = []
    used_keys = set()
    for rec in records:
        num = (numbers or {}).get(rec["id"])
        key = rec.get("key") or "ref%s" % rec["id"]
        if num:
            key = "%s_%02d" % (re.sub(r"[^A-Za-z0-9]", "", key) or "ref", num)
        else:
            key = re.sub(r"[^A-Za-z0-9_:-]", "", key) or ("ref%s" % rec["id"])
        base_key, suffix = key, 2
        while key.lower() in used_keys:
            key = "%s_%d" % (base_key, suffix)
            suffix += 1
        used_keys.add(key.lower())
        fields = []
        if rec.get("authors"):
            fields.append(("author", " and ".join(
                "%s, %s" % (model.family_of(a), a.get("given", "")) if a.get("given") else model.family_of(a)
                for a in rec["authors"])))
        for name, value in (("title", rec.get("title")), ("journal", rec.get("container")),
                            ("year", rec.get("year")), ("volume", rec.get("volume")),
                            ("number", rec.get("issue")), ("pages", rec.get("pages")),
                            ("publisher", rec.get("publisher")), ("doi", rec.get("doi")),
                            ("url", rec.get("url"))):
            if value:
                fields.append((name, value))
        kind = {"article": "article", "book": "book", "incollection": "incollection",
                "inproceedings": "inproceedings", "conference": "inproceedings",
                "thesis": "phdthesis", "report": "techreport", "preprint": "misc",
                "dataset": "misc", "web": "misc"}.get(rec.get("type"), "misc")
        body = ",\n".join("  %s = {%s}" % (k, v) for k, v in fields)
        out.append("@%s{%s,\n%s\n}" % (kind, key, body))
    return "\n\n".join(out) + "\n"


def write_changes(out_dir, changes):
    path = out_dir / "changes.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["index", "unit_id", "section", "before", "after",
                                                "old_numbers", "new_numbers", "reason"])
        writer.writeheader()
        for i, row in enumerate(changes, 1):
            writer.writerow({
                "index": i, "unit_id": row["unit_id"], "section": row.get("section", ""),
                "before": row["before"], "after": row["after"],
                "old_numbers": ",".join(map(str, row.get("old_numbers") or [])),
                "new_numbers": ",".join(map(str, row.get("new_numbers") or [])),
                "reason": row.get("reason", ""),
            })
    lines = ["# 正文引用改动", "", "共 %d 处。" % len(changes), "",
             "| # | 位置 | 原文 | 改后 | 旧编号 | 新编号 |", "|---|---|---|---|---|---|"]
    for i, row in enumerate(changes, 1):
        lines.append("| %d | %s | `%s` | `%s` | %s | %s |" % (
            i, row["unit_id"], truncate(row["before"], 40), truncate(row["after"], 40),
            ",".join(map(str, row.get("old_numbers") or [])),
            ",".join(map(str, row.get("new_numbers") or []))))
    write_text(out_dir / "changes.md", "\n".join(lines) + "\n")
    return path


def write_dedupe(out_dir, records, clusters, review, stats, decisions):
    payload = {"clusters": clusters, "review": review, "stats": stats, "decisions": decisions,
               "records": [{k: r.get(k) for k in ("id", "title", "year", "doi", "type", "source",
                                                  "cite_keys", "merged_from", "merge_basis", "warnings")}
                           for r in records]}
    write_json(out_dir / "dedupe.json", payload)
    lines = ["# 文献去重", "",
             "比较 %d 对，形成 %d 个簇，其中 %d 个簇发生合并，共消去 %d 条重复记录；%d 个簇待人工确认。" % (
                 stats["pairs_compared"], stats["clusters"], stats["merged_clusters"],
                 stats["redundant_records"], stats["review"]), "",
             "| 簇 | 保留 | 合并 | 判据 | 置信度 | 冲突字段 |", "|---|---|---|---|---|---|"]
    for c in clusters:
        if len(c["record_ids"]) == 1:
            continue
        lines.append("| %s | %s | %s | %s | %.2f | %s |" % (
            c["cluster_id"], c["keep"], ", ".join(c["merged_from"]), ", ".join(c["basis"]),
            c["confidence"], ", ".join(x["field"] for x in c["conflicts"]) or "-"))
    if review:
        lines += ["", "## 待确认", ""]
        for c in review:
            lines.append("- %s: %s —— 依据 %s，冲突 %s" % (
                c["cluster_id"], ", ".join(c["record_ids"]), ",".join(c["basis"]) or "无",
                c["conflicts"] or "无"))
    write_text(out_dir / "dedupe.md", "\n".join(lines) + "\n")
    return payload


def write_qa(out_dir, case, analysis, check_result, styles_info, records, changes, skipped):
    stats = check_result["stats"]
    lines = ["# 引用整理报告", "",
             "- 案例：`%s`" % case.get("case_id"),
             "- 目标格式：%s（%s，%s 排序）" % (styles_info["name"], styles_info["system"],
                                          "按出现顺序" if styles_info["order"] == "appearance" else "按作者字母"),
             "- 结果状态：**%s**" % check_result["status"],
             "- 文献条目 %d 条，正文引用 %d 处，编号 %d 个，正文改动 %d 处" % (
                 stats["records"], stats["occurrences"], stats["numbers"], len(changes)),
             "", "## 校验项", "", "| 检查 | 结果 | 说明 |", "|---|---|---|"]
    for c in check_result["checks"]:
        lines.append("| %s | %s | %s |" % (c["id"], c["status"], truncate(c["detail"], 90)))
    if check_result["blocking"]:
        lines += ["", "## 阻断项", ""]
        for item in check_result["blocking"][:12]:
            lines.append("- `%s` %s：%s" % (item.get("check"), item.get("unit_id", "-"),
                                            item.get("detail", "")))
    if check_result["warnings"]:
        lines += ["", "## 提醒项", ""]
        for item in check_result["warnings"][:12]:
            lines.append("- `%s` %s：%s" % (item.get("check"), item.get("unit_id", "-"),
                                            item.get("detail", "")))
    claims = check_result.get("claims") or []
    if claims:
        lines += ["", "## 论断—文献匹配（词面线索，非语义判定）", "",
                  "| 句 | 引用 | 文献 | 重合度 | 判定 |", "|---|---|---|---|---|"]
        for row in claims[:20]:
            score = "-" if row["score"] is None else "%.2f" % row["score"]
            lines.append("| %s | %s | %s | %s | %s |" % (
                row["unit_id"], truncate(row["raw"], 20), row["record_id"], score, row["verdict"]))
    if skipped:
        lines += ["", "## 未改动的引用", ""]
        for item in skipped[:10]:
            lines.append("- %s `%s`：%s" % (item["unit_id"], item["raw"], item["reason"]))
    if analysis.get("parse_errors"):
        lines += ["", "## 文献库解析问题", ""]
        for err in analysis["parse_errors"][:10]:
            lines.append("- %s" % json.dumps(err, ensure_ascii=False))
    write_text(out_dir / "qa.md", "\n".join(lines) + "\n")


def _close_entry(line):
    """Terminate an entry with a period unless it already ends in punctuation or in a DOI/URL.

    APA 7 keeps the DOI without a trailing period so the link stays resolvable, so the rule cannot
    be "always append".
    """
    text = line.rstrip()
    if not text or text.endswith((".", "。", "?", "!")):
        return text
    if re.search(r"(https?://\S+|10\.\d{4,}/\S+|\]\S*)$", text):
        return text
    return text + "."


def style_audit(out_dir, bibliography_lines, style, language):
    """Check each bibliography entry against the mechanical rules of its style.

    Format marks are decidable from the line itself (terminator, year, document-type tag), so they
    are checked rather than assumed; the table lets a reviewer spot the one entry that slipped
    without re-reading the whole list.
    """
    rules = []
    entry_rows = []
    numeric_mark = style in ("gbt7714", "ieee", "vancouver")
    for i, line in enumerate(bibliography_lines, 1):
        text = line.strip()
        defects = []
        if not text:
            continue
        if not text.endswith((".", "。")):
            # APA 7 的 DOI/URL 结尾本就不加句点，不能算缺标点
            if not re.search(r"(https?://\S+|10\.\d{4,}/\S+)$", text):
                defects.append("缺句末标点")
        if not re.search(r"(19|20)\d{2}", text):
            defects.append("缺年份")
        if style == "gbt7714":
            if not re.search(r"\[(J|M|C|D|R|S|P|N|EB|DB|CP|Z)(?:/[A-Z]{2})?\]", text):
                defects.append("缺文献类型标识（如 [J]）")
            if language == "zh" and re.search(r"(19|20)\d{2}", text) and not re.search(r"(?:[，,]|\]\.)\s*(?:19|20)\d{2}", text):
                defects.append("年份前缺逗号分隔")
        elif style == "ieee":
            if not re.match(r"^\[\d+\]", text):
                defects.append("缺 [n] 序号前缀")
        elif style == "vancouver":
            if not re.match(r"^\d+\.", text):
                defects.append("缺 n. 序号前缀")
        entry_rows.append({"index": i, "ok": not defects, "defects": defects,
                           "entry": truncate(text, 90)})
    failed = [r for r in entry_rows if not r["ok"]]
    payload = {"style": style, "entries": len(entry_rows), "clean": len(entry_rows) - len(failed),
               "with_defects": len(failed), "numeric_style": numeric_mark, "rows": entry_rows}
    write_json(out_dir / "style_audit.json", payload)

    lines = ["# 文献表格式核验", "",
             "逐条检查条目自身可判定的格式要素（句末标点、年份、类型标识/序号前缀），"
             "不代替对作者与刊名的核对。", "",
             "| # | 结论 | 问题 | 条目 |", "|---|---|---|---|"]
    for r in entry_rows:
        lines.append("| %d | %s | %s | %s |" % (
            r["index"], "通过" if r["ok"] else "待修", "、".join(r["defects"]) or "—", r["entry"]))
    lines += ["", "共 %d 条，%d 条完全合规，%d 条存在格式问题。" % (
        len(entry_rows), len(entry_rows) - len(failed), len(failed))]
    write_text(out_dir / "style_audit.md", "\n".join(lines) + "\n")
    return payload


def write_all(out_dir, case, analysis, manuscript_text, bibliography_lines, bibli_bib, changes,
              check_result, clusters, review, dedupe_stats, decisions, skipped, numbers, style):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    info = styles.STYLES[style]
    records = analysis["library"]
    # 各制式要求条目以句点收尾，但 APA 7 明确规定 DOI/URL 之后不加句点（会干扰链接解析）
    bibliography_lines = [_close_entry(ln) for ln in bibliography_lines]

    write_changes(out_dir, changes)
    payload = write_dedupe(out_dir, records, clusters, review, dedupe_stats, decisions)
    write_json(out_dir / "check.json", check_result)

    manuscript = build_manuscript(manuscript_text, bibliography_lines, style, analysis["language"],
                                  analysis["format"])
    write_text(out_dir / manuscript_name(analysis["format"]), manuscript)
    write_text(out_dir / "bibliography.md", "# %s\n\n%s\n" % (
        "参考文献" if analysis["language"] == "zh" else "Reference list",
        "\n\n".join(bibliography_lines)))
    write_text(out_dir / "bibliography.bib", bibli_bib)
    style_audit(out_dir, bibliography_lines, style, analysis["language"])

    uncertain = []
    for c in review:
        uncertain.append({"kind": "merge_review", "cluster": c["cluster_id"],
                          "item": ", ".join(c["record_ids"]),
                          "why": "合并依据为 %s，置信度 %.2f" % (",".join(c["basis"]), c["confidence"]),
                          "action": "确认合并或拆分为独立条目"})
    for item in check_result["blocking"]:
        uncertain.append({"kind": "blocking", "unit": item.get("unit_id", "-"),
                          "item": item.get("detail", ""), "why": "引用未能闭环",
                          "action": "补全文献库条目或修正正文引用"})
    for item in skipped:
        uncertain.append({"kind": "kept_token", "unit": item["unit_id"], "item": item["raw"],
                          "why": item["reason"], "action": "补齐对应条目后重跑"})
    for rec in records:
        if "缺 DOI" in (rec.get("warnings") or []) and rec.get("type") in ("article", "inproceedings"):
            uncertain.append({"kind": "missing_doi", "record": rec["id"],
                              "item": rec.get("title", "")[:80],
                              "why": "条目无 DOI，无法核验真实性",
                              "action": "补 DOI 或人工核对"})
    write_json(out_dir / "uncertainty.json", uncertain)

    sources = {
        "case": case.get("path"), "case_id": case.get("case_id"),
        "manuscript_field": analysis.get("text_path"),
        "library_field": analysis.get("library_path"),
        "library_format": analysis.get("library_format"),
        "style_requested": case.get("style"),
        "style_applied": style,
        "external_lookups": [],
        "note": "未联网核验文献；条目元数据全部来自案例提供的文献库，正文引用按文献库匹配。",
    }
    write_json(out_dir / "sources.json", sources)

    write_qa(out_dir, case, analysis, check_result, info, records, changes, skipped)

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
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
        "style": {"requested": case.get("style"), "applied": style, "name": info["name"]},
        "summary": {
            "records": len(records), "occurrences": check_result["stats"]["occurrences"],
            "numbers": len(numbers), "changes": len(changes),
            "merged": dedupe_stats["redundant_records"], "unused": check_result["stats"]["unused"],
            "missing": check_result["stats"]["missing"], "ambiguous": check_result["stats"]["ambiguous"],
        },
        "manuscript": manuscript_name(analysis["format"]),
        "bibliography": "bibliography.md",
        "bibtex": "bibliography.bib",
        "change_log": "changes.csv",
        "dedupe": "dedupe.json",
        "verification": "check.json",
        "uncertainty": "uncertainty.json",
        "sources": "sources.json",
        "limits": [
            "不联网核验文献真实性；条目元数据全部来自案例提供的文献库。",
            "DOI 只做格式归一与同库比对，未解析到注册机构。",
            "论断—文献匹配按词面重合给出线索，语义支持需结合正文与文献内容人工或模型复核。",
            "支持数字制重排及数字制与著者—年制互转；同制式著者—年制保持原文写法并做一致性核验。",
            "文献库字段缺失时按 -- 或 (n.d.) 占位输出，不补造卷期页。",
        ],
        "contract": contract,
        "contract_fields": mapped,
        "contract_fields_unmapped": unmapped,
    }
    for key, value in mapped.items():
        result.setdefault(key, value)
    write_json(out_dir / "result.json", result)
    return result
