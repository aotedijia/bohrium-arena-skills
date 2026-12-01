"""Renumber numeric citations by first appearance and rewrite the manuscript in place.

The rewritten token is generated from the resolved records, not from the old number, so a merged
duplicate or a moved citation cannot leave a stale number behind. Occurrences that could not be
resolved are left untouched and reported, because inventing a number for them would be worse than
leaving a visible gap.
"""
from __future__ import annotations

import re

import styles


def order_of(occurrences):
    order = []
    for occ in occurrences:
        for rid in occ.get("resolved") or []:
            if rid not in order:
                order.append(rid)
    return order


def plan(occurrences, style="gbt7714", numeric=True):
    """Return (numbers, changes, skipped)."""
    if not numeric:
        return {}, [], []
    order = order_of(occurrences)
    numbers = {rid: i + 1 for i, rid in enumerate(order)}
    changes, skipped = [], []
    for occ in occurrences:
        if occ["form"] != "numeric":
            continue
        if occ.get("status") != "ok":
            skipped.append({"unit_id": occ["unit_id"], "raw": occ["raw"],
                            "reason": "未解析的编号，保持原样"})
            continue
        new_nums = [numbers[rid] for rid in occ["resolved"]]
        token = styles.citation_token(new_nums, style)
        if token != occ["raw"]:
            changes.append({
                "unit_id": occ["unit_id"], "section": occ["section"],
                "before": occ["raw"], "after": token,
                "old_numbers": occ["numbers"], "new_numbers": sorted(set(new_nums)),
                "reason": "按首次出现顺序重排编号",
            })
        occ["new_numbers"] = sorted(set(new_nums))
        occ["new_token"] = token
    return numbers, changes, skipped


def rewrite(text, occurrences):
    """Apply rewritten tokens to the manuscript; offsets are consumed from the end."""
    edits = []
    for occ in occurrences:
        token = occ.get("new_token")
        if not token or token == occ["raw"]:
            continue
        start = occ.get("offset")
        if start is None:
            continue
        edits.append((start, start + len(occ["raw"]), token))
    for start, end, token in sorted(edits, reverse=True):
        if text[start:end] != token:
            text = text[:start] + token + text[end:]
    return text


def verify_order(text, occurrences):
    """Numbers must appear in non-decreasing order of first appearance."""
    seen, order, problems = set(), [], []
    for occ in occurrences:
        for num in occ.get("new_numbers") or []:
            if num not in seen:
                seen.add(num)
                order.append(num)
    expected = sorted(order)
    if order != expected:
        problems.append({"issue": "编号未按首次出现顺序", "order": order[:30]})
    if order and order[0] != 1:
        problems.append({"issue": "编号未从 1 开始", "first": order[0]})
    gaps = [n for n in range(1, (max(order) if order else 0) + 1) if n not in seen]
    if gaps:
        problems.append({"issue": "编号不连续", "missing": gaps[:20]})
    return problems


def unused(library, occurrences):
    cited = {rid for occ in occurrences for rid in occ.get("resolved") or []}
    return [rec for rec in library if rec["id"] not in cited]


def duplicates_left(occurrences):
    dupes = []
    for occ in occurrences:
        if len(occ.get("resolved") or []) != len(set(occ.get("resolved") or [])):
            dupes.append({"unit_id": occ["unit_id"], "raw": occ["raw"],
                          "resolved": occ["resolved"]})
    return dupes
