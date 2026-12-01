"""Emit extraction work files, then read them back and check every claim against the text.

A row survives only if its quote is literally in the paragraph it names and its surface form
is inside that quote. Type, subtype and relation signatures are checked against schema.py.
Rejected rows are kept with a reason: they are the material for the report's honesty section,
and they tell the extraction model what to fix on the next pass.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import schema
from util import contains, key, norm, read_jsonl, truncate

ENTITY_FIELDS = {
    "source_id": "来源标识，必须与 prepare 输出一致",
    "paragraph_id": "段落 ID，必须是该来源中存在的段落",
    "type": "实体类型，见 schema",
    "subtype": "子类型；该类型有子类型列表时必填",
    "surface": "原文中的表述（可在引文中出现的子串）",
    "quote": "支撑该实体的原文短引（须为段落原文子串）",
    "strength": "direct/reported/hedged，缺省 direct",
}
RELATION_FIELDS = {
    "source_id": "来源标识",
    "paragraph_id": "段落 ID",
    "type": "关系类型，见 schema",
    "subject_surface": "主语表述，须与已抽取实体或在本次行内给出类型",
    "object_surface": "宾语表述",
    "quote": "支撑该关系的原文短引，两个端点都须出现在引文中",
    "qualifiers": "限定条件，如 {\"metric\": \"sensitivity\", \"condition\": \"plasma, 96 CRC\"}",
}


def _para_index(docs) -> dict[tuple, dict]:
    return {(d.source_id, p["paragraph_id"]): p for d in docs for p in d.paragraphs}


def _entity_index(entities: list[dict]) -> dict[tuple, dict]:
    idx: dict[tuple, dict] = {}
    for e in entities:
        idx.setdefault((e["source_id"], key(e["surface"])), e)
    return idx


def validate_entities(rows: list[dict], docs) -> tuple[list[dict], list[dict]]:
    paras = _para_index(docs)
    accepted, rejected, seen = [], [], set()
    for row in rows:
        if "__parse_error__" in row:
            rejected.append({"reject": "json_parse_error", "detail": row["__parse_error__"], "raw": row.get("__raw__")})
            continue
        missing = [f for f in ("source_id", "paragraph_id", "type", "surface", "quote") if not row.get(f)]
        if missing:
            rejected.append({**row, "reject": "missing_field", "detail": ",".join(missing)})
            continue
        p = paras.get((row["source_id"], row["paragraph_id"]))
        if p is None:
            rejected.append({**row, "reject": "unknown_paragraph",
                             "detail": f"{row['source_id']}/{row['paragraph_id']} 不存在"})
            continue
        if not contains(p["text"], row["quote"]):
            rejected.append({**row, "reject": "quote_not_found", "detail": "引文不是该段原文子串"})
            continue
        if not contains(row["quote"], row["surface"]):
            rejected.append({**row, "reject": "surface_not_in_quote",
                             "detail": f"表述 {row['surface']!r} 不在引文中"})
            continue
        ok, why = schema.check_node_type(row["type"], row.get("subtype"))
        if not ok:
            rejected.append({**row, "reject": "bad_type", "detail": why})
            continue
        if row["type"] == "VALUE":
            value = str(row.get("value") or "").strip()
            if not value:
                rejected.append({**row, "reject": "value_missing", "detail": "VALUE 需给出 value 字段"})
                continue
            if not contains(row["quote"], value):
                rejected.append({**row, "reject": "value_not_in_quote",
                                 "detail": f"数值 {value!r} 不在引文中"})
                continue
        dedupe = (row["source_id"], row["paragraph_id"], row["type"], key(row["surface"]))
        if dedupe in seen:
            continue
        seen.add(dedupe)
        accepted.append({
            "source_id": row["source_id"],
            "paragraph_id": row["paragraph_id"],
            "type": row["type"],
            "subtype": row.get("subtype") or "",
            "surface": norm(row["surface"]),
            "quote": norm(row["quote"]),
            "strength": row.get("strength") or "direct",
            "attributes": {k: v for k, v in row.items() if k not in ENTITY_FIELDS and not k.startswith("__")},
            "implicit": False,
        })
    return accepted, rejected


PLACEHOLDERS = {"study", "this study", "the present study", "paper", "this paper", "article",
                "本研究", "本文"}


def is_placeholder(surface: str) -> bool:
    """'study'/'paper' point at the structural node of the source, not at a quoted span."""
    return (surface or "").strip().lower() in PLACEHOLDERS


def validate_relations(rows: list[dict], docs, entities: list[dict]) -> tuple[list[dict], list[dict]]:
    paras = _para_index(docs)
    ents = _entity_index(entities)
    accepted, rejected = [], []
    for row in rows:
        if "__parse_error__" in row:
            rejected.append({"reject": "json_parse_error", "detail": row["__parse_error__"], "raw": row.get("__raw__")})
            continue
        missing = [f for f in ("source_id", "paragraph_id", "type", "subject_surface", "object_surface", "quote")
                   if not row.get(f)]
        if missing:
            rejected.append({**row, "reject": "missing_field", "detail": ",".join(missing)})
            continue
        p = paras.get((row["source_id"], row["paragraph_id"]))
        if p is None:
            rejected.append({**row, "reject": "unknown_paragraph",
                             "detail": f"{row['source_id']}/{row['paragraph_id']} 不存在"})
            continue
        if not contains(p["text"], row["quote"]):
            rejected.append({**row, "reject": "quote_not_found", "detail": "引文不是该段原文子串"})
            continue
        for side in ("subject", "object"):
            surface = row[f"{side}_surface"]
            if is_placeholder(surface):
                if not row.get(f"{side}_type"):
                    rejected.append({**row, "reject": "unknown_endpoint_type",
                                     "detail": f"{side} 是占位符（study/paper），需给出 {side}_type"})
                    break
                continue
            if not contains(row["quote"], surface):
                rejected.append({**row, "reject": "endpoint_not_in_quote",
                                 "detail": f"{side} {surface!r} 不在引文中；请把引文扩到覆盖两端"})
                break
        else:
            stype = (ents.get((row["source_id"], key(row["subject_surface"]))) or {}).get("type") \
                or row.get("subject_type")
            otype = (ents.get((row["source_id"], key(row["object_surface"]))) or {}).get("type") \
                or row.get("object_type")
            if not stype or not otype:
                rejected.append({**row, "reject": "unknown_endpoint_type",
                                 "detail": "端点没有对应实体；先补实体，或在行内给出 subject_type/object_type"})
                continue
            ok, why = schema.check_relation(row["type"], stype, otype)
            if not ok:
                rejected.append({**row, "reject": "bad_signature", "detail": why})
                continue
            need = schema.RELATIONS[row["type"]]["qualifiers"]
            missing_q = [q for q in need if not (row.get("qualifiers") or {}).get(q)]
            if missing_q:
                rejected.append({**row, "reject": "missing_qualifier",
                                 "detail": f"{row['type']} 缺少 {missing_q}"})
                continue
            accepted.append({
                "source_id": row["source_id"],
                "paragraph_id": row["paragraph_id"],
                "type": row["type"],
                "subject_surface": norm(row["subject_surface"]),
                "object_surface": norm(row["object_surface"]),
                "quote": norm(row["quote"]),
                "strength": row.get("strength") or "direct",
                "polarity": row.get("polarity") or "asserted",
                "qualifiers": {k: norm(str(v)) for k, v in (row.get("qualifiers") or {}).items()},
            })
    return accepted, rejected


def apply_rows(work: Path, docs) -> dict:
    ent_rows, rel_rows = [], []
    for f in sorted(work.glob("entities*.jsonl")):
        ent_rows.extend(read_jsonl(f))
    for f in sorted(work.glob("relations*.jsonl")):
        rel_rows.extend(read_jsonl(f))
    entities, ent_rej = validate_entities(ent_rows, docs)
    relations, rel_rej = validate_relations(rel_rows, docs, entities)
    by_reason: dict[str, int] = {}
    for r in ent_rej + rel_rej:
        by_reason[r["reject"]] = by_reason.get(r["reject"], 0) + 1
    return {
        "entities": entities,
        "relations": relations,
        "entity_rows": len(ent_rows),
        "relation_rows": len(rel_rows),
        "rejected_entities": ent_rej,
        "rejected_relations": rel_rej,
        "by_reason": dict(sorted(by_reason.items())),
        "files": [f.name for f in sorted(work.glob("entities*.jsonl")) + sorted(work.glob("relations*.jsonl"))],
    }


def skeleton(doc, paragraphs: list[dict], cands: dict, rel_paras: list[dict]) -> str:
    """The work file an extraction model reads: instructions, text, candidates, schema block."""
    lines = [
        f"# 抽取工作表 — {doc.source_id}",
        "",
        f"来源：{doc.title or doc.source_id}",
        f"DOI：{doc.doi or '未提供'}　作者：{', '.join(doc.authors[:3]) or '未提供'}",
        f"段落数：{len(doc.paragraphs)}　本表列出：{len(paragraphs)} 段（实体）＋{len(rel_paras)} 段（关系）",
        "",
        "## 规则",
        "",
        "1. 只抽论文里真实出现的科研对象。宁可少抽，不要用常识补全。",
        "2. `quote` 必须逐字来自该段原文（可截取，不可改写、不可拼接）。",
        "3. `surface` 必须是 `quote` 的子串，写法与原文一致。",
        "4. 作者在本文中的做法用 `direct`；转述他人工作用 `reported`；含可能/提示的表述用 `hedged`。",
        "5. 关系方向按表：使用者→方法、被评估对象→数据集、研究→指标。不确定就不写。",
        "6. 数值单独抽成 VALUE，`value` 字段写原文数字（含 % 或小数），`qualifiers.metric` 写指标。",
        "",
        "## 输出",
        "",
        f"- 实体写入 `entities_{doc.source_id}.jsonl`，每行一个 JSON 对象。",
        f"- 关系写入 `relations_{doc.source_id}.jsonl`，每行一个 JSON 对象。",
        "- 行首 `//` 为注释，可保留；示例行以 `//` 开头，直接复制会被忽略。",
        "",
        "```json",
        json.dumps({"source_id": doc.source_id, "paragraph_id": "<段ID>", "type": "METHOD",
                    "subtype": "assay", "surface": "<原文表述>", "quote": "<原文短引>",
                    "strength": "direct"}, ensure_ascii=False),
        "```",
        "",
        "## 实体类型",
        "",
        schema.type_table(),
        "",
    ]
    if rel_paras:
        lines += ["## 关系类型", "", schema.relation_table(), ""]
    for p in paragraphs:
        lines += [f"### [{p['paragraph_id']}] {p.get('section') or ''}".rstrip(), "", p["text"], ""]
        cl = cands.get(p["paragraph_id"]) or []
        if cl:
            lines.append("候选表述（仅提示，需自行判断类型）：" + "；".join(
                f"{c['surface']}<{c['hint']}>" for c in cl[:8]))
            lines.append("")
    if rel_paras:
        lines += ["## 建议优先做关系的段落", ""]
        for p in rel_paras:
            lines.append(f"- `{p['paragraph_id']}`（线索：{', '.join(p.get('_rel_cues') or [])}）")
            for s in p.get("_sentences") or []:
                lines.append(f"  - {s}")
        lines.append("")
    return "\n".join(lines)
