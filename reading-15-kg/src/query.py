"""Executed queries over the assembled graph.

Every query returns rows plus the evidence that produced them, and states what it could not
determine. Queries never aggregate values across papers: a number from paper A and a number
from paper B stay in separate rows with their own conditions, even when the metric is the
same.
"""
from __future__ import annotations

from util import norm


def _by_id(nodes: list[dict]) -> dict[str, dict]:
    return {n["node_id"]: n for n in nodes}


def out_edges(edges: list[dict], node_id: str, rtype: str | None = None) -> list[dict]:
    return [e for e in edges if e["subject"] == node_id and (rtype is None or e["type"] == rtype)]


def in_edges(edges: list[dict], node_id: str, rtype: str | None = None) -> list[dict]:
    return [e for e in edges if e["object"] == node_id and (rtype is None or e["type"] == rtype)]


def _ev(row: dict) -> dict:
    return {"source_id": row["source_id"], "paragraph_id": row.get("paragraph_id"),
            "quote": row.get("quote", "")}


def q_evidence(nodes, edges, docs, label: str) -> dict:
    target = _find(nodes, label)
    if not target:
        return _empty("concept_evidence", f"图中没有与 {label!r} 对应的节点", label)
    rows = []
    for m in target["mentions"]:
        rows.append({"source_id": m["source_id"], "paragraph_id": m["paragraph_id"],
                     "surface": m["surface"], "strength": m["strength"], "quote": m["quote"]})
    per_source: dict[str, int] = {}
    seen_spans = set()
    for m in target["mentions"]:
        span = (m["source_id"], m["paragraph_id"], (m.get("quote") or "")[:120])
        if span in seen_spans:
            continue
        seen_spans.add(span)
        per_source[m["source_id"]] = per_source.get(m["source_id"], 0) + 1
    spans = len(seen_spans)
    surfaces = sorted({m["surface"] for m in target["mentions"]})
    limits = []
    if spans == 1:
        limits.append("仅一处提及，证据单一")
    if target.get("implicit"):
        limits.append("该节点由关系端点隐式建立，未单独抽取实体行")
    return {
        "kind": "concept_evidence",
        "question": f"“{target['label']}”在图谱中的全部出现位置与原文依据是什么？",
        "params": {"node_id": target["node_id"], "type": target["type"], "subtype": target["subtype"]},
        "rows": rows,
        "answer": f"{target['type']}/{target['subtype'] or '-'}，{spans} 处提及（{len(surfaces)} 种写法："
                  f"{'、'.join(surfaces)}），覆盖 {len(per_source)} 篇"
                  f"（{'、'.join(f'{k}:{v}' for k, v in sorted(per_source.items()))}）；"
                  f"别名 {', '.join(target['aliases']) or '无'}；合并依据 {', '.join(target['merge_basis']) or '无'}",
        "counts": {"spans": spans, "surface_forms": len(surfaces), "rows": len(rows),
                   "per_source": per_source},
        "evidence": rows,
        "limits": limits,
    }


def q_relations(nodes, edges, docs, label: str, rtype: str | None = None) -> dict:
    target = _find(nodes, label)
    if not target:
        return _empty("relations_of", f"图中没有与 {label!r} 对应的节点", label)
    outs = out_edges(edges, target["node_id"], rtype)
    ins = in_edges(edges, target["node_id"], rtype)
    rows = [{"direction": "→", "relation": e["type"], "other": e["object_label"],
             "other_type": e["object_type"], "source_id": e["source_id"],
             "paragraph_id": e["paragraph_id"], "quote": e["quote"]} for e in outs]
    rows += [{"direction": "←", "relation": e["type"], "other": e["subject_label"],
              "other_type": e["subject_type"], "source_id": e["source_id"],
              "paragraph_id": e["paragraph_id"], "quote": e["quote"]} for e in ins]
    limits = []
    if not rows:
        limits.append("该节点没有任何已核验的关系；可能是实体已抽到但关系未抽到")
    return {
        "kind": "relations_of",
        "question": f"“{target['label']}”与图中哪些对象相连，方向如何？",
        "params": {"node_id": target["node_id"], "relation": rtype},
        "rows": rows,
        "answer": f"出边 {len(outs)} 条、入边 {len(ins)} 条；"
                  + ("、".join(f"{r['direction']}{r['relation']}→{r['other']}" for r in rows[:6]) or "无"),
        "evidence": [_ev({"source_id": r["source_id"], "paragraph_id": r["paragraph_id"],
                          "quote": r["quote"]}) for r in rows],
        "limits": limits,
    }


