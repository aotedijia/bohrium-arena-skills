"""Render the analysis into reports a reader can act on: what failed, where, and what to change."""
from __future__ import annotations

import json

HEAD = {
    "zh": {"title": "# 编译与检查报告", "env": "## 环境与命令", "passes": "## 编译轮次",
           "errors": "## 定位到的错误", "warnings": "## 警告", "checks": "## 自查",
           "fixes": "## 已应用的修改", "limits": "## 未能核验的部分"},
    "en": {"title": "# Build and check report", "env": "## Environment and commands",
           "passes": "## Passes", "errors": "## Located errors", "warnings": "## Warnings",
           "checks": "## Self-checks", "fixes": "## Applied changes",
           "limits": "## Not verified"},
}

NO_ERROR_ZH = "日志中没有错误级信息。"
NO_ERROR_EN = "The log has no error-level entries."


def _table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join("" if c is None else str(c).replace("|", "\\|").replace("\n", " ")
                                     for c in row) + " |")
    return "\n".join(out)


def build_report(language, build, log, scan, checks, fixes, notes=None):
    h = HEAD.get(language, HEAD["en"])
    parts = [h["title"], ""]
    available = build.get("available")
    if available:
        comp = build.get("compiler") or {}
        parts.append("- 编译器：`%s`（%s）" % (comp.get("name"), comp.get("path")))
        parts.append("- 轮次：%d，收敛：%s，耗时 %.2fs" % (build.get("passes"), build.get("converged"),
                                                       build.get("seconds") or 0))
        parts.append("- PDF：%s（%s 字节）" % (build.get("pdf") or "未生成", build.get("pdf_bytes", "-")))
    else:
        parts.append("- 编译：未执行（环境中没有 TeX 编译器），本次只做静态检查与日志分析")
    if build.get("commands"):
        parts += ["", h["passes"], ""]
        parts.append(_table(["#", "命令", "退出码", "秒"],
                            [[i + 1, "`%s`" % c["command"], c["exit"], c["seconds"]]
                             for i, c in enumerate(build["commands"])]))
    for note in build.get("notes") or []:
        parts.append("- 备注：%s" % note)
    for note in notes or []:
        parts.append("- 说明：%s" % note)

    parts += ["", h["errors"], ""]
    errors = (log or {}).get("errors") or []
    if errors:
        parts.append(_table(["#", "文件", "行", "消息", "根因提示", "源码行"],
                            [[i + 1, e.get("file") or "-", e.get("line") or "-", e.get("message"),
                              e.get("hint") or "-", "`%s`" % (e.get("source") or "")[:80]]
                             for i, e in enumerate(errors)]))
    else:
        parts.append(NO_ERROR_ZH if language == "zh" else NO_ERROR_EN)

    parts += ["", h["warnings"], ""]
    warnings = (log or {}).get("warnings") or []
    if warnings:
        parts.append(_table(["#", "类别", "行", "消息"],
                            [[i + 1, w.get("kind") or "generic", w.get("line") or "-",
                              (w.get("message") or "")[:120]] for i, w in enumerate(warnings[:20])]))
    else:
        parts.append("无警告。" if language == "zh" else "No warnings.")

    parts += ["", h["checks"], ""]
    parts.append(_table(["检查", "级别", "结果", "说明"],
                        [[c["id"], "阻断" if c["severity"] == "blocking" else "提醒",
                          "通过" if c["ok"] else "未通过", (c.get("detail") or "")[:80]]
                         for c in checks.get("checks") or []]))

    parts += ["", h["fixes"], ""]
    if fixes:
        parts.append(_table(["类别", "行", "修改前", "修改后", "原因"],
                            [[f["kind"], f["line"], "`%s`" % f["before"], "`%s`" % f["after"],
                              f["reason"]] for f in fixes]))
    else:
        parts.append("未对源码做改动。" if language == "zh" else "No source change applied.")

    parts += ["", h["limits"], ""]
    limits = []
    if not available:
        limits.append("未在本环境执行编译：结论来自静态扫描与随案例提供的日志。")
    if not (log or {}).get("log_lines"):
        limits.append("没有 .log，编译期错误无法核验。")
    if not limits:
        limits.append("无。" if language == "zh" else "None.")
    parts += ["- " + item for item in limits]
    return "\n".join(parts) + "\n"


def qa_markdown(language, scan, bib, log, build, checks, fixes, gaps, contract_status):
    zh = language == "zh"
    lines = ["# 自查与交付说明" if zh else "# Self-check and delivery notes", ""]
    lines.append("- 主文件行数：%d" % scan.get("lines", 0))
    lines.append("- 章节数：%d；label：%d；引用：%d" % (len(scan.get("sections") or []),
                                              len(scan.get("labels") or []), len(scan.get("refs") or [])))
    lines.append("- 文献条目：%d；正文 cite key：%d" % ((bib or {}).get("count", 0),
                                               len(scan.get("cite_keys") or [])))
    lines.append("- 日志：%s；错误 %d；警告 %d" % ("有" if (log or {}).get("log_lines") else "无",
                                             (log or {}).get("error_count", 0),
                                             (log or {}).get("warning_count", 0)))
    lines.append("- 编译：%s" % ("已执行" if build.get("available") else "未执行（无 TeX）"))
    lines.append("- 自查：%d 项，阻断未通过 %d，提醒未通过 %d，状态 `%s`" % (
        checks["counts"]["total"], checks["counts"]["failed_blocking"],
        checks["counts"]["failed_warning"], checks["status"]))
    lines.append("- 已应用修改：%d 处" % len(fixes))
    lines.append("- 契约字段：%s" % (contract_status or "无"))
    if gaps:
        lines += ["", "## 待确认" if zh else "## Open items", ""]
        lines += ["- " + g for g in gaps]
    return "\n".join(lines) + "" + "\n"


def errors_json(scan, log, build):
    items = []
    for err in (log or {}).get("errors") or []:
        items.append({"stage": "compile", "file": err.get("file"), "line": err.get("line"),
                      "message": err.get("message"), "kind": err.get("kind"),
                      "hint": err.get("hint"), "source": err.get("source")})
    for env in scan.get("unclosed_envs") or []:
        items.append({"stage": "static", "file": scan.get("name"), "line": env["line"],
                      "message": "环境 %s 未闭合" % env["env"], "kind": "env_unclosed", "hint": ""})
    for item in scan.get("unmatched_end") or []:
        items.append({"stage": "static", "file": scan.get("name"), "line": item["line"],
                      "message": "多余的 \\end{%s}" % item["env"], "kind": "env_unmatched", "hint": ""})
    for ref in scan.get("undefined_refs") or []:
        items.append({"stage": "static", "file": scan.get("name"), "line": ref["line"],
                      "message": "%s 指向不存在的 label：%s" % (ref["command"], ref["name"]),
                      "kind": "undefined_reference", "hint": "补 \\label 或改正引用名"})
    for spec in scan.get("specials") or []:
        items.append({"stage": "static", "file": scan.get("name"), "line": spec["line"],
                      "message": "未转义的 %s" % spec["char"], "kind": "unescaped_special",
                      "hint": "文本模式下用 \\%s 或包进数学环境" % spec["char"],
                      "source": spec.get("context")})
    return {"errors": items, "count": len(items),
            "by_stage": {stage: sum(1 for i in items if i["stage"] == stage)
                         for stage in ("compile", "static")}}


def compile_json(build):
    record = {k: v for k, v in build.items() if k != "log_text"}
    record["log_excerpt"] = "\n".join((build.get("log_text") or "").splitlines()[-40:])
    return record


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1)
