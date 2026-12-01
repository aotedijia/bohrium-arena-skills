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
            errors.append({"row": i, "code": "missing_reason", "unit_id": row["unit_id"]})
            continue
        has_before = bool(str(row.get("before", "")))
        has_insert = bool(str(row.get("insert_after", "")))
        has_rewrite = bool(str(row.get("unit_text", "")))
        if not (has_before or has_insert or has_rewrite):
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
        ops.append({
            "unit_id": a["unit_id"], "kind": "clarity", "before": a["text"], "after": b["text"],
            "reason": "整稿差异推导（未提供逐条理由）", "unit_text": b["text"],
            "auto_diff": True, "hedge_change": "",
        })
    return ops, rejected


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
        "tokens_removed": removed,
        "words_before": total,
        "words_after": total + added - removed,
    }