def q_cross_paper(nodes, edges, docs, rtype: str = "uses_method") -> dict:
    """Same concept, two papers: show both sides side by side, never as one finding."""
    ids = _by_id(nodes)
    studies = {n["sources"][0]: n for n in nodes if n["type"] == "STUDY"}
    shared = [n for n in nodes if len(n["sources"]) > 1 and n["type"] in ("METHOD", "MATERIAL", "TASK", "METRIC")]
    rows = []
    for concept in shared:
        per_source: dict[str, list[dict]] = {}
        for e in edges:
            if e["type"] != rtype or e["object"] != concept["node_id"]:
                continue
            study = ids.get(e["subject"])
            if not study or study["type"] != "STUDY":
                continue
            datasets = [ids[x["object"]]["label"] for x in out_edges(edges, study["node_id"], "evaluates_on")
                        if x["object"] in ids]
            per_source.setdefault(e["source_id"], []).append({
                "study": study["label"], "datasets": datasets,
                "paragraph_id": e["paragraph_id"], "quote": e["quote"],
            })
        if len(per_source) < 2:
            continue
        rows.append({
            "concept": concept["label"], "node_id": concept["node_id"],
            "type": concept["type"], "merge_basis": concept["merge_basis"],
            "per_source": per_source,
            "same_context": False,
        })
    limits = ["跨篇相同的是方法/材料的概念名称，不是同一样本、同一队列或同一实验条件；" 
              "各篇的队列与数值分别记录，未合并成一个结论"]
    if not rows:
        limits.append(f"没有在 ≥2 篇中找到同时出现的 {rtype} 概念（可能是抽取覆盖不足）")
    return {
        "kind": "cross_paper",
        "question": f"两篇材料中同名的方法/材料概念，各自用在什么情境下（关系 {rtype}）？",
        "params": {"relation": rtype},
        "rows": rows,
        "answer": f"{len(rows)} 个概念在两篇中同时出现；每个概念下按来源分列其研究与数据集"
                  if rows else "未发现跨篇同名概念",
        "evidence": [_ev({"source_id": sid, "paragraph_id": r["paragraph_id"], "quote": r["quote"]})
                     for row in rows for sid, lst in row["per_source"].items() for r in lst],
        "limits": limits,
    }


