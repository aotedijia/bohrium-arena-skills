"""Render the section, the tables and the provenance map from extracted elements.

The prose is assembled only from values that exist in the materials (or are marked as confirmed by
the author). A missing element is not smoothed over: it becomes 【待确认：...】 in the text and an
entry in the gap list, which is what the author has to answer before the section can be final.
"""
from __future__ import annotations

HEADINGS = {
    "zh": ("数据与划分", "方法步骤", "训练与评测设置", "对照实验", "复现清单", "限制条件"),
    "en": ("Data and splits", "Method steps", "Training and evaluation setup", "Baselines",
           "Reproducibility checklist", "Limitations"),
}
LABELS = {
    "zh": {"source": "来源", "value": "取值", "unit": "单位", "scope": "作用对象", "param": "参数",
           "dataset": "数据集", "version": "版本", "size": "规模", "splits": "划分",
           "baseline": "基线", "budget": "预算一致", "metric": "指标", "item": "项目",
           "status": "状态", "confirmed": "作者确认", "pending": "待确认", "gap": "缺口"},
    "en": {"source": "Source", "value": "Value", "unit": "Unit", "scope": "Scope", "param": "Parameter",
           "dataset": "Dataset", "version": "Version", "size": "Size", "splits": "Splits",
           "baseline": "Baseline", "budget": "Same budget", "metric": "Metric", "item": "Item",
           "status": "Status", "confirmed": "author-confirmed", "pending": "to confirm", "gap": "Gap"},
}
UNIT_HINTS = (
    ("split", "%"), ("pct", "%"), ("percent", "%"),
    ("_mm", "mm"), ("_cm", "cm"), ("_um", "um"), ("_nm", "nm"),
    ("_ms", "ms"), ("_sec", "s"), ("_seconds", "s"), ("_s", "s"),
    ("_min", "min"), ("_hr", "h"), ("_hours", "h"),
    ("_gb", "GB"), ("_mb", "MB"), ("_kb", "KB"),
    ("_hz", "Hz"), ("_khz", "kHz"), ("_mhz", "MHz"),
    ("_mg", "mg"), ("_ug", "ug"), ("_ml", "mL"), ("_ul", "uL"),
    ("hu_", "HU"), ("_hu", "HU"),
    ("lr", ""), ("batch", ""), ("epoch", ""), ("seed", ""),
)


def _infer_unit(key):
    low = str(key or "").lower()
    for hint, unit in UNIT_HINTS:
        if hint.startswith("_"):
            if low.endswith(hint):
                return unit
        elif hint.endswith("_"):
            if low.startswith(hint):
                return unit
        elif hint in low:
            return unit
    return ""


def _h(language, index):
    return HEADINGS.get(language, HEADINGS["zh"])[index]


def _l(language, key):
    return LABELS.get(language, LABELS["zh"])[key]


def src(entry):
    if not entry:
        return ""
    if entry.get("author_confirmed"):
        return "author-confirmed"
    source, line = entry.get("source"), entry.get("line")
    if source and line:
        return "%s:%s" % (source, line)
    return str(source or "")


def _fmt(value):
    if isinstance(value, float):
        if value == int(value):
            return "%d" % int(value)
        return ("%.6g" % value)
    return str(value)


def pending(label, language):
    if language == "zh":
        return "【%s：%s】" % (_l(language, "pending"), label)
    return "[%s: %s]" % (_l(language, "pending"), label)


def split_text(dataset, language):
    splits = dataset.get("splits") or {}
    if not splits:
        return ""
    parts = []
    for key in ("train", "val", "test"):
        if key in splits:
            value = splits[key]["value"]
            shown = "%s%%" % _fmt(value * 100) if value is not None and value <= 1 else _fmt(value)
            name = {"train": "训练", "val": "验证", "test": "测试"}[key] if language == "zh" else \
                   {"train": "train", "val": "validation", "test": "test"}[key]
            parts.append("%s %s" % (name, shown))
    return "，".join(parts) if language == "zh" else ", ".join(parts)


