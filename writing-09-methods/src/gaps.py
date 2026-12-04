"""Build the open-question list: what the materials do not say, and where to look for it."""
from __future__ import annotations

REQUIRED = (
    ("dataset", "数据集名称", "材料中未见数据集名称：请给出数据集全名与获取方式。",
     "Dataset name", "Dataset name not found in materials: provide the full dataset name and access method."),
    ("dataset_version", "数据集版本", "未见数据集版本/发布日期：版本不同会改变划分与结果。",
     "Dataset version", "Dataset version/release date not found: different versions change splits and results."),
    ("split", "训练/验证/测试划分", "未见划分比例或划分文件：请给出比例、随机方式与各子集用途。",
     "Train/val/test split", "Split ratios or split file not found: specify proportions, randomization, and subset roles."),
    ("optimizer", "优化器", "未见优化器：请给出优化器名称与关键超参。",
     "Optimizer", "Optimizer not found: specify the optimizer name and key hyperparameters."),
    ("lr", "学习率", "未见学习率：请给出取值及其来源（配置文件或日志）。",
     "Learning rate", "Learning rate not found: provide the value and its source (config or log)."),
    ("batch_size", "批大小", "未见批大小：请给出单卡/全局批大小并注明。",
     "Batch size", "Batch size not found: specify per-device or global batch size."),
    ("epochs", "训练轮数", "未见训练轮数或停止条件：请给出轮数或早停准则。",
     "Training epochs", "Number of epochs or stopping criterion not found: specify epochs or early stopping."),
    ("seed", "随机种子", "未见随机种子：复现需要种子及重复次数。",
     "Random seed", "Random seed not found: reproducibility requires seed(s) and repeat count."),
    ("repeats", "重复次数", "未见重复次数：单次运行无法给出波动范围。",
     "Number of repeats", "Number of repeats not found: a single run cannot establish variance."),
    ("hardware", "硬件", "未见硬件信息：请给出 GPU 型号与数量。",
     "Hardware", "Hardware not found: specify GPU/CPU model and count."),
    ("versions", "软件版本", "未见框架/CUDA 版本：请给出主要依赖版本。",
     "Software versions", "Framework/software versions not found: list key dependency versions."),
    ("command", "运行命令", "未见运行命令：复现需要可直接执行的命令。",
     "Run command", "Run command not found: reproducibility requires an executable command."),
    ("git", "代码版本", "未见代码提交号或发布标签。",
     "Code version", "Code commit hash or release tag not found."),
    ("baselines", "对照基线", "未见基线方法：请给出基线名称、版本与是否同预算。",
     "Baselines", "Baselines not found: specify baseline names, versions, and whether the budget matches."),
    ("limitations", "限制条件", "未见限制条件：请给出具体失效场景与适用范围。",
     "Limitations", "Limitations not found: specify concrete failure modes and scope of applicability."),
)

ML_ONLY_KEYS = {"optimizer", "lr", "batch_size", "epochs"}

WHERE_ZH = {
    "dataset": "配置文件 data.*", "dataset_version": "配置文件 data.version",
    "split": "配置文件 splits / 数据说明", "optimizer": "配置文件 train.optimizer",
    "lr": "配置文件 train.lr / 日志", "batch_size": "配置文件 train.batch_size",
    "epochs": "配置文件 train.epochs / 日志", "seed": "配置文件/代码 seed",
    "repeats": "配置文件 runs / 实验记录", "hardware": "日志设备行 / 实验记录",
    "versions": "requirements.txt / 日志", "command": "脚本或日志命令行",
    "git": "日志 commit 行 / 发布标签", "baselines": "正文或实验记录",
    "limitations": "讨论节或作者说明",
}
WHERE_EN = {
    "dataset": "config data.*", "dataset_version": "config data.version",
    "split": "config splits / data note", "optimizer": "config train.optimizer",
    "lr": "config train.lr / log", "batch_size": "config train.batch_size",
    "epochs": "config train.epochs / log", "seed": "config/code seed",
    "repeats": "config runs / experiment log", "hardware": "log device line / experiment record",
    "versions": "requirements.txt / log", "command": "script or log command line",
    "git": "log commit line / release tag", "baselines": "manuscript or experiment record",
    "limitations": "discussion section or author notes",
}


def build(elements, align_rows, language="zh"):
    """Return gaps: [{'item','question','where'}], ordered by the checklist then by conflicts."""
    zh = language == "zh"
    gaps = []
    params = elements.get("params") or {}
    dataset = (elements.get("datasets") or [{}])[0]
    is_ml = elements.get("is_ml", True)
    present = {
        "dataset": bool(dataset.get("name")),
        "dataset_version": bool(dataset.get("version")),
        "split": bool(dataset.get("splits")),
        "optimizer": bool(params.get("optimizer")),
        "lr": bool(params.get("lr")),
        "batch_size": bool(params.get("batch_size")),
        "epochs": bool(params.get("epochs")),
        "seed": bool(elements.get("seeds") or params.get("seed")),
        "repeats": bool(params.get("repeats")),
        "hardware": bool(elements.get("devices")),
        "versions": bool(elements.get("versions")),
        "command": bool(elements.get("commands")),
        "git": bool(elements.get("git")),
        "baselines": bool(elements.get("baselines")),
        "limitations": bool(elements.get("limitations")),
    }
    where = WHERE_ZH if zh else WHERE_EN
    for key, item_zh, q_zh, item_en, q_en in REQUIRED:
        if not is_ml and key in ML_ONLY_KEYS:
            continue
        if not present.get(key):
            gaps.append({"item": item_zh if zh else item_en,
                         "question": q_zh if zh else q_en,
                         "where": where.get(key, "")})

    for conflict in elements.get("conflicts") or []:
        entries = (elements.get("params") or {}).get(conflict["key"]) or []
        if any(e.get("author_confirmed") for e in entries):
            continue
        if zh:
            shown = "；".join("%s（%s）" % (v["value"], _loc(v)) for v in conflict["values"])
            gaps.append({"item": "取值冲突：%s" % conflict["key"],
                         "question": "材料中该量出现多个取值：%s。请确认哪一个用于正文，并说明另一个的来历。" % shown,
                         "where": "、".join(_loc(v) for v in conflict["values"])})
        else:
            shown = "; ".join("%s (%s)" % (v["value"], _loc(v)) for v in conflict["values"])
            gaps.append({"item": "Value conflict: %s" % conflict["key"],
                         "question": "Multiple values appear in the materials: %s. Confirm which value to report and explain the other." % shown,
                         "where": ", ".join(_loc(v) for v in conflict["values"])})

    for row in align_rows or []:
        if row["status"] == "drift":
            if zh:
                gaps.append({"item": "数值不一致：%s" % row["raw"],
                             "question": "底稿写 %s，材料为 %s。请确认以哪个为准。" % (row["raw"], row["note"]),
                             "where": row.get("source") or ""})
            else:
                mat_val = row.get("expected") or row.get("note")
                ctx_key = row.get("key")
                detail = "%s = %s" % (ctx_key, mat_val) if ctx_key and row.get("expected") else str(mat_val)
                gaps.append({"item": "Number mismatch: %s" % row["raw"],
                             "question": "Draft states %s, while materials state %s. Confirm which value is authoritative." % (row["raw"], detail),
                             "where": row.get("source") or ""})
    return gaps


def _loc(entry):
    source, line = entry.get("source"), entry.get("line")
    if source and line:
        return "%s:%s" % (source, line)
    return str(source or "—")