def q_values(nodes, edges, docs, metric_label: str | None = None) -> dict:
    ids = _by_id(nodes)
    values = [n for n in nodes if n["type"] == "VALUE"]
    if metric_label:
        values = [v for v in values
                  if metric_label.lower() in str(v.get("attributes", {}).get("metric", "")).lower()
                  or metric_label.lower() in v["label"].lower()]
    rows = []
    for v in values:
        for m in v["mentions"]:
            rows.append({
                "value": v.get("attributes", {}).get("value") or v["label"],
                "metric": v.get("attributes", {}).get("metric", ""),
                "condition": v.get("attributes", {}).get("condition", ""),
                "source_id": m["source_id"], "paragraph_id": m["paragraph_id"], "quote": m["quote"],
            })
    rows.sort(key=lambda r: (r["metric"], r["source_id"]))
    per_source: dict[str, int] = {}
    for r in rows:
        per_source[r["source_id"]] = per_source.get(r["source_id"], 0) + 1
    limits = ["不同论文的队列、切点与检测平台不同，数值不可相加、不可取均值，也不可互相替代"]
    seen: dict[str, set] = {}
    for r in rows:
        seen.setdefault(r["value"], set()).add(r["source_id"])
    collisions = sorted(v for v, s in seen.items() if len(s) > 1)
    if collisions:
        limits.insert(0, f"{'、'.join(collisions)} 在两篇中都出现，但对应不同标志物、队列与切点，"
                          f"保留为独立记录，未合并成一个数值")
    return {
        "kind": "values",
        "question": "各篇报告的数值结果分别是多少（按来源分列，不汇总）？",
        "params": {"metric": metric_label},
        "rows": rows,
        "answer": f"{len(rows)} 个数值，来源分布 {'、'.join(f'{k}:{v}' for k, v in sorted(per_source.items()))}",
        "evidence": [_ev(r) for r in rows],
        "limits": limits,
    }


def q_alignment(nodes, edges, docs, alignment: dict) -> dict:
    rows = []
    for m in alignment.get("merges", []):
        rows.append({"kind": m["kind"], "action": "merged", "surfaces": " / ".join(m["surfaces"]),
                     "sources": "、".join(m["sources"]), "basis": m["kind"],
                     "evidence": (m.get("evidence") or {}).get("quote")
                     or (m.get("evidence") or {}).get("id", "")})
    for c in alignment.get("conflicts", []):
        rows.append({"kind": c["kind"], "action": "kept separate",
                     "surfaces": " / ".join(c.get("surfaces") or [c.get("abbr", "")]),
                     "sources": "、".join(c.get("sources", [])), "basis": c.get("reason", ""),
                     "evidence": ""})
    for r in alignment.get("review", []):
        rows.append({"kind": r["kind"], "action": "pending review",
                     "surfaces": " / ".join(r["surfaces"]), "sources": "、".join(r["sources"]),
                     "basis": f"字面相似 {r['similarity']}", "evidence": ""})
    return {
        "kind": "alignment",
        "question": "跨篇哪些表述被判为同一对象，哪些明确不能合并，依据是什么？",
        "params": {},
        "rows": rows,
        "answer": f"合并 {len(alignment.get('merges', []))} 组、阻断 {len(alignment.get('conflicts', []))} 组、"
                  f"待复核 {len(alignment.get('review', []))} 组",
        "evidence": [],
        "limits": ["合并只依据 schema 列出的四种依据之一；无依据的字面相似一律保留为待复核，不自动合并"],
    }


def q_coverage(nodes, edges, docs, stats: dict) -> dict:
    rows = [{"source_id": sid, **v} for sid, v in stats["coverage"].items()]
    return {
        "kind": "coverage",
        "question": "图谱覆盖了多少段落、每篇抽到多少实体，哪些类型缺失？",
        "params": {},
        "rows": rows,
        "answer": f"节点 {stats['nodes']}、边 {stats['edges']}、"
                  f"跨篇共享节点 {stats['cross_source_nodes']}；类型分布 {stats['by_type']}",
        "evidence": [],
        "limits": [f"未覆盖段落：{_uncovered(docs, stats)}"] if _uncovered(docs, stats) != "无" else [],
    }


def _uncovered(docs, stats) -> str:
    missing = []
    for doc in docs:
        cov = stats["coverage"].get(doc.source_id, {})
        if cov.get("paragraphs_cited", 0) < cov.get("paragraphs", 0):
            missing.append(f"{doc.source_id} 少 {cov['paragraphs'] - cov['paragraphs_cited']} 段")
    return "；".join(missing) or "无"


def _find(nodes, label: str) -> dict | None:
    low = norm(label).lower()
    for n in nodes:
        if n["label"].lower() == low:
            return n
    for n in nodes:
        if low in n["label"].lower() or any(low in a.lower() for a in n["aliases"]):
            return n
    return None


