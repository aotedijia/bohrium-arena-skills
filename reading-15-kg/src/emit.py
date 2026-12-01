"""Map produced artifacts onto the case's output_contract.

The contract key names are not fixed by the task, so mapping is by whole word, not by
substring: `knowledge_graph` must not match the `edge` rule. A key that cannot be matched
stays null and is listed in `contract_fields_unmapped`; it is never filled with a placeholder.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CONTRACT_KEYS = ("output_contract", "outputs_contract", "outputs", "required_outputs",
                 "expected_outputs", "deliverables")

RULES: list[tuple[tuple[str, ...], str]] = [
    (("trig", "ttl", "turtle", "rdf", "triple", "triples", "sparql"), "graph.trig"),
    (("query", "queries", "answer", "answers", "查询"), "queries.json"),
    (("align", "alignment", "alias", "aliases", "merge", "merges", "resolution", "对齐", "归一", "合并"), "alignment.json"),
    (("check", "checks", "validation", "validate", "qa", "verify", "audit", "核验", "自检"), "checks.json"),
    (("evidence", "provenance", "locator", "citation", "citations", "quote", "quotes", "证据", "来源", "原文"), "edges.csv"),
    (("node", "nodes", "entity", "entities", "实体"), "nodes.csv"),
    (("edge", "edges", "relation", "relations", "statement", "关系", "三元组"), "edges.csv"),
    (("graph", "kg", "knowledge", "json", "图谱", "数据"), "graph.json"),
    (("report", "summary", "markdown", "readme", "报告", "说明"), "queries.md"),
    (("uncertain", "uncertainty", "limit", "limits", "caveat", "gap", "不确定", "局限"), "alignment.json"),
    (("source", "sources", "corpus", "manifest", "paper", "papers", "meta", "metadata", "语料"), "corpus.json"),
]
TOKEN_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")


def load_contract(case_path: Path | None) -> tuple[dict, dict]:
    if case_path is None or not case_path.exists():
        return {}, {}
    try:
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return {}, {}
    contract: dict = {}
    for key in CONTRACT_KEYS:
        val = case.get(key)
        if isinstance(val, dict):
            contract = val
            break
        if isinstance(val, list):
            contract = {str(v): "any" for v in val}
            break
    return case, contract


def tokens(name: str) -> set[str]:
    low = name.lower()
    return {t for t in TOKEN_RE.split(low) if t} | {low}


def map_field(name: str, out_dir: Path) -> tuple[bool, object]:
    words = tokens(name)
    for keys, target in RULES:
        if not (words & set(keys)) and not any(k in name.lower() for k in keys if not k.isascii()):
            continue
        if (out_dir / target).is_file():
            return True, target
    return False, None
