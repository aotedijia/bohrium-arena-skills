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

_NEG_EN_RE = re.compile(
    r"\b(?:not|no|never|without|cannot|can't|doesn't|don't|didn't|won't|isn't|aren't|"
    r"wasn't|weren't|fails?\s+to|unable\s+to|lacks?|neither|nor)\b",
    re.I,
)
_NEG_ZH_RE = re.compile(r"(?:并非|没有|未能|无法|不能|不会|并不|不需|不依赖|未见|无明显)")
_AFFIRM_RELS = {"achieves", "improves", "reduces", "outperforms", "requires", "causes", "uses", "produces"}
_NEG_REL_VERB_RE = re.compile(
    r"\b(?:not|never|no|cannot|can't|doesn't|don't|didn't)\s+"
    r"(?:require|improve|achieve|outperform|cause|use|produce|reduce|increase|decrease)\w*|"
    r"(?:不|未|没有|无法|不能)(?:需要|依赖|提升|提高|达到|优于|导致|使用|采用|产生|降低|减少)",
    re.I,
)
_NEG_OBJ_RE = re.compile(r"\b(?:unpaired|non-|no\s|without|zero|lack)\b|无|非", re.I)
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "has", "have",
    "been", "into", "over", "than", "our", "their", "its", "can", "may", "will", "not", "all",
    "using", "used", "method", "model", "result", "paper", "study", "approach",
}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def norm_quote(s: str) -> str:
    """Normalize PDF line-break hyphens, smart quotes, dashes, and whitespace for quote matching."""
    if not s:
        return ""
    s = s.replace("\u2018", "'").replace("\u2019", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    s = re.sub(r"([A-Za-z])-\s+([a-z])", r"\1\2", s)
    return re.sub(r"\s+", " ", s).strip()


def has_negation(s: str) -> bool:
    if not s:
        return False
    return bool(_NEG_EN_RE.search(s) or _NEG_ZH_RE.search(s))


def _content_tokens(s: str) -> set[str]:
    low = norm_quote(s).lower()
    en = {t for t in re.findall(r"[a-z0-9][a-z0-9\-_]{1,}", low) if t not in _STOPWORDS}
    zh_runs = re.findall(r"[\u4e00-\u9fff]{2,}", low)
    zh: set[str] = set()
    for run in zh_runs:
        for i in range(len(run) - 1):
            zh.add(run[i : i + 2])
    return en | zh


def block_index(parsed: dict) -> dict[int, dict]:
    idx = {}
    for page in parsed.get("pages", []):
        for b in page.get("blocks", []):
            if b.get("id") is not None:
                idx[b["id"]] = {"text": b.get("text") or "", "page": page["page"]}
    for cap in parsed.get("captions", []):
        bid = cap.get("block_id")
        if bid is not None and bid not in idx:
            idx[bid] = {"text": cap.get("text") or "", "page": cap.get("page", 1)}
    return idx


def _media_index(parsed: dict) -> tuple[dict[str, dict], dict[str, dict]]:
    tables: dict[str, dict] = {}
    for t in parsed.get("tables", []) + parsed.get("table_images", []):
        tid = t.get("id")
        if tid:
            parts = [t.get("caption") or "", t.get("markdown") or "", t.get("text") or ""]
            tables[str(tid)] = {"text": " ".join(p for p in parts if p), "page": t.get("page")}
    figures: dict[str, dict] = {}
    for f in parsed.get("figures", []):
        fid = f.get("id")
        if fid:
            figures[str(fid)] = {
                "text": f.get("caption") or "",
                "page": f.get("page"),
                "caption_block": f.get("caption_block"),
            }
    return tables, figures


def validate(claims: list[dict], parsed: dict) -> dict:
    blocks = block_index(parsed)
    tables_idx, figures_idx = _media_index(parsed)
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
        quote_n = norm_quote(quote)
        bid = ev.get("block_id")
        tid = ev.get("table_id")
        fid = ev.get("figure_id")
        if not quote:
            blocking.append("evidence.quote 为空")
        elif bid is not None and bid in blocks:
            if quote_n not in norm_quote(blocks[bid]["text"]):
                blocking.append("evidence.quote 不是所引区块原文的子串")
            if ev.get("page") and int(ev["page"]) != int(blocks[bid]["page"]):
                blocking.append(f"evidence.page {ev['page']} 与区块所在页 {blocks[bid]['page']} 不一致")
        elif tid and str(tid) in tables_idx:
            trec = tables_idx[str(tid)]
            if trec["text"] and quote_n not in norm_quote(trec["text"]):
                blocking.append(f"evidence.quote 未在表 {tid} 题注/文本中匹配")
            if ev.get("page") and trec.get("page") and int(ev["page"]) != int(trec["page"]):
                blocking.append(f"evidence.page {ev['page']} 与表 {tid} 所在页 {trec['page']} 不一致")
        elif fid and str(fid) in figures_idx:
            frec = figures_idx[str(fid)]
            if frec["text"] and quote_n not in norm_quote(frec["text"]):
                blocking.append(f"evidence.quote 未在图 {fid} 题注中匹配")
            if ev.get("page") and frec.get("page") and int(ev["page"]) != int(frec["page"]):
                blocking.append(f"evidence.page {ev['page']} 与图 {fid} 所在页 {frec['page']} 不一致")
        else:
            blocking.append(f"evidence.block_id {bid} 在 parsed.json 中不存在")

        if ev.get("type") not in ("direct", "inferred"):
            warnings.append(f"evidence.type 建议取 direct/inferred，当前 {ev.get('type')}")

        # Polarity / negation conflict check between assertion and evidence quote
        text = c.get("text", "")
        if text and quote:
            if has_negation(text) != has_negation(quote):
                blocking.append("极性冲突：断言与证据引文的否定极性不一致")
            elif rel in _AFFIRM_RELS and _NEG_REL_VERB_RE.search(quote) and not _NEG_OBJ_RE.search(obj.get("label", "")):
                blocking.append(f"极性冲突：证据引文否定关系动词，但关系 {rel} 未体现否定")

        # Minimal-sufficiency warnings
        if quote:
            if len(quote) > 400 or len(quote.split()) > 65:
                warnings.append("证据引文过长，可能不是最小充分片段")
            q_toks = _content_tokens(quote)
            ent_toks = _content_tokens(f"{subj.get('label', '')} {obj.get('label', '')}")
            if q_toks and ent_toks and not (q_toks & ent_toks):
                warnings.append("证据引文与主客体缺乏词汇重叠，请核验充分性")

        conf = c.get("confidence") or {}
        if not norm(conf.get("basis", "")):
            warnings.append("confidence.basis 为空")
        if c.get("draft"):
            warnings.append("仍标记为 draft，未确认")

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