def _empty(kind: str, why: str, label: str) -> dict:
    return {"kind": kind, "question": f"“{label}”", "params": {"label": label}, "rows": [],
            "answer": "无结果", "evidence": [], "limits": [why]}


def run_all(nodes, edges, docs, alignment: dict, stats: dict) -> list[dict]:
    """Six queries with parameters derived from the graph, so they run on any corpus."""
    ids = _by_id(nodes)
    concepts = [n for n in nodes if n["type"] in ("METHOD", "MATERIAL", "TASK", "METRIC")]
    concepts.sort(key=lambda n: (-len(n["mentions"]), -len(n["sources"]), n["label"]))
    top = concepts[0]["label"] if concepts else "study"
    methods = [n for n in nodes if n["type"] == "METHOD"]
    methods.sort(key=lambda n: (-len(out_edges(edges, n["node_id"])) - len(in_edges(edges, n["node_id"])), n["label"]))
    metric_names: dict[str, int] = {}
    for v in nodes:
        if v["type"] == "VALUE":
            m = str(v.get("attributes", {}).get("metric", ""))
            if m:
                metric_names[m] = metric_names.get(m, 0) + 1
    metric = max(metric_names, key=metric_names.get) if metric_names else None
    queries = [
        q_evidence(nodes, edges, docs, top),
        q_relations(nodes, edges, docs, methods[0]["label"] if methods else top),
        q_cross_paper(nodes, edges, docs, "uses_method"),
        q_cross_paper(nodes, edges, docs, "analyzes_material"),
        q_values(nodes, edges, docs, None),
        q_alignment(nodes, edges, docs, alignment),
        q_coverage(nodes, edges, docs, stats),
    ]
    for i, q in enumerate(queries, 1):
        q["query_id"] = f"Q{i}"
    return queries


def render_markdown(queries: list[dict], docs) -> str:
    lines = ["# 查询结果（实际执行）", "",
             f"语料：{'；'.join(f'{d.source_id} = {d.doi or d.title}' for d in docs)}", ""]
    for q in queries:
        lines += [f"## {q['query_id']} {q['question']}", "", f"- 类型：`{q['kind']}`",
                  f"- 参数：`{q['params']}`", f"- 结果：{q['answer']}", ""]
        rows = q["rows"]
        if rows:
            head = list(rows[0].keys())
            lines.append("| " + " | ".join(head) + " |")
            lines.append("| " + " | ".join("---" for _ in head) + " |")
            for r in rows[:24]:
                cells = []
                for h in head:
                    v = r[h]
                    if isinstance(v, dict):
                        parts = []
                        for k, x in v.items():
                            if isinstance(x, list):
                                names = []
                                for item in x:
                                    if isinstance(item, dict):
                                        ds = item.get("datasets") or []
                                        names.append(f"{item.get('study', '')}[{','.join(ds) or '-'}]")
                                    else:
                                        names.append(str(item))
                                parts.append(f"{k}:{' / '.join(names)}")
                            else:
                                parts.append(f"{k}:{x}")
                        v = "；".join(parts)
                    elif isinstance(v, list):
                        v = "、".join(map(str, v))
                    cells.append(str(v).replace("|", "\\|")[:160])
                lines.append("| " + " | ".join(cells) + " |")
            if len(rows) > 24:
                lines.append(f"| … | 共 {len(rows)} 行，完整数据见 queries.json |")
            lines.append("")
        ev = [e for e in q["evidence"] if e.get("quote")][:5]
        if ev:
            lines += ["支撑引文：", ""]
            for e in ev:
                lines.append(f"- `{e['source_id']}/{e['paragraph_id']}`：{e['quote'][:220]}")
            lines.append("")
        if q["limits"]:
            lines += ["无法确定 / 边界：", ""] + [f"- {x}" for x in q["limits"]] + [""]
    return "\n".join(lines)
