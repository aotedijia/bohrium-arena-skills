"""Twenty checks over the scanned project, the bibliography, the log and the build record.

Blocking checks decide whether the delivered .tex can be trusted to compile and to point at what it
claims; warnings are the things a reader should look at but that do not invalidate the file.
"""
from __future__ import annotations

REQUIRED_SECTIONS = ("introduction", "method", "result", "conclusion")
REQUIRED_SECTION_ZH = ("引言", "方法", "结果", "结论")


def _add(rows, cid, severity, ok, detail=""):
    rows.append({"id": cid, "severity": severity, "ok": bool(ok), "detail": detail})


def _has_any(titles, needles):
    joined = " ".join(t.lower() for t in titles)
    return any(n.lower() in joined for n in needles)


def evaluate(scan, bib, log, build, fixes, options=None):
    options = options or {}
    rows = []
    unclosed = scan.get("unclosed_envs") or []
    unmatched = scan.get("unmatched_end") or []
    _add(rows, "main_file", "blocking",
         scan.get("has_documentclass") and scan.get("has_begin_document") and scan.get("has_end_document"),
         "documentclass/begin{document}/end{document} 三者齐备"
         if scan.get("has_documentclass") else "缺少 \\documentclass 或 document 环境")
    _add(rows, "envs_balanced", "blocking", not unclosed and not unmatched,
         "未闭合：%s；多余 \\end：%s" % (unclosed[:3], unmatched[:3]) if (unclosed or unmatched) else "")
    _add(rows, "braces_balanced", "blocking", scan.get("brace_balance") == 0,
         "第 %s 行起花括号不配对" % scan.get("first_unbalanced_line")
         if scan.get("brace_balance") else "")

    log_refs = set((log or {}).get("undefined_references") or [])
    static_undef = {r["name"] for r in scan.get("undefined_refs") or []}
    _add(rows, "refs_defined", "blocking", not static_undef and not log_refs,
         "未定义引用：%s" % sorted(static_undef | log_refs)[:5] if (static_undef or log_refs) else "")

    bib_keys = set((bib or {}).get("keys") or [])
    missing_cites = sorted(set(scan.get("cite_keys") or []) - bib_keys) if bib_keys else []
    log_cites = set((log or {}).get("undefined_citations") or [])
    _add(rows, "cites_resolved", "blocking", not missing_cites and not log_cites,
         "cite key 不在 .bib：%s；日志报未定义：%s" % (missing_cites[:5], sorted(log_cites)[:5])
         if (missing_cites or log_cites) else "")

    log_errors = (log or {}).get("errors") or []
    build_errors = [e for e in log_errors]
    verified = bool((log or {}).get("log_lines")) or bool((build or {}).get("available"))
    _add(rows, "log_errors", "blocking", (not verified) or not build_errors,
         "日志中 %d 条错误，首条：%s（第 %s 行）" % (len(build_errors), build_errors[0]["message"],
                                                  build_errors[0].get("line"))
         if build_errors else ("无日志可分析" if not verified else ""))

    titles = [s["title"] for s in scan.get("sections") or []]
    has_front = scan.get("has_title") or options.get("allow_missing_title")
    need = REQUIRED_SECTION_ZH if options.get("language") == "zh" else REQUIRED_SECTIONS
    missing_sections = [n for n in need if not _has_any(titles, [n])]
    missing_front = []
    if not has_front:
        missing_front.append("\\title")
    if not scan.get("has_abstract") and not options.get("allow_missing_abstract"):
        missing_front.append("abstract 环境")
    _add(rows, "template_required", "blocking",
         not missing_front and not missing_sections,
         "缺必填项：%s" % (missing_front + missing_sections) if (missing_front or missing_sections) else "")

    _add(rows, "math_balanced", "warning", not scan.get("math_state", {}).get("inline") and
         not scan.get("math_state", {}).get("display"),
         "数学定界符未闭合（$ 或 $$）" if (scan.get("math_state", {}).get("inline") or
                                          scan.get("math_state", {}).get("display")) else "")
    specials = scan.get("specials") or []
    _add(rows, "specials_escaped", "warning", not specials,
         "%d 处未转义特殊字符，如第 %s 行的 %s" % (len(specials), specials[0]["line"], specials[0]["char"])
         if specials else "")
    dups = scan.get("duplicate_labels") or []
    remaining_dups = [d for d in dups if not any(f["kind"] == "duplicate_label" and f["line"] == d["line"]
                                                 for f in fixes)]
    _add(rows, "labels_unique", "warning", not remaining_dups,
         "重复 label：%s" % [d["name"] for d in remaining_dups][:5] if remaining_dups else "")
    unused = scan.get("unused_labels") or []
    _add(rows, "labels_used", "warning", not unused,
         "未被引用的 label：%s" % [u["name"] for u in unused][:5] if unused else "")
    graphics = [i for i in scan.get("inputs") or [] if i["command"] == "\\includegraphics"]
    missing_graphics = [g["path"] for g in graphics if not options.get("graphics_present", set()).issuperset(
        {g["path"]})]
    _add(rows, "graphics_exist", "warning", not missing_graphics,
         "图片文件未随包提供：%s" % missing_graphics[:5] if missing_graphics else "")
    boxes = [w for w in (log or {}).get("warnings") or [] if w.get("kind") == "box"]
    _add(rows, "overfull_boxes", "warning", len(boxes) == 0,
         "日志中 %d 处 overfull/underfull box" % len(boxes) if boxes else "")
    _add(rows, "rerun_converged", "warning", not (log or {}).get("rerun") and
         (not (build or {}).get("available") or (build or {}).get("converged")),
         "日志提示需要再编译一轮" if (log or {}).get("rerun") else
         ("编译未收敛" if (build or {}).get("available") and not (build or {}).get("converged") else ""))
    todos = options.get("todo_markers") or []
    _add(rows, "todo_markers", "warning", not todos, "草稿残留：%s" % todos[:5] if todos else "")
    packages = [p["name"] for p in scan.get("packages") or []]
    repeated = sorted({p for p in packages if packages.count(p) > 1})
    _add(rows, "packages_unique", "warning", not repeated, "重复加载宏包：%s" % repeated[:5] if repeated else "")
    uncited = sorted(bib_keys - set(scan.get("cite_keys") or [])) if bib_keys else []
    _add(rows, "bib_uncited", "warning", len(uncited) <= max(3, len(bib_keys) // 3),
         "未被引用的条目 %d 个：%s" % (len(uncited), uncited[:5]) if uncited else "")
    _add(rows, "verification_available", "warning",
         bool((build or {}).get("available")) or bool((log or {}).get("log_lines")),
         "既没有编译器也没有 .log：编译期问题未经核验")
    floats = scan.get("float_counts") or {}
    float_total = floats.get("figure", 0) + floats.get("table", 0)
    float_labels = scan.get("float_labels") or []
    _add(rows, "float_labels", "warning", float_total == 0 or len(float_labels) >= float_total,
         "图表共 %d 个，带 fig:/tab: label 的只有 %d 个" % (float_total, len(float_labels))
         if float_total and len(float_labels) < float_total else "")
    _add(rows, "materials_complete", "warning",
         bool(bib_keys) or not scan.get("cite_keys"),
         "正文有 \\cite 但没有 .bib，参考文献无法核验" if (not bib_keys and scan.get("cite_keys")) else "")

    blocking = [r for r in rows if r["severity"] == "blocking"]
    warnings = [r for r in rows if r["severity"] == "warning"]
    failed_blocking = [r for r in blocking if not r["ok"]]
    failed_warning = [r for r in warnings if not r["ok"]]
    status = "fail" if failed_blocking else ("warn" if failed_warning else "pass")
    return {
        "checks": rows,
        "counts": {"total": len(rows), "blocking": len(blocking), "warning": len(warnings),
                   "failed_blocking": len(failed_blocking), "failed_warning": len(failed_warning)},
        "status": status,
        "failed_blocking": [r["id"] for r in failed_blocking],
        "failed_warning": [r["id"] for r in failed_warning],
    }
