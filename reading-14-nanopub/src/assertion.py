"""Identifier and confidence for each assertion.

Two fields the rubric names but the export lacked: a stable identifier a downstream reader can cite,
and the basis on which the claim is asserted (stated in the paper vs inferred by us vs conflicted
with its own evidence).
"""
from __future__ import annotations

import hashlib
import re

HEDGES_EN = ("may", "might", "could", "suggest", "suggests", "appear", "appears", "likely",
             "possibly", "potentially", "tend", "tends", "seems")
HEDGES_ZH = ("提示", "可能", "或许", "倾向于", "似乎", "推测")
_HEDGE_EN_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in HEDGES_EN) + r")\b", re.I)


def assertion_id(claim: dict) -> str:
    """Stable across runs and independent of the case: hash of the claim's identity."""
    key = "|".join([
        str((claim.get("subject") or {}).get("label", "")).strip().lower(),
        str(claim.get("relation", "")).strip().lower(),
        str((claim.get("object") or {}).get("label", "")).strip().lower(),
        re.sub(r"\s+", " ", str(claim.get("text", "")).strip().lower()),
    ])
    return "a-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def _heuristic_confidence(claim: dict) -> dict:
    text = str(claim.get("text", ""))
    hit = [m.group(0).lower() for m in _HEDGE_EN_RE.finditer(text)]
    hit.extend(h for h in HEDGES_ZH if h in text)
    # Deduplicate preserving order
    seen: list[str] = []
    for h in hit:
        if h not in seen:
            seen.append(h)
    if seen:
        return {"level": "inferred", "basis": "原文含限定词 %s，属推测性表述" % "、".join(seen[:3])}
    if (claim.get("evidence") or {}).get("type") == "inferred":
        return {"level": "inferred", "basis": "证据类型标记为推论（inferred）"}
    return {"level": "stated", "basis": "原文直述，无限定词"}


def confidence(claim: dict, verdict: dict | None = None) -> dict:
    """Resolve confidence level and basis.

    Priority:
    1. Rejected by validator -> conflicted, citing verdict["blocking"].
    2. Curated claim["confidence"] (level/basis) when present on a non-draft claim.
    3. Word-boundary hedge heuristic fallback -> stated / inferred.
    """
    if verdict is not None and verdict.get("ok") is False:
        blocking = verdict.get("blocking") or []
        reason = "；".join(str(x) for x in blocking[:3]) if blocking else "原文与断言不一致"
        return {"level": "conflicted", "basis": f"证据片段未支撑该断言（{reason}）"}
    cur = claim.get("confidence")
    if isinstance(cur, dict) and not claim.get("draft"):
        lvl = str(cur.get("level") or "").strip()
        basis = str(cur.get("basis") or "").strip()
        if lvl:
            if not basis:
                basis = _heuristic_confidence(claim)["basis"]
            return {"level": lvl, "basis": basis}
    return _heuristic_confidence(claim)
