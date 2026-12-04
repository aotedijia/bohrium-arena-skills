"""Write the deliverables: section, tables, provenance, gaps, checklist and result.json."""
from __future__ import annotations

import json
from pathlib import Path

import emit
import render

LIMITS = {
    "zh": [
        "只读材料：不从外部检索补值，材料外的取值一律进入待确认清单。",
        "解析为行级：配置文件按缩进/分隔符、日志按 key=value 与 epoch 行、代码按 argparse 默认值与常量；"
        "自定义格式会解析失败并记入 sources.json，而不是猜。",
        "冲突不自动裁决：同一量的多个取值并列呈现，等作者确认。",
        "不判断实验设计优劣，只检查要素是否齐全、数值是否可回溯、划分是否自洽。",
    ],
    "en": [
        "Materials only: no external lookup; anything not in the materials becomes an open question.",
        "Line-level parsing: indentation/separator configs, key=value logs and epoch lines, argparse "
        "defaults and constants in code; unknown shapes are reported, not guessed.",
        "Conflicts are never auto-resolved: every distinct value is shown with its location.",
        "No judgement on experimental design, only on completeness, traceability and split arithmetic.",
    ],
}


def _write(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def _json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def repro_checklist(elements, language="zh"):
    zh = language == "zh"
    dataset = (elements.get("datasets") or [{}])[0]
    ds_entries = []
    if dataset.get("name"):
        ds_label = "%s (%s)" % (dataset["name"], dataset["version"]) if dataset.get("version") else str(dataset["name"])
        ds_src = ", ".join(dataset.get("sources") or [])
        ds_entries = [{"value": ds_label, "source": ds_src, "line": 0}]
    rows = [
        ("代码版本", "commit / release", elements.get("git")),
        ("软件环境", "framework / CUDA", elements.get("versions")),
        ("运行命令", "command line", elements.get("commands")),
        ("随机种子", "seed", elements.get("seeds")),
        ("数据获取", "dataset name / version", ds_entries),
        ("硬件", "device", elements.get("devices")),
    ]
    head = ["| %s | %s | %s |" % ("项目" if zh else "Item", "要求" if zh else "What", "来源" if zh else "Source"),
            "|---|---|---|"]
    lines = ["# %s" % ("复现清单" if zh else "Reproducibility checklist"), ""] + head
    sep = "；" if zh else "; "
    for item, want, entries in rows:
        if entries:
            formatted = []
            for e in entries[:3]:
                val = "%s %s" % (e["name"], _fmt(e.get("value"))) if e.get("name") else _fmt(e.get("value"))
                loc = _loc(e)
                formatted.append(("%s（%s）" % (val, loc)) if zh else ("%s (%s)" % (val, loc)))
            shown = sep.join(formatted)
            lines.append("| %s | %s | %s |" % (item if zh else _en(item), want, shown))
        else:
            lines.append("| %s | %s | %s |" % (item if zh else _en(item), want,
                                               "待确认" if zh else "to confirm"))
    return lines


def _en(item):
    return {"代码版本": "Code version", "软件环境": "Environment", "运行命令": "Command",
            "随机种子": "Seed", "数据获取": "Data access", "硬件": "Hardware"}.get(item, item)


def _fmt(value):
    if isinstance(value, float):
        return "%d" % int(value) if value == int(value) else "%.6g" % value
    return str(value)


def _loc(entry):
    source, line = entry.get("source"), entry.get("line")
    if source and line:
        return "%s:%s" % (source, line)
    return str(source or "—")


def _scan_pending(table_lines, kind, language="zh"):
    """表格里凡是标了待确认的单元格，都要在待确认清单里出现，否则正文与清单互相矛盾。"""
    zh = language == "zh"
    out = []
    for line in table_lines:
        if "to confirm" not in line and "待确认" not in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells:
            continue
        item = ("%s：%s" % (kind, cells[0])) if zh else ("%s: %s" % (kind, cells[0]))
        question = ("材料中未给出该字段，表中暂标待确认，需作者补充" if zh else
                    "Field not found in materials; marked to confirm in table and requires author confirmation.")
        out.append({"item": item, "question": question,
                    "where": cells[-1] if len(cells) > 1 else ""})
    return out


def merge_gaps(gaps, align_rows, ds_lines=(), bl_lines=(), language="zh"):
    """待确认清单必须与正文/表格一致，且在 checks.run()、uncertainty.json、result.json 之前合并。"""
    zh = language == "zh"
    extra_tables = (
        _scan_pending(ds_lines, "数据集" if zh else "Dataset", language)
        + _scan_pending(bl_lines, "对照实验" if zh else "Baseline", language)
    )
    merged = list(gaps or [])
    seen = {(g.get("item") or "").strip() for g in merged}
    for row in align_rows or []:
        if row.get("status") not in ("pending", "missing", "unconfirmed"):
            continue
        raw = (row.get("raw") or "").strip()
        if not raw or raw in seen:
            continue
        fallback_src = "材料" if zh else "materials"
        where = "%s:%s" % (row.get("source") or fallback_src, row.get("line")) if row.get("line") else (row.get("source") or "")
        question = ("材料中未给出该值，正文暂标待确认，需作者补充或确认口径" if zh else
                    "Value not found in materials; marked to confirm in text and requires author confirmation.")
        merged.append({"item": raw, "question": question, "where": where})
        seen.add(raw)
    for gap in extra_tables:
        key = (gap.get("item") or "").strip()
        if key and key not in seen:
            merged.append(gap)
            seen.add(key)
    return merged


def write_all(out_dir, case, elements, gaps, align_rows, align_summary, check_result,
              section_lines, claims, language="zh", ds_lines=None, bl_lines=None,
              change_records=None):
    zh = language == "zh"
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    section_text = "\n".join(section_lines).rstrip() + "\n"
    _write(out / "methods.md", section_text)
    _write(out / "parameter_table.md", "\n".join(render.parameter_table(elements, language)) + "\n")
    ds_lines = ds_lines if ds_lines is not None else render.dataset_table(elements, language)
    bl_lines = bl_lines if bl_lines is not None else render.baseline_table(elements, language)
    _write(out / "dataset_table.md", "\n".join(ds_lines) + "\n")
    _write(out / "baseline_table.md", "\n".join(bl_lines) + "\n")
    _write(out / "provenance.md", "\n".join(render.provenance_table(align_rows, language)) + "\n")
    _write(out / "gaps.md", "\n".join(render.gap_list(gaps, language)) + "\n")
    _write(out / "repro_checklist.md", "\n".join(repro_checklist(elements, language)) + "\n")
    _json(out / "check.json", check_result)

    material_sources = [{"name": s["name"], "kind": s["kind"], "chars": len(s["text"]),
                         "status": s["status"]} for s in case["sources"]]
    _json(out / "sources.json", {
        "case_id": case["case_id"],
        "language": language,
        "draft_chars": len(case.get("draft") or ""),
        "materials": material_sources,
        "note": ("所有取值均可按 file:line 回到上述材料；未在材料中出现的量见 gaps.md。" if zh else
                 "All values trace back to the materials above by file:line; missing quantities are listed in gaps.md."),
    })
    uncertainty_items = [
        {"kind": "gap", "item": g["item"], "question": g["question"], "where": g["where"]}
        for g in (gaps or [])
    ]
    _json(out / "uncertainty.json", uncertainty_items)

    mapped, unmapped = {}, []
    for field in case.get("contract") or {}:
        ok, target = emit.map_field(field, out)
        if ok:
            mapped[field] = target
        else:
            unmapped.append(field)

    result = {
        "case_id": case["case_id"],
        "status": check_result["status"],
        "language": language,
        "section": "methods.md",
        "artifacts": ["methods.md", "parameter_table.md", "dataset_table.md", "baseline_table.md",
                      "provenance.md", "gaps.md", "repro_checklist.md", "check.json"],
        "summary": check_result["stats"],
        "counts": {"gaps": len(gaps or []), "conflicts": len(elements.get("conflicts") or []),
                   "numbers": align_summary},
        "sources": material_sources,
        "uncertainty": uncertainty_items,
        "change_records": list(change_records or []),
        "contract": case.get("contract") or {},
        "contract_fields": mapped,
        "contract_fields_unmapped": unmapped,
        "limits": LIMITS.get(language, LIMITS["zh"]),
    }
    for field, target in mapped.items():
        result.setdefault(field, target)
    _json(out / "result.json", result)

    if zh:
        lines = ["# 方法与实验章节：运行报告", "",
                 "- 状态：**%s**" % check_result["status"],
                 "- 参数 %d 项，步骤 %d 条，基线 %d 项，待确认 %d 条" % (
                     check_result["stats"]["params"], check_result["stats"]["steps"],
                     check_result["stats"]["baselines"], check_result["stats"]["gaps"]), "",
                 "| 检查 | 结果 | 说明 |", "|---|---|---|"]
    else:
        lines = ["# Methods section: run report", "",
                 "- Status: **%s**" % check_result["status"],
                 "- %d parameters, %d steps, %d baselines, %d open questions" % (
                     check_result["stats"]["params"], check_result["stats"]["steps"],
                     check_result["stats"]["baselines"], check_result["stats"]["gaps"]), "",
                 "| Check | Status | Detail |", "|---|---|---|"]
    for item in check_result["checks"]:
        lines.append("| %s | %s | %s |" % (item["id"], item["status"], str(item["detail"])[:90]))
    _write(out / "qa.md", "\n".join(lines) + "\n")
    return result
