"""Build the open-question list: what the materials do not say, and where to look for it."""
from __future__ import annotations

REQUIRED = (
    ("dataset", "数据集名称", "材料中未见数据集名称：请给出数据集全名与获取方式。"),
    ("dataset_version", "数据集版本", "未见数据集版本/发布日期：版本不同会改变划分与结果。"),
    ("split", "训练/验证/测试划分", "未见划分比例或划分文件：请给出比例、随机方式与各子集用途。"),
    ("optimizer", "优化器", "未见优化器：请给出优化器名称与关键超参。"),
    ("lr", "学习率", "未见学习率：请给出取值及其来源（配置文件或日志）。"),
    ("batch_size", "批大小", "未见批大小：请给出单卡/全局批大小并注明。"),
    ("epochs", "训练轮数", "未见训练轮数或停止条件：请给出轮数或早停准则。"),
    ("seed", "随机种子", "未见随机种子：复现需要种子及重复次数。"),
    ("repeats", "重复次数", "未见重复次数：单次运行无法给出波动范围。"),
    ("hardware", "硬件", "未见硬件信息：请给出 GPU 型号与数量。"),
    ("versions", "软件版本", "未见框架/CUDA 版本：请给出主要依赖版本。"),
    ("command", "运行命令", "未见运行命令：复现需要可直接执行的命令。"),
    ("git", "代码版本", "未见代码提交号或发布标签。"),
    ("baselines", "对照基线", "未见基线方法：请给出基线名称、版本与是否同预算。"),
    ("limitations", "限制条件", "未见限制条件：请给出具体失效场景与适用范围。"),
)


def build(elements, align_rows):
    """Return gaps: [{'item','question','where'}], ordered by the checklist then by conflicts."""
    gaps = []
    params = elements.get("params") or {}
    dataset = (elements.get("datasets") or [{}])[0]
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
    where = {
        "dataset": "配置文件 data.*", "dataset_version": "配置文件 data.version",
        "split": "配置文件 splits / 数据说明", "optimizer": "配置文件 train.optimizer",
        "lr": "配置文件 train.lr / 日志", "batch_size": "配置文件 train.batch_size",
        "epochs": "配置文件 train.epochs / 日志", "seed": "配置文件/代码 seed",
        "repeats": "配置文件 runs / 实验记录", "hardware": "日志设备行 / 实验记录",
        "versions": "requirements.txt / 日志", "command": "脚本或日志命令行",
        "git": "日志 commit 行 / 发布标签", "baselines": "正文或实验记录",
        "limitations": "讨论节或作者说明",
    }
    for key, item, question in REQUIRED:
        if not present.get(key):
            gaps.append({"item": item, "question": question, "where": where.get(key, "")})

    for conflict in elements.get("conflicts") or []:
        entries = (elements.get("params") or {}).get(conflict["key"]) or []
        if any(e.get("author_confirmed") for e in entries):
            continue
        shown = "；".join("%s（%s）" % (v["value"], _loc(v)) for v in conflict["values"])
        gaps.append({"item": "取值冲突：%s" % conflict["key"],
                     "question": "材料中该量出现多个取值：%s。请确认哪一个用于正文，并说明另一个的来历。" % shown,
                     "where": "、".join(_loc(v) for v in conflict["values"])})

    for row in align_rows or []:
        if row["status"] == "drift":
            gaps.append({"item": "数值不一致：%s" % row["raw"],
                         "question": "底稿写 %s，材料为 %s。请确认以哪个为准。" % (row["raw"], row["note"]),
                         "where": row.get("source") or ""})
    return gaps


def _loc(entry):
    source, line = entry.get("source"), entry.get("line")
    if source and line:
        return "%s:%s" % (source, line)
    return str(source or "—")
