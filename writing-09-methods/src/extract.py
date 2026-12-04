"""Turn parsed material into the element model the section is rendered from.

Every element keeps `source` (file + line) or is explicitly marked `author_confirmed`. Values found
in two places with different results are kept as a conflict rather than silently resolved: the
section renders the conflict as a gap for the author, because picking one would be a guess.
"""
from __future__ import annotations

import re

import parse

ALIASES = {
    "lr": ("lr", "learning_rate", "learning-rate", "optim.lr", "optimizer.lr", "train.lr", "base_lr"),
    "batch_size": ("batch_size", "batch-size", "bs", "train.batch_size", "loader.batch_size"),
    "epochs": ("epochs", "num_epochs", "n_epochs", "max_epochs", "train.epochs", "num_train_epochs"),
    "seed": ("seed", "random_seed", "manual_seed", "train.seed", "data.seed"),
    "optimizer": ("optimizer", "optim", "optim.name", "train.optimizer", "optimizer.name"),
    "weight_decay": ("weight_decay", "wd", "optim.weight_decay", "optimizer.weight_decay"),
    "schedule": ("lr_scheduler", "scheduler", "schedule", "lr_schedule"),
    "repeats": ("repeats", "n_repeats", "runs", "n_runs", "num_seeds", "num_runs", "trials"),
    "model": ("model", "model.name", "arch", "architecture", "backbone"),
    "dataset": ("dataset", "data.name", "data.dataset", "dataset_name", "data"),
    "dataset_version": ("dataset_version", "data.version", "data.release", "data_version",
                        "dataset.release"),
    "train_split": ("train_ratio", "split.train", "splits.train", "data.train_ratio", "train_fraction"),
    "val_split": ("val_ratio", "valid_ratio", "split.val", "splits.val", "splits.valid",
                  "data.val_ratio", "val_fraction"),
    "test_split": ("test_ratio", "split.test", "splits.test", "data.test_ratio", "test_fraction"),
    "metric": ("metric", "metrics", "eval.metric", "eval.metrics"),
    "primary_metric": ("primary_metric", "eval.primary_metric", "main_metric"),
}
ALIAS_TO_KEY = {}
for canonical, names in ALIASES.items():
    for name in names:
        ALIAS_TO_KEY[name.lower()] = canonical

SPLIT_TAIL = {"train": "train_split", "val": "val_split", "valid": "val_split",
              "validation": "val_split", "test": "test_split"}
CONFLICT_KEYS = {"seed", "repeats", "batch_size", "lr", "epochs", "optimizer", "model", "dataset",
                 "dataset_version", "weight_decay", "schedule", "train_split", "val_split",
                 "test_split", "device_count", "patch_size"}

STEP_KEYS = ("pipeline", "steps", "stages", "workflow")
LIMITATION_KEYS = ("limitations", "limitation", "constraints", "scope")
CONFIRM_KEYS = ("confirmed", "author_confirmed", "author")

SPLIT_WORDS = {
    "train": re.compile(r"\btrain(?:ing)?\b|训练", re.I),
    "val": re.compile(r"\bval(?:id|idation)?\b|验证", re.I),
    "test": re.compile(r"\btest(?:ing)?\b|测试", re.I),
}
BASELINE_RE = re.compile(r"baseline|baselines|对比方法|基线|compared? (?:with|to)|comparison with", re.I)
GIT_RE = re.compile(r"\b(?:commit|revision|git)\s*[:= ]\s*([0-9a-f]{7,40})\b", re.I)


SCOPE_PREFIXES = ("preprocess", "train", "training", "data", "eval", "evaluation", "model",
                  "optim", "optimizer", "args")