def render_section(elements, gaps, language="zh", align_rows=None):
    """Return (lines, claims) where claims maps sentence ordinal to the elements it used."""
    zh = language == "zh"
    drift_lines = {row["line"] for row in (align_rows or []) if row["status"] == "drift"}
    lines, claims = [], []
    dataset = (elements.get("datasets") or [{}])[0]
    params = elements.get("params") or {}
    versions = elements.get("versions") or []
    devices = elements.get("devices") or []
    seeds = elements.get("seeds") or []
    commands = elements.get("commands") or []
    git = elements.get("git") or []
    baselines = elements.get("baselines") or []
    steps = elements.get("steps") or []
    limitations = elements.get("limitations") or []
    metrics = elements.get("metrics") or {}

    lines += ["## 1 %s" % _h(language, 0), ""]
    name = dataset.get("name") or pending("数据集名称" if zh else "dataset name", language)
    version = dataset.get("version") or pending("数据集版本" if zh else "dataset version", language)
    size = dataset.get("size")
    sentence = ("数据来自 %s（版本 %s）" % (name, version)) if zh else \
               ("Data come from %s (version %s)" % (name, version))
    if size:
        sentence += ("，共 %s 条记录" % size) if zh else (" with %s records" % size)
    splits = split_text(dataset, language)
    if splits:
        sentence += ("，按 %s 划分" % splits) if zh else (" split into %s" % splits)
    if not splits:
        sentence += ("，" + pending("训练/验证/测试划分比例", language)) if zh else \
                    ("; " + pending("train/validation/test split", language))
    lines += [sentence + ("。" if zh else "."), ""]
    claims.append({"section": 1, "text": sentence, "uses": [src({"source": dataset.get("sources")} or {})]})

    lines += ["## 2 %s" % _h(language, 1), ""]
    if steps:
        for i, step in enumerate(steps, 1):
            text = step["text"].rstrip("。.")
            if step.get("line") in drift_lines:
                text += ("【%s：该处数值与材料不一致】" % _l(language, "pending")) if zh else \
                        (" [%s: this number contradicts the materials]" % _l(language, "pending"))
            lines.append("%d. %s%s" % (i, text, "。" if zh else "."))
            claims.append({"section": 2, "text": text, "uses": [src(step)]})
        lines.append("")
    else:
        lines += [pending("方法步骤" if zh else "method steps", language) + ("。" if zh else "."), ""]

    lines += ["## 3 %s" % _h(language, 2), ""]
    is_ml = elements.get("is_ml", True)
    if is_ml:
        bits = []
        for key, label_zh, label_en in (("optimizer", "优化器", "optimizer"), ("lr", "学习率", "learning rate"),
                                        ("batch_size", "批大小", "batch size"), ("epochs", "训练轮数", "epochs"),
                                        ("weight_decay", "权重衰减", "weight decay")):
            entry = (params.get(key) or [None])[0]
            if entry:
                bits.append(("%s %s" % (label_zh, _fmt(entry["value"]))) if zh else
                            ("%s %s" % (label_en, _fmt(entry["value"]))))
            else:
                bits.append(("%s %s" % (label_zh, pending(label_zh, language))) if zh else
                            ("%s %s" % (label_en, pending(label_en, language))))
        sentence = ("训练使用 %s" % "，".join(bits)) if zh else ("Training uses %s" % ", ".join(bits))
        lines += [sentence + ("。" if zh else "."), ""]
        claims.append({"section": 3, "text": sentence, "uses": [src((params.get("lr") or [{}])[0])]})
    else:
        non_ml_bits = ["%s %s" % (k, _fmt(v[0]["value"])) for k, v in list(params.items())[:8] if v]
        if non_ml_bits:
            sentence = ("实验参数包括 %s" % "，".join(non_ml_bits)) if zh else \
                       ("Experimental parameters include %s" % ", ".join(non_ml_bits))
            lines += [sentence + ("。" if zh else "."), ""]
            claims.append({"section": 3, "text": sentence, "uses": []})

    seed = (seeds[0]["value"] if seeds else
            ((params.get("seed") or [{}])[0].get("value")))
    repeats = (params.get("repeats") or [{}])[0].get("value")
    parts = []
    if seed is not None:
        parts.append(("随机种子 %s" % seed) if zh else ("random seed %s" % seed))
    else:
        parts.append(pending("随机种子" if zh else "random seed", language))
    if repeats:
        parts.append(("重复 %s 次" % repeats) if zh else ("%s repeats" % repeats))
    else:
        parts.append(pending("重复次数" if zh else "repeats", language))
    if devices:
        parts.append(("硬件 %s" % devices[0]["value"]) if zh else ("hardware %s" % devices[0]["value"]))
    else:
        parts.append(pending("硬件" if zh else "hardware", language))
    if versions:
        shown = ", ".join("%s %s" % (v["name"], v["value"]) for v in versions[:4])
        parts.append(("软件版本 %s" % shown) if zh else ("software %s" % shown))
    else:
        parts.append(pending("软件版本" if zh else "software versions", language))
    sentence = ("；".join(parts)) if zh else ("; ".join(parts))
    if not zh and sentence:
        sentence = sentence[:1].upper() + sentence[1:]
    lines += [sentence + ("。" if zh else "."), ""]
    claims.append({"section": 3, "text": sentence, "uses": [src(seeds[0]) if seeds else ""]})

    lines += ["## 4 %s" % _h(language, 3), ""]
    if baselines:
        for base in baselines[:8]:
            bits = []
            if base.get("version"):
                bits.append(("版本 %s" % base["version"]) if zh else ("version %s" % base["version"]))
            if base.get("budget") is True:
                bits.append("同预算" if zh else "same budget")
            elif base.get("budget") is False:
                bits.append("预算不同" if zh else "different budget")
            if base.get("metric"):
                bits.append(("指标 %s" % base["metric"]) if zh else ("metric %s" % base["metric"]))
            detail = ("；".join(bits)) if zh else ("; ".join(bits))
            if not detail:
                detail = pending("版本、预算与指标", language) if zh else \
                         pending("version, budget, metric", language)
            text = ("基线 %s：%s" % (base["name"], detail)) if zh else \
                   ("Baseline %s: %s" % (base["name"], detail))
            lines.append("- " + text)
            claims.append({"section": 4, "text": text, "uses": [src(base)]})
        lines.append("")
    else:
        lines += [pending("对照基线" if zh else "baselines", language) + ("。" if zh else "."), ""]

    lines += ["## 5 %s" % _h(language, 4), ""]
    items = []
    items.append((("代码版本 %s" % git[0]["value"]) if zh else ("Code version: %s" % git[0]["value"]))
                 if git else pending("代码版本" if zh else "code version", language))
    items.append((("运行命令 %s" % commands[0]["value"]) if zh else ("Command: %s" % commands[0]["value"]))
                 if commands else pending("运行命令" if zh else "run command", language))
    items.append((("数据获取方式 %s" % dataset.get("name")) if zh else ("Data access: %s" % dataset.get("name")))
                 if dataset.get("name") else pending("数据获取方式" if zh else "data access", language))
    items.append((("关键参数见参数表（%d 项）" % len(params)) if zh else
                  ("Key parameters: see the parameter table (%d rows)" % len(params))))
    for item in items:
        lines.append("- " + item)
        claims.append({"section": 5, "text": item, "uses": []})
    lines.append("")

    lines += ["## 6 %s" % _h(language, 5), ""]
    if limitations:
        for lim in limitations[:6]:
            lines.append("- " + lim["text"].rstrip("。.") + ("。" if zh else "."))
            claims.append({"section": 6, "text": lim["text"], "uses": [src(lim)]})
    else:
        lines += [pending("限制条件（具体失效场景）" if zh else "limitations (specific failure modes)", language)
                  + ("。" if zh else "."), ""]
    lines.append("")
    return lines, claims


