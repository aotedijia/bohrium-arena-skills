"""Render the four-part introduction and the review tables from the structured document.

Prose comes from the author's text fields; the template is a fallback for a work entry that has only
structured fields. Every citation is rendered from its marker, so the numbers in the text and the
reference list cannot drift apart.
"""
from __future__ import annotations

import re

import cites
import lint
import schema
from util import truncate

HEADINGS = {
    "zh": ("研究背景", "相关工作", "研究空白", "本文贡献", "参考文献", "比较维度", "比较结论"),
    "en": ("Background", "Related work", "Research gap", "Contributions", "References",
           "Comparison dimension", "Takeaway"),
}


def _h(language, i):
    return HEADINGS[language][i]


def work_sentence(work, language):
    if work.get("text"):
        return work["text"]
    ref = work.get("ref") or ""
    marker = "[@%s]" % ref if ref else ""
    data = (work.get("data") or "").strip()
    limitation = (work.get("limitation") or "").strip()
    if language == "zh":
        if data:
            text = "%s围绕%s，采用%s，在%s上得到%s" % (
                marker, work["problem"], work["method"], data, work["finding"])
        else:
            text = "%s围绕%s，采用%s，得到%s" % (
                marker, work["problem"], work["method"], work["finding"])
        if limitation:
            text += "；其局限在于%s" % limitation
        return text + "。"
    if data:
        text = "%s addressed %s using %s on %s, reporting %s" % (
            marker, work["problem"], work["method"], data, work["finding"])
    else:
        text = "%s addressed %s using %s, reporting %s" % (
            marker, work["problem"], work["method"], work["finding"])
    if limitation:
        text += "; a limitation is %s" % limitation
    return text + "."


EVIDENCE_LABELS = {
    "zh": {"fig": "图 %s", "tab": "表 %s", "sec": "%s 节", "eq": "式 (%s)", "alg": "算法 %s", "app": "附录 %s"},
    "en": {"fig": "Fig. %s", "tab": "Table %s", "sec": "Section %s", "eq": "Eq. (%s)", "alg": "Algorithm %s",
           "app": "Appendix %s"},
}


def evidence_label(anchor, language):
    import schema

    kind, number = schema.parse_evidence(anchor)
    if not kind:
        return anchor
    return EVIDENCE_LABELS.get(language, EVIDENCE_LABELS["en"]).get(kind, "%s %s") % number


def contribution_line(contrib, language):
    text = contrib["text"].rstrip("。.")
    evidence = [a for a in (contrib.get("evidence") or []) if not schema.evidence_present(a, text)]
    if not evidence:
        return text + ("。" if language == "zh" else ".")
    labels = [evidence_label(a, language) for a in evidence]
    inner = "、".join(labels) if language == "zh" else ", ".join(labels)
    return text + ("（证据：%s）。" % inner if language == "zh" else " (Evidence: %s)." % inner)


def build_intro(doc, index, library, style, numbers, language):
    """Return (markdown_lines, rendered_units)."""
    lines = []
    if doc.get("title"):
        lines += ["# " + doc["title"], ""]
    units = []

    lines += ["## 1 %s" % _h(language, 0), ""]
    for item in doc["background"]:
        raw = item["text"]
        text, missing = cites.render(raw, index, library, style, numbers, language)
        lines += [text, ""]
        units.append({"id": item["id"], "section": "background", "raw": raw, "text": text,
                      "refs": item.get("refs") or [], "missing": missing})

    lines += ["## 2 %s" % _h(language, 1), ""]
    for gi, group in enumerate(doc["groups"], 1):
        lines += ["### 2.%d %s" % (gi, group["name"]), ""]
        for work in group["works"]:
            raw = work_sentence(work, language)
            text, missing = cites.render(raw, index, library, style, numbers, language)
            lines += [text, ""]
            units.append({"id": work["id"], "section": "related_work", "raw": raw, "text": text,
                          "refs": work.get("refs") or [], "missing": missing})
        if group["comparison"]:
            raw = group["comparison"]
            text, missing = cites.render(raw, index, library, style, numbers, language)
            lines += [text, ""]
            units.append({"id": group["id"], "section": "group_note", "raw": raw, "text": text,
                          "refs": [], "missing": missing})

    lines += ["## 3 %s" % _h(language, 2), ""]
    raw_gap = doc["gap"]["text"]
    text, missing = cites.render(raw_gap, index, library, style, numbers, language)
    lines += [text, ""]
    units.append({"id": "gap", "section": "gap", "raw": raw_gap, "text": text,
                  "refs": doc["gap"].get("from") or [], "missing": missing})

    lines += ["## 4 %s" % _h(language, 3), ""]
    for i, contrib in enumerate(doc["contributions"], 1):
        raw_c = contribution_line(contrib, language)
        text, missing = cites.render(raw_c, index, library, style, numbers, language)
        lines.append("%d. %s" % (i, text))
        units.append({"id": contrib["id"], "section": "contribution", "raw": raw_c, "text": text,
                      "refs": contrib.get("refs") or [], "missing": missing})
    lines.append("")
    return lines, units


