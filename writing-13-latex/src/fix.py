"""Repairs that can be applied without guessing: they are text-level, reversible, and each one is
logged with the line it touched. Anything that needs authorial judgement stays a reported problem.
"""
from __future__ import annotations

import re

LABEL_RE = re.compile(r"\\label\s*\{([^}]+)\}")
CITE_RE = re.compile(r"(\\(?:cite|citep|citet|citealp|citeauthor|citeyear|parencite|textcite|autocite)"
                     r"\*?\s*(?:\[[^\]]*\]\s*){0,2}\{)([^}]+)(\})")


def _rename_duplicate_labels(lines, scan_result):
    changes, seen = [], {}
    dup_index = {}
    for item in scan_result.get("duplicate_labels") or []:
        dup_index.setdefault(item["name"], []).append(item["line"])
    if not dup_index:
        return changes, lines
    for lineno, line in enumerate(lines, 1):
        if "\\label" not in line:
            continue
        out, last = [], 0
        for m in LABEL_RE.finditer(line):
            name = m.group(1).strip()
            if name not in dup_index:
                continue
            count = seen.get(name, 0)
            seen[name] = count + 1
            if count == 0:
                continue
            new = "%s-dup%d" % (name, count + 1)
            while new in seen:
                new = new + "x"
            seen[new] = 0
            out.append(line[last:m.start(1)])
            out.append(new)
            last = m.end(1)
            changes.append({"kind": "duplicate_label", "line": lineno, "before": name, "after": new,
                            "reason": "同一 label 重复定义，后出现的改名以免 \\ref 指向不确定"})
        if out:
            out.append(line[last:])
            lines[lineno - 1] = "".join(out)
    return changes, lines


def _fix_cite_case(lines, scan_result, bib_keys):
    known = {k.lower(): k for k in bib_keys}
    changes = []
    for lineno, line in enumerate(lines, 1):
        if "\\cite" not in line and "\\textcite" not in line and "\\parencite" not in line:
            continue

        def repl(m):
            keys = [k.strip() for k in m.group(2).split(",")]
            fixed = []
            touched = False
            for key in keys:
                if key and key not in bib_keys and key.lower() in known:
                    fixed.append(known[key.lower()])
                    touched = True
                    changes.append({"kind": "cite_case", "line": lineno, "before": key,
                                    "after": known[key.lower()],
                                    "reason": "cite key 大小写与 .bib 不一致"})
                else:
                    fixed.append(key)
            if not touched:
                return m.group(0)
            return m.group(1) + ", ".join(fixed) + m.group(3)

        lines[lineno - 1] = CITE_RE.sub(repl, line)
    return changes, lines


def _close_envs(lines, scan_result):
    unclosed = scan_result.get("unclosed_envs") or []
    if not unclosed:
        return [], lines
    insert_at = len(lines)
    for idx, line in enumerate(lines):
        if "\\end{document}" in line:
            insert_at = idx
            break
    block = ["\\end{%s}  %% auto-closed: opened on line %d" % (item["env"], item["line"])
             for item in reversed(unclosed)]
    changes = [{"kind": "close_env", "line": item["line"], "before": "\\begin{%s}" % item["env"],
                "after": "\\end{%s}" % item["env"], "reason": "环境未闭合，补上结束标记"}
               for item in reversed(unclosed)]
    lines = lines[:insert_at] + block + lines[insert_at:]
    return changes, lines


def apply_fixes(text, scan_result, bib_keys=None, kinds=None):
    """Apply the safe repairs; `kinds` limits which ones run."""
    kinds = set(kinds or ("duplicate_label", "cite_case", "close_env"))
    lines = (text or "").splitlines()
    changes = []
    if "duplicate_label" in kinds:
        part, lines = _rename_duplicate_labels(lines, scan_result)
        changes += part
    if "cite_case" in kinds and bib_keys:
        part, lines = _fix_cite_case(lines, scan_result, bib_keys)
        changes += part
    if "close_env" in kinds:
        part, lines = _close_envs(lines, scan_result)
        changes += part
    new_text = "\n".join(lines) + ("\n" if text.endswith("\n") or not text else "")
    return new_text, changes