LOG_METRIC_RE = re.compile(
    r"^(?:(?:train|val|valid|validation|test|best|eval|avg|mean)[_.\-])?"
    r"(?:loss|dice|hd95|iou|miou|acc|accuracy|auc|auroc|auprc|f1|precision|recall|"
    r"rmse|mae|mse|r2|bleu|rouge|ppl|perplexity|map|ap|psnr|ssim|cer|wer|top1|top5|epoch)$",
    re.I,
)
ML_PARAM_KEYS = {"optimizer", "lr", "batch_size", "epochs", "weight_decay", "schedule",
                 "patch_size", "train_split", "val_split", "test_split", "dropout",
                 "warmup", "grad_clip", "backbone", "arch"}
ML_FRAMEWORKS = {"torch", "pytorch", "tensorflow", "jax", "keras", "transformers",
                 "xgboost", "lightgbm", "sklearn", "scikit-learn", "cuda", "cudnn"}
ML_TEXT_RE = re.compile(
    r"\b(?:optimizer|optimiser|learning[\s\-]rate|batch[\s\-]size|epochs?|neural\s+network|"
    r"deep\s+learning|backprop|gradient\s+descent|fine[\s\-]tun\w*|pytorch|tensorflow|"
    r"cross[\s\-]validation|train/val|nnunet|resnet|transformer)\b|"
    r"优化器|学习率|批大小|训练轮数|神经网络|深度学习|反向传播|微调",
    re.I,
)
BASELINE_PREFIX_RE = re.compile(r"^baselines?(?:\[\d+\])?\.", re.I)


def _canonical(key):
    low = str(key).lower().strip()
    if low in ALIAS_TO_KEY:
        return ALIAS_TO_KEY[low]
    parts = low.split(".")
    tail = parts[-1]
    if "split" in low and tail in SPLIT_TAIL:
        return SPLIT_TAIL[tail]
    if tail in ALIAS_TO_KEY:
        return ALIAS_TO_KEY[tail]
    if len(parts) > 1 and parts[0] in SCOPE_PREFIXES:
        return tail
    return low


def _add(bucket, canonical, entry):
    if BASELINE_PREFIX_RE.match(canonical):
        return
    bucket.setdefault(canonical, []).append(entry)


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip().rstrip("%"))
    except ValueError:
        return None