def bibliography(library, cited_ids, style, numbers, language):
    import styles

    by_id = {r["id"]: r for r in library}
    records = [by_id[rid] for rid in cited_ids if rid in by_id]
    if style in ("gbt7714", "vancouver", "ieee", "nature"):
        ordered = sorted(records, key=lambda r: numbers.get(r["id"], 10 ** 6))
    else:
        ordered = styles.sort_records(records, style)
    lines, warnings = styles.bibliography(ordered, style, numbers, {r["id"] for r in ordered})
    return lines, warnings


def matrix(doc, library, language):
    by_id = {r["id"]: r for r in library}
    head = (["# 相关工作比较矩阵", "",
             "| 分组 | %s | 引用 | 问题设定 | 方法路线 | 数据/评价 | 结论 | 局限 |" % _h(language, 5),
             "|---|---|---|---|---|---|---|---|"]
            if language == "zh" else
            ["# Related work matrix", "",
             "| Group | %s | Ref | Problem | Method | Data/metric | Finding | Limitation |" % _h(language, 5),
             "|---|---|---|---|---|---|---|---|"])
    lines = list(head)
    for group in doc["groups"]:
        for work in group["works"]:
            rec = by_id.get(work["ref"], {})
            cite = _short_cite(rec, language)
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                group["name"], group["dimension"], cite,
                _cell(work["problem"]), _cell(work["method"]), _cell(work["data"]),
                _cell(work["finding"]), _cell(work["limitation"])))
    lines += ["", "## %s" % _h(language, 6), ""]
    for group in doc["groups"]:
        if group["comparison"]:
            lines.append("- **%s**：%s" % (group["name"], group["comparison"]) if language == "zh"
                         else "- **%s**: %s" % (group["name"], group["comparison"]))
    return lines


def contribution_map(doc, paper, language):
    lines = (["# 贡献与证据对照", "", "| # | 贡献 | 证据锚点 | 数值 | 材料中可核对 |", "|---|---|---|---|---|"]
             if language == "zh" else
             ["# Contribution to evidence map", "", "| # | Contribution | Anchors | Numbers | In material |",
              "|---|---|---|---|---|"])
    for i, c in enumerate(doc["contributions"], 1):
        nums = [n["raw"] for n in lint.numbers(c["text"])]
        ok = all(lint.number_in_paper(n, paper) for n in nums) if nums else True
        anchors = ", ".join(c["evidence"]) or "-"
        ok_label = ("是" if ok else "否") if language == "zh" else ("Yes" if ok else "No")
        lines.append("| %d | %s | %s | %s | %s |" % (
            i, _cell(c["text"]), anchors, ", ".join(nums) or "-", ok_label))
    return lines


def _short_cite(rec, language):
    if not rec:
        return "-"
    import model

    fam = model.surname(rec) or "Anon."
    year = model.year_of(rec)
    return "%s %s" % (fam, year) if year else fam


def _cell(text):
    return re.sub(r"\s+", " ", str(text or "")).replace("|", "\\|").strip() or "-"
