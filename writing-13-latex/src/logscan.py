"""Turn a TeX log into located problems: file, line, message, and the source line when known.

Non-stop mode keeps going after an error, so the log holds several of them; the parser collects all
of them instead of stopping at the first `!` line.
"""
from __future__ import annotations

import re

ERROR_RE = re.compile(r"^!\s*(.+)$")
LINE_RE = re.compile(r"^l\.(\d+)\s*(.*)$")
FILE_HINT_RE = re.compile(r"\((\.[\\/][^\s()]+|[^\s()]+\.(?:tex|sty|cls|aux|bbl))")
WARN_RE = re.compile(r"^(?:LaTeX|Package|Class|pdfTeX|LuaTeX|XeTeX)\s+(?:Warning|Error):\s*(.+)$")
OVERFULL_RE = re.compile(r"^(Overfull|Underfull)\s+\\([hv])box")
UNDEF_CITE_RE = re.compile(r"Citation\s+[`'\"]([^`'\"]+)[`'\"]\s+(?:on page \d+\s+)?undefined")
UNDEF_REF_RE = re.compile(r"Reference\s+[`'\"]([^`'\"]+)[`'\"]\s+(?:on page \d+\s+)?undefined")
RERUN_RE = re.compile(r"Rerun to get|rerunfilecheck|Label\(s\) may have changed", re.I)
MISSING_FILE_RE = re.compile(r"File\s+[`'\"]([^`'\"]+)[`'\"]\s+not found")
FONT_RE = re.compile(r"Font\s+[^ ]+\s+not (?:loadable|found)|mktexpk|Font shape .* undefined")

KIND_HINTS = [
    (re.compile(r"Missing \$ inserted", re.I), "unescaped_special", "文本模式出现 _ ^ 或数学符号，需要用 $…$ 包裹或转义"),
    (re.compile(r"Misplaced alignment tab", re.I), "alignment_tab", "表格环境外用 & 或列数超出行定义"),
    (re.compile(r"Undefined control sequence", re.I), "undefined_command", "命令拼写错误或缺少宏包"),
    (re.compile(r"not found", re.I), "missing_file", "缺少 .sty/.cls/图片/文献文件，或路径不对"),
    (re.compile(r"Too many \}", re.I), "brace", "花括号多了，检查 { 与 } 配对"),
    (re.compile(r"Missing \} inserted|Missing \{ inserted", re.I), "brace", "花括号未闭合"),
    (re.compile(r"Extra alignment tab", re.I), "table_columns", "行内 & 数量超过列定义"),
    (re.compile(r"\\begin\{([^}]+)\} on input line \d+ ended by \\end\{([^}]+)\}", re.I),
     "env_mismatch", "环境未正确配对结束"),
    (re.compile(r"Environment .* undefined", re.I), "missing_package", "环境来自未加载的宏包"),
    (re.compile(r"Unicode character|inputenc", re.I), "encoding", "编码或字体不支持该字符，考虑 XeLaTeX/LuaLaTeX 或 ctex"),
    (re.compile(r"Emergency stop|Fatal error", re.I), "fatal", "编译被中止，先修这一条"),
]


def classify(message):
    for pattern, kind, hint in KIND_HINTS:
        if pattern.search(message or ""):
            return kind, hint
    return "other", ""


def _mark_cascade(errors):
    """A missing .sty turns into a pile of `Undefined control sequence`; say which one is the root."""
    missing = [e for e in errors if re.search(r"not found", e.get("message") or "", re.I)]
    if not missing:
        return
    first = missing[0]
    for err in errors:
        if err is first:
            err["root_cause"] = True
            continue
        if err.get("kind") == "undefined_command" and err.get("log_line", 0) > first.get("log_line", 0):
            err["cascade_of"] = first.get("message")
            err["hint"] = (err.get("hint") or "") + "；可能由前面的缺包错误引起，先修缺包"


def parse(text, source_lines=None):
    """Return located errors and warnings from a TeX log."""
    lines = (text or "").splitlines()
    errors, warnings, stack = [], [], []
    pending = None
    for idx, raw in enumerate(lines):
        line = raw.rstrip()
        for m in FILE_HINT_RE.finditer(line):
            token = m.group(1)
            stack.append(token)
            if token.endswith((".aux", ".bbl")):
                stack.pop()
        if line.startswith(")"):
            for _ in range(line.count(")")):
                if stack:
                    stack.pop()
        m = ERROR_RE.match(line)
        if m:
            if pending is not None:  # an error without a line number, followed by the next error
                errors.append(pending)
            message = m.group(1).strip()
            kind, hint = classify(message)
            pending = {"message": message, "kind": kind, "hint": hint, "line": None,
                       "file": stack[-1].lstrip(".\\/") if stack else None,
                       "source": "", "log_line": idx + 1}
            continue
        if pending is not None:
            lm = LINE_RE.match(line)
            if lm:
                pending["line"] = int(lm.group(1))
                pending["source"] = lm.group(2).strip()
                if source_lines and 0 < pending["line"] <= len(source_lines):
                    pending["source"] = source_lines[pending["line"] - 1].strip()
                errors.append(pending)
                pending = None
                continue
            if line.startswith("!") or line.startswith("LaTeX Warning"):
                errors.append(pending)
                pending = None
        wm = WARN_RE.match(line)
        if wm:
            warnings.append({"message": wm.group(1).strip(), "log_line": idx + 1, "line": None})
            continue
        om = OVERFULL_RE.match(line)
        if om:
            lm = re.search(r"at lines? (\d+)(?:--(\d+))?", "\n".join(lines[idx:idx + 4]))
            warnings.append({"message": "%s \\%sbox" % (om.group(1), om.group(2)),
                             "line": int(lm.group(1)) if lm else None, "log_line": idx + 1,
                             "kind": "box"})
            continue
        for pattern, kind in ((UNDEF_CITE_RE, "undefined_citation"), (UNDEF_REF_RE, "undefined_reference")):
            um = pattern.search(line)
            if um:
                warnings.append({"message": line.strip(), "line": None, "log_line": idx + 1,
                                 "kind": kind, "key": um.group(1)})
        if RERUN_RE.search(line):
            warnings.append({"message": line.strip(), "line": None, "log_line": idx + 1,
                             "kind": "rerun"})
        fm = FONT_RE.search(line)
        if fm:
            warnings.append({"message": line.strip(), "line": None, "log_line": idx + 1,
                             "kind": "font"})
        mf = MISSING_FILE_RE.search(line)
        if mf and not any(w.get("kind") == "missing_file" and w.get("key") == mf.group(1)
                          for w in warnings):
            warnings.append({"message": line.strip(), "line": None, "log_line": idx + 1,
                             "kind": "missing_file", "key": mf.group(1)})
    if pending is not None:
        errors.append(pending)

    kinds = {}
    for item in warnings:
        kinds[item.get("kind") or "generic"] = kinds.get(item.get("kind") or "generic", 0) + 1
    _mark_cascade(errors)
    return {
        "errors": errors,
        "warnings": warnings,
        "warning_kinds": kinds,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "undefined_citations": sorted({w["key"] for w in warnings if w.get("kind") == "undefined_citation"}),
        "undefined_references": sorted({w["key"] for w in warnings if w.get("kind") == "undefined_reference"}),
        "missing_files": sorted({w["key"] for w in warnings if w.get("kind") == "missing_file"}),
        "rerun": any(w.get("kind") == "rerun" for w in warnings),
        "font_issues": [w["message"] for w in warnings if w.get("kind") == "font"][:5],
        "log_lines": len(lines),
    }