def extract(sources, draft=""):
    """sources: [{'name','kind','text','lines'}]. Returns elements, errors, notes."""
    params = {}
    log_metrics = {}
    baseline_rows = []
    errors, notes = [], []
    versions, devices, seeds, commands, epochs, gits = [], [], [], [], [], []
    tables = []

    for src in sources:
        kind = src.get("kind")
        name = src.get("name")
        text = src.get("text") or ""
        if src.get("status") not in (None, "ok"):
            errors.append({"source": name, "line": 0, "issue": src["status"]})
            continue
        if kind == "config":
            fmt = parse.detect_format(text, name)
            found, errs = parse.parse_config(text, fmt)
            for p in found:
                if "baseline" in str(p["key"]).lower():
                    baseline_rows.append(dict(p, source=name, tier="config"))
                    continue
                _add(params, _canonical(p["key"]), dict(p, source=name, tier="config"))
            for e in errs:
                errors.append(dict(e, source=name))
        elif kind == "log":
            log = parse.parse_log(text)
            epoch_lines = {e["line"] for e in log["epochs"]}
            for p in log["pairs"]:
                canon = _canonical(p["key"])
                entry = dict(p, source=name, tier="log")
                if LOG_METRIC_RE.match(canon):
                    if canon != "epoch":
                        log_metrics.setdefault(canon, []).append(entry)
                    continue
                if p["line"] in epoch_lines:
                    continue
                _add(params, canon, entry)
            versions += [dict(v, source=name) for v in log["versions"]]
            devices += [dict(v, source=name) for v in log["devices"]]
            seeds += [dict(v, source=name) for v in log["seeds"]]
            commands += [dict(v, source=name) for v in log["commands"]]
            epochs += [dict(v, source=name) for v in log["epochs"]]
            for i, line in enumerate(src.get("lines") or text.splitlines(), 1):
                m = GIT_RE.search(line)
                if m:
                    gits.append({"value": m.group(1), "source": name, "line": i})
                cm = parse.DEVICE_COUNT_RE.search(line)
                if cm:
                    count = cm.group(1) or cm.group(2)
                    _add(params, "device_count",
                         {"key": "device_count", "value": int(count), "raw": count, "line": i,
                          "format": "log", "source": name, "tier": "log"})
        elif kind == "code":
            code = parse.parse_code(text)
            for p in code["defaults"] + code["constants"]:
                _add(params, _canonical(p["key"]), dict(p, source=name, tier="code"))
            seeds += [dict(v, source=name) for v in code["seeds"]]
            for i, line in enumerate(text.splitlines(), 1):
                m = parse.VERSION_RE.search(line)
                if m:
                    versions.append({"name": m.group(1).lower(), "value": m.group(2),
                                     "source": name, "line": i})
        elif kind == "data":
            tables.append(dict(parse.parse_table(text), source=name))

    for key in list(params):
        seen = {}
        for entry in params[key]:
            value = entry["value"]
            token = json_key(value)
            seen.setdefault(token, []).append(entry)
        # keep every distinct value; entries that repeat the same value collapse to the first
        params[key] = [group[0] for group in seen.values()]

    deduped_versions = _dedupe(versions, ("name", "value"))
    deduped_devices = _dedupe(devices, ("value",))
    is_ml = _is_ml_study(params, epochs, deduped_versions, deduped_devices, sources, draft)
    elements = {
        "params": params,
        "datasets": _datasets(params, tables, sources),
        "baselines": _baselines(baseline_rows, draft, sources),
        "steps": _steps(params, draft),
        "versions": deduped_versions,
        "devices": deduped_devices,
        "seeds": _dedupe(seeds, ("value",)),
        "commands": _dedupe(commands, ("value",)),
        "epochs": epochs,
        "git": _dedupe(gits, ("value",)),
        "metrics": _metrics(params, epochs, log_metrics),
        "limitations": _limitations(params, draft),
        "is_ml": is_ml,
    }
    conflicts = _conflicts(params, elements)
    elements["conflicts"] = conflicts
    return elements, errors, notes


def _is_ml_study(params, epochs, versions, devices, sources, draft):
    if epochs:
        return True
    if set(params) & ML_PARAM_KEYS:
        return True
    if any(str(v.get("name") or "").lower() in ML_FRAMEWORKS for v in versions):
        return True
    if devices:
        return True
    sample = (draft or "")[:4000] + "\n" + "\n".join((s.get("text") or "")[:1500] for s in sources[:5])
    return bool(ML_TEXT_RE.search(sample))


def json_key(value):
    if isinstance(value, float):
        return "f:%.12g" % value
    return "v:%s" % (value,)


def _dedupe(rows, fields):
    seen, out = set(), []
    for row in rows:
        token = tuple(str(row.get(f)) for f in fields)
        if token in seen:
            continue
        seen.add(token)
        out.append(row)
    return out


def _first(params, key):
    entries = params.get(key) or []
    return entries[0] if entries else None


def _datasets(params, tables, sources):
    out = []
    name = _first(params, "dataset")
    version = _first(params, "dataset_version")
    splits = {}
    for key, label in (("train_split", "train"), ("val_split", "val"), ("test_split", "test")):
        entry = _first(params, key)
        if entry:
            value = _num(entry["value"])
            splits[label] = {"value": value, "source": entry["source"], "line": entry["line"]}
    ds_sources = []
    for e in (name, version):
        if not e:
            continue
        loc = "%s:%s" % (e["source"], e["line"]) if e.get("source") and e.get("line") else str(e.get("source") or "")
        if loc and loc not in ds_sources:
            ds_sources.append(loc)
    entry = {"name": name["value"] if name else "", "version": version["value"] if version else "",
             "splits": splits, "sources": ds_sources}
    if tables:
        table = tables[0]
        entry["size"] = table.get("rows")
        entry["columns"] = table.get("columns") or []
        entry["table_source"] = table.get("source")
        if table.get("source") and table.get("source") not in ds_sources:
            ds_sources.append(table["source"])
    out.append(entry)
    return out


