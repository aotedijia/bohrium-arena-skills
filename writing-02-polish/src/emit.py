"""Map produced artifacts onto whatever `output_contract` the case declares.

Key names are matched by whole token, not by substring: `change_log` must not match the
`glossary` rule. An unmatched key stays null and is listed in `contract_fields_unmapped`; it is
never filled with a placeholder or a plausible-looking path.
"""
from __future__ import annotations

import re

RULES = [
    (("bilingual", "parallel", "aligned", "双语", "对照"), "bilingual.md"),
    (("change", "changes", "edit", "edits", "diff", "changelog", "log", "track", "修改", "差异", "清单"),
     "changes.csv"),
    (("glossary", "terminology", "term", "terms", "术语"), "glossary.json"),
    (("verif", "verify", "check", "checks", "qa", "audit", "validation", "核验", "自查", "检查"),
     "verify.json"),
    (("uncertain", "uncertainty", "limit", "limits", "caveat", "human", "review", "不确定", "局限",
      "待确认", "人工"), "uncertainty.json"),
    (("source", "sources", "evidence", "citation", "citations", "reference", "来源", "证据", "出处"),
     "sources.json"),
    (("report", "summary", "note", "notes", "explain", "rationale", "说明", "报告", "理由"),
     "qa.md"),
    (("polish", "revised", "revise", "edited", "final", "output", "text", "draft", "manuscript",
      "润色", "改后", "正文", "稿"), "polished"),
]
TOKEN_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")


def load(case):
    for key in ("output_contract", "outputs_contract", "required_outputs", "expected_outputs",
                "deliverables", "outputs"):
        value = case.get(key)
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {str(v): "any" for v in value}
    return {}


def tokens(name):
    low = str(name).lower()
    return {t for t in TOKEN_RE.split(low) if t} | {low}


def map_field(name, out_dir):
    """Return (matched, path). Paths are relative to the output directory."""
    words = tokens(name)
    for keys, target in RULES:
        hit = bool(words & set(keys))
        if not hit:
            hit = any(t.startswith(k) and len(k) >= 4 for t in words for k in keys)
        if not hit:
            hit = any(k.startswith(t) and len(t) >= 4 for t in words for k in keys)
        if not hit:
            hit = any(k in str(name).lower() for k in keys if not k.isascii())
        if not hit:
            continue
        candidates = sorted(out_dir.glob(target + "*")) if target != "polished" else \
            sorted(out_dir.glob("polished.*"))
        if candidates:
            return True, candidates[0].name
    return False, None
