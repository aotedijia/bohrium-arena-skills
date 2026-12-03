"""Reviewer-facing views of the graph.

The graph itself is machine-readable; a reviewer asked to judge "can every edge be traced back to a
sentence, and is every merge decision recorded" needs the evidence laid out in one place. These files
add no facts - they only index what is already in graph.json / alignment.json, with the quote and the
paragraph it came from.
"""
from __future__ import annotations

import json
from pathlib import Path


def _page_of(doc, paragraph_id):
    for attr in ("page_of", "page_index"):
        fn = getattr(doc, attr, None)
        if callable(fn):
            try:
                return fn(paragraph_id)
            except Exception:
                return ""
    paragraphs = getattr(doc, "paragraphs", None) or []
    for para in paragraphs:
        pid = getattr(para, "paragraph_id", None) or (para.get("paragraph_id") if isinstance(para, dict) else None)
        if pid == paragraph_id:
            page = getattr(para, "page", None) if not isinstance(para, dict) else para.get("page")
            return page if page is not None else ""
    return ""


def _quote(text, limit=120):
    text = (text or "").replace("\n", " ").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def evidence_index(edges, docs):
    by_id = {getattr(d, "source_id", ""): d for d in docs}
    lines = ["# 逐边证据索引", "",
             "| edge | 关系 | 主语 | 宾语 | 来源 | 段落 | 页 | 强度 | 证据类型 | 原文引句 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    missing_quote = 0
    structural = 0
    for e in edges:
        quote = e.get("quote") or ""
        kind = e.get("evidence_kind") or ("quote" if quote.strip() else "structural")
        if kind == "structural":
            structural += 1
        elif not quote.strip():
            missing_quote += 1
        doc = by_id.get(e.get("source_id"))
        page = _page_of(doc, e.get("paragraph_id")) if doc is not None else ""
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            e.get("edge_id"), e.get("type"), e.get("subject_label"), e.get("object_label"),
            e.get("source_id"), e.get("paragraph_id") or "-", page or "-", e.get("strength") or "-",
            "structural（段落归属推导，无引句）" if kind == "structural" else "quote",
            _quote(quote)))
    lines += ["", "共 %d 条边：%d 条有原文引句，%d 条为结构边（由文档归属推导，不带引句），%d 条缺引句。"
              % (len(edges), len(edges) - structural - missing_quote, structural, missing_quote)]
    return "\n".join(lines) + "\n", {"edges": len(edges), "quote": len(edges) - structural - missing_quote,
                                     "structural": structural, "missing_quote": missing_quote}


def merge_log(alignment):
    merges = alignment.get("merges") or []
    conflicts = alignment.get("conflicts") or []
    review = alignment.get("review") or []
    lines = ["# 合并与冲突处置", "", "## 已合并", ""]
    if merges:
        lines += ["| 合并后 | 依据 | 涉及来源 |", "|---|---|---|"]
        for m in merges:
            basis = m.get("basis") or m.get("merge_basis") or "-"
            sources = m.get("sources") or m.get("source_ids") or "-"
            label = m.get("label") or m.get("node_id") or "-"
            lines.append("| %s | %s | %s |" % (label, basis, sources))
    else:
        lines.append("无合并。")
    lines += ["", "## 阻断的冲突", ""]
    if conflicts:
        lines += ["| 冲突 | 原因 | 处置 |", "|---|---|---|"]
        for c in conflicts:
            lines.append("| %s | %s | 不合并，保留为独立节点 |" % (
                c.get("label") or c.get("pair") or "-", c.get("reason") or c.get("kind") or "-"))
    else:
        lines.append("无冲突。")
    lines += ["", "## 待人工复核", ""]
    if review:
        for r in review:
            lines.append("- %s（%s）" % (r.get("label") or r.get("pair") or "-", r.get("reason") or "缺合并依据"))
    else:
        lines.append("无。")
    return "\n".join(lines) + "\n", {"merges": len(merges), "conflicts": len(conflicts),
                                     "review": len(review)}


def coverage(nodes, edges, queries, stats, alignment):
    node_types = {}
    for n in nodes:
        node_types[n["type"]] = node_types.get(n["type"], 0) + 1
    rel_types = {}
    for e in edges:
        rel_types[e["type"]] = rel_types.get(e["type"], 0) + 1
    answered = [q for q in queries if not q.get("empty")]
    lines = ["# 覆盖清单", "", "## 实体类型", "", "| 类型 | 节点数 |", "|---|---|"]
    for key in sorted(node_types):
        lines.append("| %s | %d |" % (key, node_types[key]))
    lines += ["", "## 关系类型", "", "| 关系 | 边数 |", "|---|---|"]
    for key in sorted(rel_types):
        lines.append("| %s | %d |" % (key, rel_types[key]))
    lines += ["", "## 查询问题", "", "| 查询 | 结果 | 条数 |", "|---|---|---|"]
    for q in queries:
        rows = q.get("rows") or q.get("results") or []
        lines.append("| %s | %s | %d |" % (q.get("query_id") or q.get("id") or "-",
                                           "有答案" if q in answered else "无答案", len(rows)))
    cov = (stats or {}).get("coverage") or {}
    if cov:
        lines += ["", "## 段落引用覆盖", "", "| 来源 | 引用段/总段 | 比例 |", "|---|---|---|"]
        for source_id in sorted(cov):
            item = cov[source_id]
            lines.append("| %s | %d/%d | %.0f%% |" % (source_id, item.get("paragraphs_cited", 0),
                                                     item.get("paragraphs", 0),
                                                     100 * (item.get("ratio") or 0)))
    return "\n".join(lines) + "\n", {"node_types": len(node_types), "rel_types": len(rel_types),
                                     "queries": len(queries), "answered": len(answered)}


