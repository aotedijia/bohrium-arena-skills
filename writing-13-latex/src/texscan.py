"""Static scan of LaTeX source: environments, braces, math, labels/refs, cites, includes.

Every problem carries the line it was found on. The scanner is deliberately conservative about what
counts as an error: an unescaped `&` inside a tabular is normal, and `_` inside math is normal, so
the environment and math state is tracked before judging a character.
"""
from __future__ import annotations

import re

MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*", "multline",
             "multline*", "eqnarray", "eqnarray*", "math", "displaymath", "split", "aligned",
             "cases", "matrix", "pmatrix", "bmatrix", "vmatrix", "array", "subequations"}
TABLE_ENVS = {"tabular", "tabular*", "tabularx", "tabulary", "longtable", "array", "align",
              "align*", "eqnarray", "eqnarray*", "matrix", "pmatrix", "bmatrix", "cases", "split"}
VERBATIM_ENVS = {"verbatim", "verbatim*", "lstlisting", "minted", "comment"}
ENV_RE = re.compile(r"\\(begin|end)\s*\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\s*\{([^}]+)\}")
REF_RE = re.compile(r"\\(ref|eqref|pageref|autoref|cref|Cref|nameref)\s*\{([^}]+)\}")
CITE_RE = re.compile(r"\\(cite|citep|citet|citealp|citeauthor|citeyear|parencite|textcite|autocite|"
                     r"nocite)\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]+)\}")
INPUT_RE = re.compile(r"\\(input|include|includegraphics|bibliography|bibliographystyle)\s*"
                      r"(?:\[[^\]]*\]\s*)?\{([^}]+)\}")
