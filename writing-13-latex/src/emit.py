"""Map produced artifacts onto the case's `output_contract`, by whole token.

`tex` must not swallow `text`, and `log` must not swallow `logo`; rules are ordered and matched on
token boundaries, and a field with no matching artifact is left unmapped rather than filled with a
placeholder.
"""
from __future__ import annotations

import re

RULES = [
    (("pdf", "compiled", "build_artifact", "编译产物", "pdf文件"), "main.pdf"),
    (("fix", "fixes", "changelog", "change", "patch", "修改", "改动"), "fixes.jsonl"),
    (("error", "errors", "diagnos", "diagnosis", "报错", "错误"), "errors.json"),
    (("build_report", "buildreport", "build", "compile", "compilation", "编译报告", "构建"),
     "build_report.md"),
    (("compile", "passes", "command", "轮次", "编译记录"), "compile.json"),
    (("check", "checks", "lint", "verify", "validation", "consistency", "qa", "自查", "检查"),
     "checks.json"),
    (("uncertain", "uncertainty", "limit", "limits", "review", "待确认", "不确定"), "uncertainty.json"),
    (("source", "sources", "evidence", "provenance", "来源", "证据"), "sources.json"),
    (("report", "summary", "note", "notes", "说明"), "qa.md"),
    (("tex", "latex", "source", "manuscript", "draft", "稿件", "源码", "正文"), "main.tex"),
    (("status", "result", "outcome", "状态", "结论"), "result.json"),
]
TOKEN_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")


def map_field(name, out_dir, extra=()):
    low = str(name).lower()
    words = {t for t in TOKEN_RE.split(low) if t} | {low}
    for keys, target in RULES:
        hit = bool(words & set(keys)) or any(t.startswith(k) and len(k) >= 4 for t in words for k in keys)
        if not hit:
            hit = any(k in low for k in keys if not k.isascii())
        if not hit:
            continue
        candidate = out_dir / target
        if candidate.is_file() or target in set(extra):
            return True, target
    return False, None