def _candidates(label, table):
    """Label plus every alias of that node, whitespace-normalised: an edge stores the canonical
    label, while the sentence usually carries a surface form such as the abbreviation."""
    key = " ".join((label or "").split()).lower()
    names = {key} | {n for n in table.get(key, [])}
    return [n for n in names if n]


def direction_check(edges, nodes):
    """Verify each quoted edge against the sentence it cites.

    A relation has a direction: if the object is mentioned before the subject in the quote, the edge
    may still be right (passive voice, "B was produced by A"), but it must be looked at, so it is
    reported rather than silently trusted.
    """
    alias_table = {}
    for node in nodes:
        names = [" ".join(str(x).split()).lower() for x in ([node.get("label", "")] + list(node.get("aliases") or [])) if x]
        for name in names:
            alias_table.setdefault(name, set()).update(n for n in names if n)
    rows = []
    for e in edges:
        quote = " ".join((e.get("quote") or "").split()).lower()
        if not quote.strip():
            continue
        subj_hits = [(s, quote.find(s)) for s in _candidates(e.get("subject_label"), alias_table) if quote.find(s) >= 0]
        obj_hits = [(s, quote.find(s)) for s in _candidates(e.get("object_label"), alias_table) if quote.find(s) >= 0]
        study_subject = (e.get("subject_type") or "").upper() == "STUDY"
        if not subj_hits or not obj_hits:
            if study_subject and obj_hits:
                order, ok = "subject_is_study", True
            else:
                order, ok = "not_in_quote", False
            matched = ""
        else:
            s_pos = min(p for _s, p in subj_hits)
            o_pos = min(p for _o, p in obj_hits)
            matched = "%s / %s" % (min(subj_hits, key=lambda x: x[1])[0], min(obj_hits, key=lambda x: x[1])[0])
            if s_pos < o_pos:
                order, ok = "subject_first", True
            elif s_pos > o_pos:
                order, ok = "object_first", False
            else:
                order, ok = "same_position", True
        rows.append({"edge_id": e.get("edge_id"), "type": e.get("type"),
                     "subject": e.get("subject_label"), "object": e.get("object_label"),
                     "order": order, "ok": ok, "matched": matched,
                     "quote": _quote(e.get("quote"), 90)})
    return rows


def _direction_markdown(rows):
    lines = ["# 关系方向核验", "",
             "对每条带引句的边，检查主语与宾语在引句中的出现顺序。`object_first` 不一定是错"
             "（被动语态、\"B was produced by A\"），但需要人工确认。", "",
             "| edge | 关系 | 主语 | 宾语 | 顺序 | 结论 | 引句 |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        verdict = {"subject_first": "一致", "object_first": "需确认",
                   "subject_is_study": "主语为论文本身，宾语在引句中",
                   "not_in_quote": "引句未含实体名"}.get(r["order"], r["order"])
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            r["edge_id"], r["type"], r["subject"], r["object"], r["order"], verdict, r["quote"]))
    stats = {"checked": len(rows),
             "subject_first": sum(1 for r in rows if r["order"] == "subject_first"),
             "object_first": sum(1 for r in rows if r["order"] == "object_first"),
             "subject_is_study": sum(1 for r in rows if r["order"] == "subject_is_study"),
             "not_in_quote": sum(1 for r in rows if r["order"] == "not_in_quote")}
    lines += ["", "核验 %d 条：主谓序一致 %d，宾语先出现 %d，主语为论文本身 %d，引句未含实体名 %d。" % (
        stats["checked"], stats["subject_first"], stats["object_first"],
        stats["subject_is_study"], stats["not_in_quote"])]
    return "\n".join(lines) + "\n", stats


def write_all(out_dir: Path, nodes, edges, queries, docs, alignment, stats) -> dict:
    out_dir = Path(out_dir)
    ev, ev_stats = evidence_index(edges, docs)
    ml, ml_stats = merge_log(alignment)
    cvg, cvg_stats = coverage(nodes, edges, queries, stats, alignment)
    dirm, dir_stats = _direction_markdown(direction_check(edges, nodes))
    (out_dir / "evidence_index.md").write_text(ev, encoding="utf-8")
    (out_dir / "merge_log.md").write_text(ml, encoding="utf-8")
    (out_dir / "coverage.md").write_text(cvg, encoding="utf-8")
    (out_dir / "direction_check.md").write_text(dirm, encoding="utf-8")
    counts = {"evidence": ev_stats, "merges": ml_stats, "coverage": cvg_stats, "direction": dir_stats}
    (out_dir / "review_bundle.json").write_text(json.dumps(counts, ensure_ascii=False, indent=1),
                                                encoding="utf-8")
    return counts
