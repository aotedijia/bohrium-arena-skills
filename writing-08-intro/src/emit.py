"""Map produced artifacts onto the case's `output_contract`, by whole token.

`introduction` must not swallow `contributions`, and `citations` must not swallow `contributions`
either — the rules are ordered and matched on token boundaries.
"""
from __future__ import annotations

import re

RULES = [
    (("matrix", "relatedwork", "表", "矩阵", "比较"), "related_work_matrix.md"),
    (("contribution", "contributions", "贡献", "创新点"), "contributions.md"),
    (("citation", "citations", "citationlist", "引用", "引文"), "citations.json"),
    (("bibliography", "reference", "references", "reflist", "文献表", "参考文献"), "bibliography.md"),
    (("check", "checks", "verif", "verify", "validation", "consistency", "qa", "核验", "自查",
      "一致性", "检查"), "check.json"),
    (("uncertain", "uncertainty", "limit", "limits", "review", "不确定", "局限", "待确认"),
     "uncertainty.json"),
    (("source", "sources", "evidence", "provenance", "来源", "证据"), "sources.json"),
    (("report", "summary", "note", "notes", "说明", "报告"), "qa.md"),
    (("introduction", "intro", "背景", "相关工作", "引言", "正文", "manuscript", "draft", "text"),
     "introduction.md"),
]
TOKEN_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")


def map_field(name, out_dir):
    low = str(name).lower()
    words = {t for t in TOKEN_RE.split(low) if t} | {low}
    for keys, target in RULES:
        hit = bool(words & set(keys)) or any(t.startswith(k) and len(k) >= 4 for t in words for k in keys)
        if not hit:
            hit = any(k in low for k in keys if not k.isascii())
        if not hit:
            continue
        candidate = out_dir / target
        if candidate.is_file():
            return True, target
    return False, None
