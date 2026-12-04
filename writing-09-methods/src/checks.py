"""Checks on the rendered section and the element model behind it.

Six failures are blocking, because each one means the section states something the materials do not
support: a value with no source, a conflict silently resolved, a draft number that contradicts the
materials, a split set that does not add up, a single-step "method", or a missing subsection with no
recorded gap. Everything else is a warning with the exact location, left to the author.
"""
from __future__ import annotations

import re

LIMITATION_SPECIFIC = re.compile(r"当|在.{0,12}(?:情况|条件下|场景)|如果|一旦|when|if |under |fails?|"
                                 r"不适用|失效|退化|超出|beyond", re.I)
GENERIC = re.compile(r"存在(?:一定|一些)?局限|未来工作|有待进一步|there are limitations", re.I)


def _add(checks, blocking, warnings, check_id, ok, detail, items=None, severity="blocking"):
    status = "pass" if ok else "fail"
    entry = {"id": check_id, "status": status, "detail": detail, "items": items or []}
    checks.append(entry)
    if not ok:
        (blocking if severity == "blocking" else warnings).append(dict(entry, severity=severity))
    return entry


def run(elements, gaps, align_rows, align_summary, section_text, language="zh"):
    checks, blocking, warnings = [], [], []
    params = elements.get("params") or {}
    dataset = (elements.get("datasets") or [{}])[0]
    zh = language == "zh"

    headings = ["## 1 ", "## 2 ", "## 3 ", "## 4 ", "## 5 ", "## 6 "]
    titled = [h for h in headings if h in section_text]
    gap_text = "\n".join(g.get("item", "") for g in gaps)
    missing_sections = [i + 1 for i, h in enumerate(headings) if h not in section_text]
    _add(checks, blocking, warnings, "sections_present", not missing_sections,
         "六小节齐全（数据、步骤、设置、对照、复现、限制）" if not missing_sections
         else "缺少小节：%s" % missing_sections)

    unsourced = []
    for key, entries in params.items():
        for entry in entries:
            if not entry.get("source") and not entry.get("author_confirmed"):
                unsourced.append(key)
    _add(checks, blocking, warnings, "params_sourced", not unsourced,
         "参数表 %d 项均有来源" % len(params) if not unsourced
         else "无来源参数：%s" % ", ".join(sorted(set(unsourced))),
         [{"key": k} for k in sorted(set(unsourced))])

    conflicts = elements.get("conflicts") or []
    rendered_keys = {"optimizer", "lr", "batch_size", "epochs", "weight_decay", "seed", "repeats",
                     "model", "dataset", "dataset_version", "train_split", "val_split",
                     "test_split", "device_count", "patch_size", "schedule"}
    unresolved = []
    for conflict in conflicts:
        entries = (elements.get("params") or {}).get(conflict["key"]) or []
        confirmed = any(e.get("author_confirmed") for e in entries)
        if conflict["key"] in rendered_keys and not confirmed:
            unresolved.append(conflict["key"])
    _add(checks, blocking, warnings, "conflicts_resolved", not unresolved,
         "无未裁决冲突" if not unresolved else
         "正文引用的量存在冲突且未裁决：%s（在 elements.json 保留一个取值并标 author_confirmed）"
         % ", ".join(unresolved), [{"key": k} for k in unresolved])
    undeclared = [
        c["key"] for c in conflicts
        if ("取值冲突：%s" % c["key"]) not in gap_text and ("Value conflict: %s" % c["key"]) not in gap_text
    ]
    _add(checks, blocking, warnings, "conflicts_declared", not undeclared,
         "冲突均进入待确认清单" if not undeclared else "冲突未进入待确认清单：%s" % ", ".join(undeclared),
         [{"key": k} for k in undeclared], severity="warning")

    drifts = [r for r in align_rows or [] if r["status"] == "drift"]
    _add(checks, blocking, warnings, "numbers_aligned", not drifts,
         "底稿数值与材料一致" if not drifts else "底稿有 %d 处数值与材料不一致" % len(drifts), drifts)

    splits = dataset.get("splits") or {}
    split_ok, split_detail = True, "未给出划分"
    if splits:
        vals = [v["value"] for v in splits.values() if v.get("value") is not None]
        total = sum(vals)
        all_pos_int = bool(vals) and all(v > 0 and float(v).is_integer() for v in vals)
        ds_size = dataset.get("size")
        if abs(total - 1.0) <= 0.02:
            split_ok = True
            split_detail = "划分合计 %.3f" % total
        elif abs(total - 100.0) <= 0.5 and all(0 < v <= 100 for v in vals):
            split_ok = True
            split_detail = "划分合计 %.1f%%" % total
        elif all_pos_int and total > 1.0:
            if ds_size:
                split_ok = int(round(total)) == int(ds_size)
                split_detail = "划分样本数合计 %d（数据集规模 %s）" % (int(round(total)), ds_size)
            else:
                split_ok = True
                split_detail = "划分样本数合计 %d" % int(round(total))
        else:
            split_ok = False
            split_detail = "划分合计 %.3f" % total
    _add(checks, blocking, warnings, "split_math", (not splits) or split_ok, split_detail)

    steps = elements.get("steps") or []
    _add(checks, blocking, warnings, "steps_present", len(steps) >= 3,
         "步骤 %d 条" % len(steps) if steps else "没有可执行步骤")

    seeds = elements.get("seeds") or []
    _add(checks, blocking, warnings, "missing_seed", bool(seeds) or bool(params.get("seed")),
         "随机种子已记录" if (seeds or params.get("seed")) else "未见随机种子", severity="warning")
    _add(checks, blocking, warnings, "missing_hardware", bool(elements.get("devices")),
         "硬件已记录" if elements.get("devices") else "未见硬件信息", severity="warning")
    _add(checks, blocking, warnings, "missing_versions", bool(elements.get("versions")),
         "软件版本已记录" if elements.get("versions") else "未见软件版本", severity="warning")
    _add(checks, blocking, warnings, "missing_command", bool(elements.get("commands")),
         "运行命令已记录" if elements.get("commands") else "未见运行命令", severity="warning")
    _add(checks, blocking, warnings, "missing_dataset_version", bool(dataset.get("version")),
         "数据集版本已记录" if dataset.get("version") else "未见数据集版本", severity="warning")
    _add(checks, blocking, warnings, "missing_repeats", bool(params.get("repeats")),
         "重复次数已记录" if params.get("repeats") else "未见重复次数", severity="warning")

    metrics = elements.get("metrics") or {}
    _add(checks, blocking, warnings, "metric_named", bool(metrics),
         "评价指标：%s" % ", ".join(sorted(metrics)) if metrics else "未见评价指标", severity="warning")

    limitations = elements.get("limitations") or []
    specific = [l for l in limitations if LIMITATION_SPECIFIC.search(l.get("text") or "")]
    generic = [l for l in limitations if GENERIC.search(l.get("text") or "")]
    limit_detail = ("限制条件 %d 条，其中 %d 条落到具体场景" % (len(limitations), len(specific))
                    if limitations else "未见限制条件（需给出具体失效场景与适用范围）")
    _add(checks, blocking, warnings, "limitation_specific", bool(specific) and not (generic and not specific),
         limit_detail, [{"text": l["text"][:80]} for l in (generic or limitations)[:3]], severity="warning")

    baselines = elements.get("baselines") or []
    _add(checks, blocking, warnings, "baseline_comparable", bool(baselines),
         "基线 %d 项" % len(baselines) if baselines else "未见对照基线", severity="warning")

    unsourced_numbers = [r for r in align_rows or [] if r["status"] == "unsourced"]
    _add(checks, blocking, warnings, "draft_unsourced", not unsourced_numbers,
         "底稿数值均可追溯" if not unsourced_numbers else
         "底稿有 %d 处数值材料中未见（可能引自文献，需注明）" % len(unsourced_numbers),
         unsourced_numbers, severity="warning")

    _add(checks, blocking, warnings, "gap_count", not gaps,
         "无待确认项" if not gaps else "待确认 %d 项" % len(gaps),
         [{"item": g["item"]} for g in gaps[:8]], severity="warning")

    dup = {}
    for step in steps:
        key = re.sub(r"\W+", "", step["text"])[:40]
        dup[key] = dup.get(key, 0) + 1
    repeats = [k for k, v in dup.items() if v > 1]
    _add(checks, blocking, warnings, "duplicate_steps", not repeats,
         "步骤无重复" if not repeats else "步骤重复：%s" % len(repeats), severity="warning")

    cjk = len(re.findall(r"[\u4e00-\u9fff]", section_text))
    ratio = cjk / float(max(1, len(re.sub(r"\s+", "", section_text))))
    lang_ok = (language == "zh" and ratio >= 0.2) or (language == "en" and ratio <= 0.1)
    _add(checks, blocking, warnings, "language_consistent", lang_ok,
         "正文语言与目标一致（中文占比 %.0f%%）" % (ratio * 100) if lang_ok
         else "目标语言 %s，正文字符占比异常（中文 %.0f%%）" % (language, ratio * 100), severity="warning")

    status = "fail" if blocking else ("warn" if warnings else "pass")
    return {"status": status, "checks": checks, "blocking": blocking, "warnings": warnings,
            "stats": {"params": len(params), "steps": len(steps), "baselines": len(baselines),
                      "gaps": len(gaps), "conflicts": len(conflicts),
                      "numbers": len(align_rows or []), "aligned": align_summary or {}}}
