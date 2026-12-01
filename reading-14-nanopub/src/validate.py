"""Validate claims against the paper and the relation vocabulary.

Two kinds of findings:

* blocking - the claim cannot be trusted as a knowledge unit: missing field,
  unknown relation, type mismatch, evidence quote not found in the cited block,
  block id that does not exist, duplicated triple.
* warning  - the claim is usable but needs a human look: still marked as draft,
  over-broad scope without a qualifier, sentence that carries several clauses.

The validator never rewrites a claim. It reports the claim id and the exact
reason, so the agent can fix the JSON and rerun.
"""
from __future__ import annotations

import re

from relations import RELATIONS, check_types, has_broad_scope

REQUIRED = ("text", "relation", "subject", "object", "evidence")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def block_index(parsed: dict) -> dict[int, dict]:
    idx = {}
    for page in parsed.get("pages", []):
        for b in page.get("blocks", []):
            if b.get("id"):
                idx[b["id"]] = {"text": b.get("text") or "", "page": page["page"]}
    return idx


def validate(claims: list[dict], parsed: dict) -> dict:
    blocks = block_index(parsed)
    results = []
    seen: dict[tuple, str] = {}
    for c in claims:
        blocking: list[str] = []
        warnings: list[str] = []
        cid = c.get("id") or "?"

        for field in REQUIRED:
            if not c.get(field):
                blocking.append(f"缺少字段 {field}")
        subj, obj = c.get("subject") or {}, c.get("object") or {}
        for name, ent in (("subject", subj), ("object", obj)):
            if not norm(ent.get("label", "")):
                blocking.append(f"{name}.label 为空")
            if ent.get("type") not in _types():
                blocking.append(f"{name}.type 非法：{ent.get('type')}")

        rel = c.get("relation", "")
        if rel not in RELATIONS:
            blocking.append(f"关系不在受控词表内：{rel}")
        else:
            blocking.extend(check_types(rel, subj.get("type", ""), obj.get("type", "")))

        ev = c.get("evidence") or {}
        quote = norm(ev.get("quote", ""))
        bid = ev.get("block_id")
        if not quote:
            blocking.append("evidence.quote 为空")
        elif bid not in blocks:
            blocking.append(f"evidence.block_id {bid} 在 parsed.json 中不存在")
        else:
            if quote not in norm(blocks[bid]["text"]):
                blocking.append("evidence.quote 不是所引区块原文的子串")
            if ev.get("page") and int(ev["page"]) != int(blocks[bid]["page"]):
                blocking.append(f"evidence.page {ev['page']} 与区块所在页 {blocks[bid]['page']} 不一致")
        if ev.get("type") not in ("direct", "inferred"):
            warnings.append(f"evidence.type 建议取 direct/inferred，当前 {ev.get('type')}")

        conf = c.get("confidence") or {}
        if not norm(conf.get("basis", "")):
            warnings.append("confidence.basis 为空")
        if c.get("draft"):
            warnings.append("仍标记为 draft，未确认")

        text = c.get("text", "")
        if text.count(";") >= 1 or len(re.findall(r"\b(and|but|whereas|while)\b", text, re.I)) >= 2:
            warnings.append("句子含多个分句，可能不是最小断言")
        if has_broad_scope(text) and not (c.get("qualifiers") or {}).get("scope"):
            warnings.append("断言含 all/every/only 等，但未给 scope 限定")

        key = (norm(subj.get("label", "")).lower(), rel, norm(obj.get("label", "")).lower())
        if all(key) and key in seen:
            blocking.append(f"与 {seen[key]} 三元组重复")
        elif all(key):
            seen[key] = cid

        results.append({"id": cid, "blocking": blocking, "warnings": warnings,
                        "ok": not blocking})

    blocking_total = sum(len(r["blocking"]) for r in results)
    warn_total = sum(len(r["warnings"]) for r in results)
    return {
        "claims": len(claims),
        "ok": blocking_total == 0,
        "blocking": blocking_total,
        "warnings": warn_total,
        "results": results,
        "by_reason": _by_reason(results),
    }


def _by_reason(results: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in results:
        for msg in r["blocking"]:
            key = msg.split("：")[0].split(" ")[0]
            out[key] = out.get(key, 0) + 1
        for msg in r["warnings"]:
            key = "warn:" + msg.split(" ")[0]
            out[key] = out.get(key, 0) + 1
    return out


def _types() -> set[str]:
    from relations import ENTITY_TYPES
    return set(ENTITY_TYPES)