NOISE_KEYS = {"config", "output", "output_dir", "data_dir", "num_classes", "pin_memory",
              "num_workers", "verbose", "device"}


def parameter_table(elements, language="zh"):
    params = elements.get("params") or {}
    zh = language == "zh"
    head = ["| %s | %s | %s | %s | %s |" % (_l(language, "param"), _l(language, "value"),
                                            _l(language, "unit"), _l(language, "scope"),
                                            _l(language, "source")),
            "|---|---|---|---|---|"]
    scope_zh = {"lr": "优化", "batch_size": "训练", "epochs": "训练", "seed": "复现",
                "weight_decay": "优化", "optimizer": "优化", "repeats": "复现", "model": "建模",
                "schedule": "优化", "dataset": "数据", "dataset_version": "数据",
                "train_split": "数据", "val_split": "数据", "test_split": "数据"}
    scope_en = {"lr": "Optimization", "batch_size": "Training", "epochs": "Training", "seed": "Reproducibility",
                "weight_decay": "Optimization", "optimizer": "Optimization", "repeats": "Reproducibility",
                "model": "Modeling", "schedule": "Optimization", "dataset": "Data",
                "dataset_version": "Data", "train_split": "Data", "val_split": "Data", "test_split": "Data"}
    scope_map = scope_zh if zh else scope_en
    default_scope = ("训练" if zh else "Training") if elements.get("is_ml", True) else ("实验" if zh else "Experiment")
    rows, seen = [], set()
    for key, entries in params.items():
        if key in seen or key.startswith("_") or key in NOISE_KEYS:
            continue
        seen.add(key)
        unit = _infer_unit(key) or "—"
        for e in entries:
            rows.append("| `%s` | %s | %s | %s | %s |" % (
                key, _fmt(e.get("value")), unit, scope_map.get(key, default_scope),
                src(e) or _l(language, "pending")))
    if not rows:
        return ["# %s" % ("参数表" if zh else "Parameter table"), "", "（无）" if zh else "(empty)"]
    return ["# %s" % ("参数表" if zh else "Parameter table"), ""] + head + rows


