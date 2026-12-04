"""Align the numbers written in a draft with the values read from the materials.

Four outcomes, and the difference between them is the point of the whole skill:

* `match`      - the same value exists in a material file; the row names that file and line.
* `equivalent` - equal after a percent/fraction or thousands-separator conversion (78% vs 0.78).
* `drift`      - the sentence names a quantity the materials define, but the number differs;
                 this is the "smooth prose, invented number" failure, reported with both values.
* `unsourced`  - no value anywhere in the materials; may be legitimate (a literature number), but
                 it cannot be presented as this study's setting.
"""
from __future__ import annotations

import re

NUM_RE = re.compile(r"(?<![\w.])(-?\d{1,3}(?:,\d{3})+|-?\d+(?:\.\d+)?)(?:[eE]([-+]?\d+))?\s*(%|‰)?")
LIST_MARK_RE = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+")
CONTEXT = (
    ("lr", re.compile(r"learning rate|learning-rate|\blr\b|学习率", re.I)),
    ("batch_size", re.compile(r"batch size|batch-size|mini-?batch|批大小|批量", re.I)),
    ("epochs", re.compile(r"epochs?|轮数|迭代轮", re.I)),
    ("seed", re.compile(r"seed|随机种子", re.I)),
    ("weight_decay", re.compile(r"weight decay|权重衰减", re.I)),
    ("repeats", re.compile(r"repeats?\b|\bruns\b|重复|次运行", re.I)),
)
CLAUSE_BREAK = re.compile(r"[.;。；!?！？]\s|\band\b|\bthen\b|\bwith\b")


def numbers_in(text):
    rows = []
    for lineno, line in enumerate((text or "").splitlines(), 1):
        body = LIST_MARK_RE.sub("", line)
        offset = len(line) - len(body)
        for m in NUM_RE.finditer(body):
            raw = m.group(1).replace(",", "")
            try:
                value = float(raw)
            except ValueError:
                continue
            if m.group(2):
                value *= 10 ** int(m.group(2))
            unit = m.group(3) or ""
            start = m.start() + offset
            rows.append({"raw": m.group(0).strip(), "value": value, "unit": unit,
                         "start": start, "line": lineno, "context": line[max(0, start - 56):start],
                         "after": line[start + len(m.group(0)):start + len(m.group(0)) + 26]})
    return rows


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).rstrip("%").replace(",", "")
    m = re.match(r"\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", text)
    return float(m.group(1)) if m else None


def value_index(elements):
    """Value -> every place the materials state it.

    Percent/fraction twins are only added for quantities that can legitimately be written either way
    (splits and metrics). Adding them for hardware counts turned `100` into `1.0` and `4` into `400`,
    which produced matches that do not exist.
    """
    index = {}

    def add(num, key, source, line, value, twins=False):
        if num is None:
            return
        tokens = [num, num / 100.0, num * 100.0] if twins else [num]
        for token in tokens:
            index.setdefault(round(token, 10), []).append(
                {"key": key, "source": source, "line": line, "value": value})

    for key, entries in (elements.get("params") or {}).items():
        for e in entries:
            twins = key.endswith("_split")
            add(_num(e.get("value")), key, e.get("source"), e.get("line"), e.get("value"), twins)
    for key, entries in (elements.get("metrics") or {}).items():
        for e in entries:
            add(_num(e.get("value")), key, e.get("source"), e.get("line"), e.get("value"), True)
    dataset = (elements.get("datasets") or [{}])[0]
    for split in (dataset.get("splits") or {}).values():
        add(_num(split.get("value")), "split", split.get("source"), split.get("line"),
            split.get("value"), True)
    if dataset.get("size"):
        add(_num(dataset["size"]), "dataset_size", dataset.get("table_source"), 0, dataset["size"])
    for dev in elements.get("devices") or []:
        for num in re.findall(r"(\d+)", str(dev.get("value") or "")):
            add(float(num), "hardware", dev.get("source"), dev.get("line"), num)
    for ver in elements.get("versions") or []:
        for num in re.findall(r"\d+\.\d+", str(ver.get("value") or "")):
            add(float(num), "version", ver.get("source"), ver.get("line"), ver.get("value"))
    return index


GAP_RE = re.compile(r"^[\s=:：为是约等于of]*$", re.I)


def context_key(context, after=""):
    """Nearest quantity name around the number, only when it is adjacent within the clause.

    "batch size 8" names the quantity; "Runs were executed on 4" does not, even though the word
    `runs` is nearby. Adjacency is what separates the two.
    """
    best = None
    for key, pattern in CONTEXT:
        for m in pattern.finditer(context or ""):
            gap = (context or "")[m.end():]
            if GAP_RE.match(gap):
                best = (key, len(gap))
        for m in pattern.finditer(after or ""):
            gap = (after or "")[:m.start()]
            if GAP_RE.match(gap):
                if best is None or len(gap) < best[1]:
                    best = (key, len(gap))
    return best[0] if best else ""


def align(draft, elements):
    index = value_index(elements)
    rows = []
    for item in numbers_in(draft):
        token = round(item["value"], 10)
        hits = index.get(token)
        status, note, source, expected = "", "", "", ""
        key = context_key(item["context"], item.get("after", ""))
        if hits:
            source = "%s:%s" % (hits[0]["source"], hits[0]["line"])
            same_key = [h for h in hits if h["key"] == key] if key else []
            if key and not same_key:
                entry = (elements["params"].get(key) or [None])[0] or {}
                other = _num(entry.get("value"))
                if other is not None and round(other, 10) != token:
                    status = "drift"
                    expected = str(entry.get("value"))
                    note = "上下文指向 %s，材料为 %s" % (key, expected)
                    source = "%s:%s" % (entry.get("source"), entry.get("line"))
                else:
                    status = "match"
                    note = "数值存在于材料"
            else:
                status = "match"
                note = "数值存在于材料%s" % ("（%s）" % hits[0]["key"] if hits[0].get("key") else "")
        else:
            if key:
                entry = (elements["params"].get(key) or [None])[0] or {}
                other = _num(entry.get("value"))
                if other is not None and round(other, 10) != token:
                    status = "drift"
                    expected = str(entry.get("value"))
                    source = "%s:%s" % (entry.get("source"), entry.get("line"))
                    note = "上下文指向 %s，材料为 %s" % (key, expected)
            if not status:
                status = "unsourced"
                note = "材料中未找到该数值"
        rows.append({"raw": item["raw"], "value": item["value"], "unit": item["unit"],
                     "line": item["line"], "context": item["context"].strip(), "status": status,
                     "key": key, "source": source, "note": note, "expected": expected})
    summary = {}
    for row in rows:
        summary[row["status"]] = summary.get(row["status"], 0) + 1
    return rows, summary