PACKAGE_RE = re.compile(r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
GRAPHIC_EXT = (".pdf", ".png", ".jpg", ".jpeg", ".eps")


def strip_comment(line):
    """Remove an unescaped `%` comment; `\\%` stays."""
    out, i = [], 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            out.append(line[i:i + 2])
            i += 2
            continue
        if ch == "%":
            break
        out.append(ch)
        i += 1
    return "".join(out)


def _toggle_math(state, text):
    """Update ($ / $$ / \\( / \\[) state so specials are judged in the right mode."""
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            pair = text[i:i + 2]
            if pair == "\\(":
                state["paren"] += 1
            elif pair == "\\)":
                state["paren"] = max(0, state["paren"] - 1)
            elif pair == "\\[":
                state["bracket"] += 1
            elif pair == "\\]":
                state["bracket"] = max(0, state["bracket"] - 1)
            i += 2
            continue
        if ch == "$":
            double = text[i:i + 2] == "$$"
            if double:
                state["display"] = not state["display"]
                i += 2
                continue
            state["inline"] = not state["inline"]
        i += 1


def scan(text, name="main.tex"):
    lines = (text or "").splitlines()
    env_stack, unmatched_end, unclosed, env_counts = [], [], [], {}
    labels, refs, cites, inputs, packages, sections = [], [], [], [], [], []
    specials, math_issues, duplicates = [], [], []
    state = {"inline": False, "display": False, "paren": 0, "bracket": 0}
    brace_balance, first_brace_line = 0, None
    verb_depth = 0

    for lineno, raw in enumerate(lines, 1):
        line = strip_comment(raw)
        for m in ENV_RE.finditer(line):
            kind, env = m.group(1), m.group(2).strip()
            if kind == "begin":
                env_counts[env] = env_counts.get(env, 0) + 1
                env_stack.append((env, lineno))
                if env in VERBATIM_ENVS:
                    verb_depth += 1
            else:
                if env in VERBATIM_ENVS:
                    verb_depth = max(0, verb_depth - 1)
                if not env_stack:
                    unmatched_end.append({"env": env, "line": lineno})
                elif env_stack[-1][0] == env:
                    env_stack.pop()
                else:
                    # a mismatch closes everything opened after the matching \begin
                    match_at = None
                    for pos in range(len(env_stack) - 1, -1, -1):
                        if env_stack[pos][0] == env:
                            match_at = pos
                            break
                    if match_at is None:
                        unmatched_end.append({"env": env, "line": lineno,
                                              "expected": env_stack[-1][0],
                                              "opened_at": env_stack[-1][1]})
                    else:
                        for open_env, open_line in env_stack[match_at + 1:]:
                            unclosed.append({"env": open_env, "line": open_line,
                                             "closed_by": {"env": env, "line": lineno}})
                        env_stack = env_stack[:match_at]
        for m in LABEL_RE.finditer(line):
            labels.append({"name": m.group(1).strip(), "line": lineno})
        for m in REF_RE.finditer(line):
            for key in m.group(2).split(","):
                if key.strip():
                    refs.append({"name": key.strip(), "command": "\\" + m.group(1), "line": lineno})
        for m in CITE_RE.finditer(line):
            keys = [k.strip() for k in m.group(2).split(",") if k.strip()]
            cites.append({"keys": keys, "command": "\\" + m.group(1), "line": lineno})
        for m in INPUT_RE.finditer(line):
            inputs.append({"command": "\\" + m.group(1), "path": m.group(2).strip(), "line": lineno})
        for m in PACKAGE_RE.finditer(line):
            for pkg in m.group(1).split(","):
                if pkg.strip():
                    packages.append({"name": pkg.strip(), "line": lineno})
        m = re.match(r"\s*\\(part|chapter|section|subsection|subsubsection)\*?\s*\{([^}]*)\}", line)
        if m:
            sections.append({"level": m.group(1), "title": m.group(2).strip(), "line": lineno})
        if verb_depth == 0:
            in_table = any(e in TABLE_ENVS for e, _l in env_stack)
            macro_line = bool(re.search(r"\\(newcommand|renewcommand|def|newenvironment)\b", line))
            idx = 0
            while idx < len(line):
                ch = line[idx]
                if ch == "\\":
                    pair = line[idx:idx + 2]
                    if pair == "\\(":
                        state["paren"] += 1
                    elif pair == "\\)":
                        state["paren"] = max(0, state["paren"] - 1)
                    elif pair == "\\[":
                        state["bracket"] += 1
                    elif pair == "\\]":
                        state["bracket"] = max(0, state["bracket"] - 1)
                    idx += 2
                    continue
                if ch == "$":
                    if line[idx:idx + 2] == "$$":
                        state["display"] = not state["display"]
                        idx += 2
                        continue
                    state["inline"] = not state["inline"]
                    idx += 1
                    continue
                if ch in "&_^#":
                    in_math = (state["inline"] or state["display"] or state["paren"]
                               or state["bracket"] or any(e in MATH_ENVS for e, _l in env_stack))
                    if not (ch == "&" and in_table) and not (ch in "_^" and in_math) \
                            and not (ch == "#" and macro_line):
                        specials.append({"char": ch, "line": lineno, "in_math": bool(in_math),
                                         "context": line[max(0, idx - 30):idx + 30].strip()})
                idx += 1
            brace_balance += line.count("{") - line.count("}")
            if brace_balance != 0 and first_brace_line is None:
                first_brace_line = lineno

    for env, line in env_stack:
        unclosed.append({"env": env, "line": line})

    seen = {}
    for item in labels:
        if item["name"] in seen:
            duplicates.append({"name": item["name"], "first": seen[item["name"]], "line": item["line"]})
        else:
            seen[item["name"]] = item["line"]
    label_names = {item["name"] for item in labels}
    ref_names = {item["name"] for item in refs}
    undefined = [r for r in refs if r["name"] not in label_names]
    unused = [{"name": n, "line": seen[n]} for n in sorted(label_names - ref_names)]

    return {
        "name": name,
        "lines": len(lines),
        "env_counts": env_counts,
        "float_counts": {"figure": env_counts.get("figure", 0) + env_counts.get("figure*", 0),
                         "table": env_counts.get("table", 0) + env_counts.get("table*", 0)},
        "float_labels": [l for l in labels if l["name"].startswith(("fig:", "tab:"))],
        "unclosed_envs": unclosed,
        "unmatched_end": unmatched_end,
        "brace_balance": brace_balance,
        "first_unbalanced_line": first_brace_line,
        "math_state": dict(state),
        "labels": labels,
        "refs": refs,
        "undefined_refs": undefined,
        "unused_labels": unused,
        "duplicate_labels": duplicates,
        "cites": cites,
        "specials": specials,
        "inputs": inputs,
        "packages": packages,
        "sections": sections,
        "has_documentclass": bool(re.search(r"(?m)^\s*\\documentclass", text or "")),
        "has_begin_document": "\\begin{document}" in (text or ""),
        "has_end_document": "\\end{document}" in (text or ""),
        "has_abstract": "\\begin{abstract}" in (text or ""),
        "has_title": "\\title" in (text or ""),
    }


def cite_keys(scan_result):
    keys = []
    for item in scan_result.get("cites") or []:
        for key in item["keys"]:
            if key not in keys:
                keys.append(key)
    return keys