def dataset_table(elements, language="zh"):
    dataset = (elements.get("datasets") or [{}])[0]
    head = ["| %s | %s | %s | %s | %s |" % (_l(language, "dataset"), _l(language, "version"),
                                            _l(language, "size"), _l(language, "splits"),
                                            _l(language, "source")),
            "|---|---|---|---|---|"]
    row = "| %s | %s | %s | %s | %s |" % (
        dataset.get("name") or _l(language, "pending"),
        dataset.get("version") or _l(language, "pending"),
        dataset.get("size") or _l(language, "pending"),
        split_text(dataset, language) or _l(language, "pending"),
        ", ".join(dataset.get("sources") or []) or _l(language, "pending"))
    return ["# %s" % ("数据与划分" if language == "zh" else "Data and splits"), ""] + head + [row]


def provenance_table(align_rows, language="zh"):
    head = ["| %s | %s | %s | %s |" % (_l(language, "value"), _l(language, "source"),
                                       _l(language, "status"),
                                       "上下文" if language == "zh" else "Context"),
            "|---|---|---|---|"]
    rows = []
    for row in align_rows:
        rows.append("| %s | %s | %s | %s |" % (row["raw"], row["source"] or "—", row["status"],
                                               row["context"][-40:].replace("|", "/")))
    return ["# %s" % ("数值与来源" if language == "zh" else "Values and sources"), ""] + head + rows


def gap_list(gaps, language="zh"):
    zh = language == "zh"
    title = "# %s" % ("待确认清单" if zh else "Open questions")
    if not gaps:
        return [title, "", "（无）" if zh else "(none)"]
    lines = [title, ""]
    for i, gap in enumerate(gaps, 1):
        loc = ""
        if gap.get("where"):
            loc = ("（材料位置：%s）" % gap["where"]) if zh else (" (location: %s)" % gap["where"])
        lines.append("%d. **%s** — %s%s" % (i, gap["item"], gap["question"], loc))
    return lines


def baseline_table(elements, language="zh"):
    zh = language == "zh"
    baselines = elements.get("baselines") or []
    head = ["| %s | %s | %s | %s |" % (_l(language, "baseline"), _l(language, "budget"),
                                       "设置" if zh else "Setting",
                                       _l(language, "source")),
            "|---|---|---|---|"]
    rows = []
    for b in baselines:
        budget = b.get("budget")
        if budget is True:
            budget_str = "是" if zh else "Yes"
        elif budget is False:
            budget_str = "否" if zh else "No"
        elif budget not in (None, ""):
            budget_str = _fmt(budget)
        else:
            extra_b = b.get("params") or b.get("budget_value")
            budget_str = _fmt(extra_b) if extra_b not in (None, "") else _l(language, "pending")
        parts = []
        if b.get("version"):
            parts.append(("版本 %s" % b["version"]) if zh else ("version %s" % b["version"]))
        if b.get("metric"):
            parts.append(("指标 %s" % b["metric"]) if zh else ("metric %s" % b["metric"]))
        extra_s = b.get("setting") or b.get("epochs") or b.get("details")
        if extra_s not in (None, ""):
            parts.append(_fmt(extra_s))
        setting_str = (("；" if zh else "; ").join(parts))[:60] if parts else _l(language, "pending")
        rows.append("| %s | %s | %s | %s |" % (
            b["name"][:60], budget_str, setting_str, src(b)))
    if not rows:
        rows = ["| %s | — | — | — |" % _l(language, "pending")]
    return ["# %s" % ("对照实验" if zh else "Baselines"), ""] + head + rows