BASELINE_NAME_RE = re.compile(r"(?:baselines?|compared? (?:with|to)|对比方法|基线)\s*[:：]?\s*"
                              r"([A-Z][\w+\-]{1,20}(?:\s?[A-Z][\w+\-]{1,12})?)")


def _baselines(rows, draft, sources):
    groups, out = {}, []
    for e in rows or []:
        key = str(e.get("key") or "")
        prefix, _, field = key.rpartition(".")
        if not prefix:
            continue
        group = groups.setdefault(prefix, {"source": e.get("source"), "line": e.get("line")})
        group[field.lower()] = e.get("value")
    for prefix, group in groups.items():
        name = group.get("name")
        if not name or isinstance(name, bool):
            continue
        out.append({"name": str(name), "version": group.get("version") or "",
                    "budget": group.get("same_budget"), "metric": group.get("metric") or "",
                    "source": group.get("source"), "line": group.get("line"), "tier": "config"})
    for i, line in enumerate((draft or "").splitlines(), 1):
        if not BASELINE_RE.search(line):
            continue
        m = BASELINE_NAME_RE.search(line)
        if m and not any(b["name"] == m.group(1).strip() for b in out):
            out.append({"name": m.group(1).strip(), "version": "", "budget": None, "metric": "",
                        "source": "draft", "line": i, "tier": "text"})
    return _dedupe(out, ("name",))


def _steps(params, draft):
    out = []
    for key in STEP_KEYS:
        for e in params.get(key) or []:
            values = e["value"] if isinstance(e["value"], list) else [e["value"]]
            for v in values:
                out.append({"text": str(v), "source": e["source"], "line": e["line"]})
    if out:
        return out
    for i, line in enumerate((draft or "").splitlines(), 1):
        m = re.match(r"\s*(?:(\d+)[.、)]|[-*])\s+(.{6,})$", line)
        if m:
            out.append({"text": m.group(2).strip(), "source": "draft", "line": i})
    return out


def _metrics(params, epochs, log_metrics=None):
    out = {}
    for key in ("metric", "primary_metric", "acc", "accuracy", "auc", "f1", "rmse", "mae", "loss", "dice", "iou", "hd95"):
        entries = params.get(key)
        if entries:
            out[key] = [{"value": e["value"], "source": e["source"], "line": e["line"]} for e in entries]
    for key, entries in (log_metrics or {}).items():
        for e in entries:
            out.setdefault(key, []).append({"value": e["value"], "source": e["source"], "line": e["line"]})
    if epochs:
        last = epochs[-1]
        for key, value in last.items():
            if key in ("epoch", "total", "line", "source"):
                continue
            out.setdefault(key, []).append({"value": value, "source": last.get("source"), "line": last["line"]})
    return out


def _limitations(params, draft):
    out = []
    for key in LIMITATION_KEYS:
        for e in params.get(key) or []:
            values = e["value"] if isinstance(e["value"], list) else [e["value"]]
            for v in values:
                out.append({"text": str(v), "source": e["source"], "line": e["line"]})
    for i, line in enumerate((draft or "").splitlines(), 1):
        if re.search(r"局限|限制|不足|limitation|caveat|does not|fail", line, re.I) and len(line) > 10:
            out.append({"text": line.strip(), "source": "draft", "line": i})
    return _dedupe(out, ("text",))


def _conflicts(params, elements):
    out = []
    for key, entries in params.items():
        if key not in CONFLICT_KEYS:
            continue
        values = []
        for e in entries:
            num = _num(e["value"])
            token = ("num", round(num, 12)) if num is not None else ("str", str(e["value"]))
            if token not in [v[0] for v in values]:
                values.append((token, e))
        if len(values) > 1:
            out.append({"key": key,
                        "values": [{"value": e["value"], "source": e["source"], "line": e["line"]}
                                   for _t, e in values]})
    return out
