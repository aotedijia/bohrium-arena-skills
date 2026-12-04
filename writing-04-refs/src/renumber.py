"""Renumber numeric citations by first appearance and rewrite the manuscript in place.

The rewritten token is generated from the resolved records, not from the old number, so a merged
duplicate or a moved citation cannot leave a stale number behind. Occurrences that could not be
resolved are left untouched and reported, because inventing a number for them would be worse than
leaving a visible gap.
"""
from __future__ import annotations

import re

import model
import styles
from util import has_cjk


def order_of(occurrences):
    order = []
    for occ in occurrences:
        for rid in occ.get("resolved") or []:
            if rid not in order:
                order.append(rid)
    return order


def _year_suffixes(library, occurrences):
    cited = {rid for occ in occurrences for rid in occ.get("resolved") or []}
    groups = {}
    for rec in library or []:
        if rec["id"] not in cited:
            continue
        key = (model.surname(rec).lower(), model.year_of(rec))
        if key[0] and key[1]:
            groups.setdefault(key, []).append(rec["id"])
    suffixes = {}
    for ids in groups.values():
        if len(ids) > 1:
            for idx, rid in enumerate(ids):
                suffixes[rid] = chr(ord("a") + idx) if idx < 26 else str(idx + 1)
    return suffixes


def plan(occurrences, style="gbt7714", numeric=True, library=None):
    """Return (numbers, changes, skipped).

    Supports both in-system numeric renumbering and cross-system conversion (author-year <->
    numeric) when the manuscript's citation tokens differ from the target style's citation system.
    """
    changes, skipped = [], []
    if not numeric:
        by_id = {r["id"]: r for r in (library or [])}
        suffixes = _year_suffixes(library, occurrences)
        for occ in occurrences:
            if occ["form"] != "numeric":
                continue
            if occ.get("status") != "ok" or not by_id:
                skipped.append({"unit_id": occ["unit_id"], "raw": occ["raw"],
                                "reason": "未解析的编号，无法转换为著者—年制，保持原样"})
                continue
            recs = [by_id[rid] for rid in occ["resolved"] if rid in by_id]
            if not recs:
                skipped.append({"unit_id": occ["unit_id"], "raw": occ["raw"],
                                "reason": "未找到对应文献条目，保持原样"})
                continue
            token = styles.author_year_token(recs, style, suffixes)
            if token and token != occ["raw"]:
                changes.append({
                    "unit_id": occ["unit_id"], "section": occ["section"],
                    "before": occ["raw"], "after": token,
                    "old_numbers": occ["numbers"], "new_numbers": [],
                    "reason": "由数字制转换为著者—年制",
                })
                occ["new_token"] = token
                occ["converted_form"] = "author_year"
        return {}, changes, skipped

    order = order_of(occurrences)
    numbers = {rid: i + 1 for i, rid in enumerate(order)}
    for occ in occurrences:
        if occ["form"] == "latex":
            continue
        if occ.get("status") != "ok":
            skipped.append({"unit_id": occ["unit_id"], "raw": occ["raw"],
                            "reason": "未解析的引用，保持原样"})
            continue
        new_nums = [numbers[rid] for rid in occ["resolved"]]
        num_token = styles.citation_token(new_nums, style, style_hint=occ.get("style_hint"))
        if occ["form"] == "author_year" and occ.get("narrative") and occ.get("narrative_prefix"):
            prefix = occ["narrative_prefix"]
            sep = "" if has_cjk(prefix) else " "
            token = "%s%s%s" % (prefix, sep, num_token)
        else:
            token = num_token
        reason = "按首次出现顺序重排编号" if occ["form"] == "numeric" else "由著者—年制转换为数字制编号"
        if token != occ["raw"]:
            changes.append({
                "unit_id": occ["unit_id"], "section": occ["section"],
                "before": occ["raw"], "after": token,
                "old_numbers": occ["numbers"], "new_numbers": sorted(set(new_nums)),
                "reason": reason,
            })
        occ["new_numbers"] = sorted(set(new_nums))
        occ["new_token"] = token
        if occ["form"] != "numeric":
            occ["converted_form"] = "numeric"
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
