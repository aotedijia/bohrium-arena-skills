"""Identifier and confidence for each assertion.

Two fields the rubric names but the export lacked: a stable identifier a downstream reader can cite,
and the basis on which the claim is asserted (stated in the paper vs inferred by us vs conflicted
with its own evidence).
"""
from __future__ import annotations

import hashlib
import re

HEDGES = ("may", "might", "could", "suggest", "suggests", "appear", "appears", "likely",
          "possibly", "potentially", "tend", "tends", "seems", "提示", "可能", "或许", "倾向于",
          "似乎", "推测")


def assertion_id(claim: dict) -> str:
    """Stable across runs and independent of the case: hash of the claim's identity."""
    key = "|".join([
        str((claim.get("subject") or {}).get("label", "")).strip().lower(),
        str(claim.get("relation", "")).strip().lower(),
        str((claim.get("object") or {}).get("label", "")).strip().lower(),
        re.sub(r"\s+", " ", str(claim.get("text", "")).strip().lower()),
    ])
    return "a-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def confidence(claim: dict, verdict: dict | None = None) -> dict:
    """stated / inferred / conflicted, with a one-line basis."""
    if verdict is not None and verdict.get("ok") is False:
        return {"level": "conflicted", "basis": "证据片段未支撑该断言（%s）" %
                (verdict.get("reason") or "原文与断言不一致")}
    text = str(claim.get("text", "")).lower()
    hit = [h for h in HEDGES if h in text]
    if hit:
        return {"level": "inferred", "basis": "原文含限定词 %s，属推测性表述" % "、".join(hit[:3])}
    return {"level": "stated", "basis": "原文直述，无限定词"}
