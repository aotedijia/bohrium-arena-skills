"""Map produced artifacts onto the case's `output_contract`, by whole token.

`methods` must not swallow `metrics`, and `parameter` must not swallow `parameter_free`; rules are
ordered and matched on token boundaries, and a field with no matching artifact stays unmapped.
"""
from __future__ import annotations

import re

RULES = [
    (("methods", "method", "方法", "章节", "section", "manuscript", "draft", "text"), "methods.md"),
    (("parameter", "parameters", "param", "hyper", "参数", "参数表"), "parameter_table.md"),
    (("dataset", "data", "split", "数据", "划分"), "dataset_table.md"),
    (("baseline", "baselines", "comparison", "对照", "基线"), "baseline_table.md"),
    (("provenance", "source", "sources", "trace", "evidence", "来源", "回溯", "证据"),
     "provenance.md"),
    (("repro", "reproduc", "checklist", "复现", "清单"), "repro_checklist.md"),
    (("gap", "gaps", "question", "questions", "uncertain", "uncertainty", "缺口", "待确认"),
     "gaps.md"),
    (("check", "checks", "verify", "validation", "consistency", "qa", "核验", "自查", "检查"),
     "check.json"),
    (("report", "summary", "note", "notes", "说明", "报告"), "qa.md"),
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
