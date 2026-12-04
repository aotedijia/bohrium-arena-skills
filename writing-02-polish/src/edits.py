"""Edit records: the unit of accountability for a polish.

One row is one local change, not a rewritten sentence:

    {"unit_id": "p02s01", "kind": "grammar", "before": "was analysed by us",
     "after": "we analysed", "reason": "主动语态，施事更清楚；语义不变", "hedge_change": "kept"}

`before` must occur in the source unit and `after` must occur in the revised unit, so every row
is checkable by string search. Rows are applied in file order with a moving cursor, which keeps
overlapping edits deterministic. A row may also replace a whole unit (`unit_text`) or insert
after an anchor (`insert_after`); both are marked as such in the change log.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from util import norm, read_jsonl, words

KINDS = {
    "grammar", "terminology", "register", "clarity", "concision", "hedge", "structure",
    "format", "translation", "number", "citation",
}
HEDGE_CHANGES = {"kept", "strengthened", "weakened"}
REQUIRED = ("unit_id", "kind", "before", "after", "reason")


def _tokens(text):
    return re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]|[^\w\s]", text)


def load(path, doc):
    """Parse and structurally validate edit rows. Returns (rows, errors)."""
    by_id = {u["unit_id"]: u for u in doc["units"]}
    rows, errors = [], []
    for i, raw in enumerate(read_jsonl(path), 1):
        if "__parse_error__" in raw:
            errors.append({"row": i, "code": "json_error", "detail": raw["__parse_error__"]})
            continue
        row = dict(raw)
        row["_row"] = i
        if row.get("unit_id") not in by_id:
            errors.append({"row": i, "code": "unknown_unit", "unit_id": row.get("unit_id")})
            continue
        kind = str(row.get("kind", "")).lower()
        if kind not in KINDS:
            errors.append({"row": i, "code": "unknown_kind", "kind": kind})
            continue
        row["kind"] = kind
        if not str(row.get("reason", "")).strip():
            errors.append({"row": i, "code": "missingreason", "unit_id": row["unit_id"]})
            continue
        has_before = bool(str(row.get("before", "")))
        has_insert = bool(str(row.get("insert_after", "")))
        hasrewrite = bool(str(row.get("unit_text", "")))
        if not (has_before or has_insert or hasrewrite):
            errors.append({"row": i, "code": "empty_edit", "unit_id": row["unit_id"]})
            continue
        if has_before and row["before"] == row.get("after", ""):
            errors.append({"row": i, "code": "no_op", "unit_id": row["unit_id"]})
            continue
        hc = str(row.get("hedge_change", "") or "").lower()
        if hc and hc not in HEDGE_CHANGES:
            errors.append({"row": i, "code": "unknown_hedge_change", "value": hc})
            continue
        row["hedge_change"] = hc
        rows.append(row)
    return rows, errors


def apply(doc, rows):
    """Apply rows to unit texts. Returns (texts, applied, rejected)."""
    by_id = {u["unit_id"]: u for u in doc["units"]}
    grouped = {}
    for row in rows:
        grouped.setdefault(row["unit_id"], []).append(row)

    texts, applied, rejected = {}, [], []
    for uid, unit in by_id.items():
        cur = unit["text"]
        cursor = 0
        shift = 0  # current-coordinate -> source-coordinate offset
        for row in grouped.get(uid, []):
            if str(row.get("unit_text", "")).strip():
                cur = row["unit_text"]
                cursor = len(cur)
                applied.append(dict(row, _applied="rewrite", src_start=0, src_end=len(unit["text"]),
                                    dst_start=0, dst_end=len(cur)))
                continue
            if str(row.get("insert_after", "")):
                anchor = row["insert_after"]
                idx = cur.find(anchor, cursor)
                if idx < 0:
                    idx = cur.find(anchor)
                    if idx >= 0:
                        row = dict(row, _out_of_order=True)
                if idx < 0:
                    rejected.append({"row": row.get("_row"), "unit_id": uid,
                                     "code": "anchor_not_found", "text": anchor[:60]})
                    continue
                pos = idx + len(anchor)
                new = row.get("after", "")
                cur = cur[:pos] + new + cur[pos:]
                cursor = pos + len(new)
                applied.append(dict(row, _applied="insert", src_start=pos - shift, src_end=pos - shift,
                                    dst_start=pos, dst_end=pos + len(new)))
                shift += len(new)
                continue
            before = row["before"]
            idx = cur.find(before, cursor)
            if idx < 0:
                idx = cur.find(before)
                if idx >= 0:
                    row = dict(row, _out_of_order=True)
            if idx < 0:
                rejected.append({"row": row.get("_row"), "unit_id": uid,
                                 "code": "before_not_found", "text": before[:60]})
                continue
            after = row.get("after", "")
            cur = cur[:idx] + after + cur[idx + len(before):]
            cursor = idx + len(after)
            applied.append(dict(row, _applied="replace", src_start=idx - shift,
                                src_end=idx - shift + len(before), dst_start=idx,
                                dst_end=idx + len(after)))
            shift += len(after) - len(before)
        if cur != unit["text"]:
            texts[uid] = cur
        if cur.strip() == "" and unit["text"].strip():
            rejected.append({"row": "-", "unit_id": uid, "code": "unit_emptied",
                             "text": unit["text"][:60]})
    return texts, applied, rejected


def revised_units(doc, texts):
    out = []
    for u in doc["units"]:
        copy = dict(u)
        copy["text"] = texts.get(u["unit_id"], u["text"])
        copy["edited"] = u["unit_id"] in texts
        out.append(copy)
    return out


def diff_units(doc, revised_text):
    """Fallback path: derive unit-level ops from a fully rewritten document."""
    import hedge
    import units as unit_mod
    rebuilt = unit_mod.build(revised_text)
    ops, rejected = [], []
    if len(rebuilt["units"]) != len(doc["units"]):
        rejected.append({"row": "-", "unit_id": "-", "code": "unit_count_mismatch",
                         "text": "%d -> %d" % (len(doc["units"]), len(rebuilt["units"]))})
        n = min(len(doc["units"]), len(rebuilt["units"]))
    else:
        n = len(doc["units"])
    for a, b in zip(doc["units"][:n], rebuilt["units"][:n]):
        if norm(a["text"]) == norm(b["text"]):
            continue
        kind, reason = classify(a["text"], b["text"])
        before_tier = (a.get("hedge") or {}).get("tier")
        if before_tier is None:
            before_tier = hedge.tier(a["text"], unit_mod.detect_language(a["text"]))[0]
        after_tier = (b.get("hedge") or {}).get("tier")
        if after_tier is None:
            after_tier = hedge.tier(b["text"], unit_mod.detect_language(b["text"]))[0]
        hc = hedge.direction(before_tier, after_tier) if before_tier != after_tier else ""
        ops.append({
            "unit_id": a["unit_id"], "kind": kind, "before": a["text"], "after": b["text"],
            "reason": reason, "unit_text": b["text"],
            "auto_diff": True, "hedge_change": hc,
        })
    return ops, rejected


HEDGES = ("may", "might", "could", "suggest", "suggests", "appear", "appears", "likely",
          "potentially", "possibly", "tend", "tends", "associated", "correlat", "可能", "或许",
          "提示", "倾向于", "相关", "尚需", "有待")
PASSIVE = re.compile(r"\b(was|were|is|are|been|be)\s+(\w+ed|analysed|analyzed|measured|shown)\b", re.I)


def classify(before, after):
    """Name what an automatic unit diff actually changed, so the change log reads like a review note
    instead of "whole-text diff, no reason given"."""
    import re as re
    b, a = before or "", after or ""
    low_b, low_a = b.lower(), a.lower()
    dropped = [h for h in HEDGES if h in low_b and h not in low_a]
    added = [h for h in HEDGES if h in low_a and h not in low_b]
    if dropped:
        return "hedge", "断言强度被加强（删除限定词 %s）：确认是否有充分证据支持" % "、".join(dropped[:3])
    if added:
        return "hedge", "断言强度被削弱（新增限定词 %s）：确认是否符合原意" % "、".join(added[:3])
    if re.findall(r"\d+(?:\.\d+)?", b) != re.findall(r"\d+(?:\.\d+)?", a):
        return "number", "数字或单位发生变化：逐项核对来源与量纲"
    if bool(PASSIVE.search(b)) != bool(PASSIVE.search(a)):
        if PASSIVE.search(b) and not PASSIVE.search(a):
            return "clarity", "改为主动语态，施事更明确；信息不变"
        return "clarity", "改为被动语态：确认施事是否需要出现"
    if re.search(r"\b(a|an|the)\b", low_b) or re.search(r"\b(a|an|the)\b", low_a):
        if re.findall(r"\b(a|an|the)\b", low_b) != re.findall(r"\b(a|an|the)\b", low_a):
            return "grammar", "冠词用法修正（可数性与特指关系）"
    if re.search(r"\b(was|were|is|are|has|have)\b", low_b) and re.search(r"\b(was|were|is|are|has|have)\b", low_a):
        if re.search(r"\b(was|were|is|are|has|have)\b", low_b).group(0) != re.search(
                r"\b(was|were|is|are|has|have)\b", low_a).group(0):
            return "grammar", "时态统一（方法/结果与叙述时态一致）"
    if len(a) < len(b) * 0.8:
        return "concision", "精简冗余表达，保留原信息"
    return "clarity", "调整语序或措辞使表达清楚，未改变信息"


def changed_words(a, b):
    sa, sb = _tokens(a), _tokens(b)
    added = removed = 0
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, sa, sb, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed


def coverage(doc, texts):
    edited = [u for u in doc["units"] if u["unit_id"] in texts]
    added = removed = 0
    for u in edited:
        a, r = changed_words(u["text"], texts[u["unit_id"]])
        added += a
        removed += r
    total = sum(words(u["text"]) for u in doc["units"])
    return {
        "units": len(doc["units"]),
        "edited_units": len(edited),
        "edited_share": round(len(edited) / float(len(doc["units"])), 3) if doc["units"] else 0.0,
        "tokens_added": added,
        "tokensremoved": removed,
        "words_before": total,
        "words_after": total + added - removed,
    }
