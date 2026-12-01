"""Map produced artifacts onto the case's `output_contract`.

Matching is by whole token (with a prefix rule for stems like `bibliograph*`), never by substring:
`bibtex` must not fall through to the `bibliography` rule. An unmatched key stays null and is listed
in `contract_fields_unmapped`.
"""
from __future__ import annotations

import re

RULES = [
    (("bibtex", "bib", "biblatex", "参考文献库"), "bibliography.bib"),
    (("bibliography", "bibliograph", "reference", "references", "refs", "reflist", "citation",
      "citations", "文献表", "参考文献", "引文", "文献"), "bibliography.md"),
    (("dedupe", "dedup", "duplicate", "duplicates", "merge", "merges", "去重", "查重", "合并"),
     "dedupe.json"),
    (("change", "changes", "edit", "edits", "diff", "changelog", "log", "修改", "改动", "差异"),
     "changes.csv"),
    (("check", "checks", "verif", "verify", "validation", "consistency", "qa", "核验", "自查",
      "一致性", "检查"), "check.json"),
    (("uncertain", "uncertainty", "limit", "limits", "review", "human", "不确定", "局限", "待确认"),
     "uncertainty.json"),
    (("source", "sources", "evidence", "provenance", "来源", "证据"), "sources.json"),
    (("report", "summary", "note", "notes", "说明", "报告"), "qa.md"),
    (("manuscript", "revised", "polished", "paper", "article", "text", "draft", "document",
      "稿件", "正文", "论文"), "manuscript"),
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


def map_field(name, out_dir):
    low = str(name).lower()
    words = {t for t in TOKEN_RE.split(low) if t} | {low}
    for keys, target in RULES:
        hit = bool(words & set(keys)) or any(t.startswith(k) and len(k) >= 4 for t in words for k in keys)
        if not hit:
            hit = any(k in low for k in keys if not k.isascii())
        if not hit:
            continue
        if target == "manuscript":
            for ext in ("md", "tex", "txt"):
                if (out_dir / ("manuscript.%s" % ext)).is_file():
                    return True, "manuscript.%s" % ext
            continue
        candidates = sorted(out_dir.glob(target + "*"))
        if candidates:
            return True, candidates[0].name
    return False, None
