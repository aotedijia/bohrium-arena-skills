"""Normalise the structured introduction into one document model, with explicit error locations.

The model is deliberately strict: a group must name its comparison dimension, every work in a group
must fill the same four fields, a gap must name the references it derives from, and a contribution
must point at evidence that exists in the paper. Missing pieces are reported with a JSON path so the
author (or the agent) can fix exactly that slot instead of rewriting the section.
"""
from __future__ import annotations

import re

import model
from util import clean, has_cjk, norm

WORK_FIELDS = ("problem", "method", "data", "finding", "limitation")
GAP_TYPES = {"common_limitation", "uncovered", "conflict"}
EVIDENCE_RE = re.compile(r"^(fig|tab|table|sec|section|eq|alg|app|图|表|节)[:：\s]*([\w.\-]+)$", re.I)


def ref_index(library):
    """Map every id, key and cite key to the record id."""
    index = {}
    for rec in library:
        rid = rec["id"]
        index[rid.lower()] = rid
        if rec.get("key"):
            index[str(rec["key"]).lower()] = rid
        for key in rec.get("cite_keys") or []:
            index[str(key).lower()] = rid
    return index


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [p for p in re.split(r"[;,；、]\s*", value) if p.strip()]
    return [value]


def _resolve_refs(values, index):
    out, missing = [], []
    for value in _as_list(values):
        key = norm(str(value)).strip("[]@{}").lower()
        rid = index.get(key)
        if rid:
            if rid not in out:
                out.append(rid)
        elif key:
            missing.append(str(value))
    return out, missing


def _text(value):
    """Prose keeps its punctuation: full-width commas and colons must survive into the manuscript."""
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return clean(value.get("text") or value.get("value") or "")
    return ""


def normalize(intro, library, default_language="zh"):
    """Return (doc, errors, warnings)."""
    errors, warnings = [], []
    index = ref_index(library)
    intro = intro if isinstance(intro, dict) else {}

    language = str(intro.get("language") or default_language).lower()
    if language not in ("zh", "en"):
        language = default_language
    doc = {"title": clean(intro.get("title") or ""), "language": language,
           "background": [], "groups": [], "gap": {}, "contributions": []}

    background = _as_list(intro.get("background"))
    for i, item in enumerate(background, 1):
        path = "background[%d]" % (i - 1)
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            errors.append({"path": path, "issue": "条目必须是对象或字符串"})
            continue
        text = _text(item)
        if len(text) < 8:
            errors.append({"path": path, "issue": "背景条目为空或过短"})
            continue
        refs, missing = _resolve_refs(item.get("refs") or item.get("citations"), index)
        if missing:
            errors.append({"path": path + ".refs", "issue": "引用不存在: %s" % ", ".join(missing)})
        kind = str(item.get("kind") or item.get("claim_type") or ("evidence" if refs else "author")).lower()
        if kind not in ("evidence", "author"):
            kind = "evidence" if refs else "author"
        doc["background"].append({"id": "b%d" % i, "path": path, "text": text,
                                  "refs": refs, "kind": kind})

    groups = _as_list(intro.get("groups") or intro.get("related_work") or intro.get("related")
                      or intro.get("works"))
    for gi, group in enumerate(groups, 1):
        gpath = "groups[%d]" % (gi - 1)
        if not isinstance(group, dict):
            errors.append({"path": gpath, "issue": "分组必须是对象"})
            continue
        dimension = clean(group.get("dimension") or "")
        name = clean(group.get("name") or group.get("title") or "")
        if not dimension:
            errors.append({"path": gpath + ".dimension", "issue": "分组缺比较维度（problem/method/data/metric）"})
        if not name:
            errors.append({"path": gpath + ".name", "issue": "分组缺名称"})
        entry = {"id": "g%d" % gi, "path": gpath, "dimension": dimension, "name": name,
                 "comparison": clean(group.get("comparison") or ""), "works": []}
        works = _as_list(group.get("works") or group.get("work") or group.get("items")
                         or group.get("papers"))
        if not works:
            errors.append({"path": gpath + ".works", "issue": "分组内没有工作条目"})
        for wi, work in enumerate(works, 1):
            wpath = "%s.works[%d]" % (gpath, wi - 1)
            if not isinstance(work, dict):
                errors.append({"path": wpath, "issue": "工作条目必须是对象"})
                continue
            refs, missing = _resolve_refs(work.get("ref") or work.get("refs") or work.get("citation"), index)
            if missing:
                errors.append({"path": wpath + ".ref", "issue": "引用不存在: %s" % ", ".join(missing)})
            if not refs:
                errors.append({"path": wpath + ".ref", "issue": "工作条目没有引用来源"})
            fields = {}
            for field in WORK_FIELDS:
                fields[field] = clean(work.get(field) or "")
            for field in ("problem", "method", "finding"):
                if not fields[field]:
                    errors.append({"path": "%s.%s" % (wpath, field), "issue": "缺 %s" % field})
            if not fields["data"]:
                warnings.append({"path": wpath + ".data", "issue": "未写 data/评价基准（综述或理论研究可留空）"})
            if not fields["limitation"]:
                warnings.append({"path": wpath + ".limitation", "issue": "未写局限，空白推导会缺依据"})
            entry["works"].append({"id": "g%dw%d" % (gi, wi), "path": wpath,
                                   "ref": refs[0] if refs else "", "refs": refs,
                                   "text": clean(work.get("text") or ""), **fields})
        doc["groups"].append(entry)

    gap = (intro.get("gap") or intro.get("research_gap") or intro.get("gap_text")
           or intro.get("research_gap_text") or {})
    if isinstance(gap, str):
        gap = {"text": gap}
    gtext = _text(gap)
    grefs, gmissing = _resolve_refs(gap.get("from") or gap.get("refs") if isinstance(gap, dict) else [], index)
    if gmissing:
        errors.append({"path": "gap.from", "issue": "引用不存在: %s" % ", ".join(gmissing)})
    gtype = str((gap or {}).get("type") or "common_limitation").lower()
    if gtype not in GAP_TYPES:
        warnings.append({"path": "gap.type", "issue": "未知空白类型 %s，按 common_limitation 处理" % gtype})
        gtype = "common_limitation"
    if not gtext:
        errors.append({"path": "gap.text", "issue": "没有研究空白段落"})
    if not grefs:
        errors.append({"path": "gap.from", "issue": "空白没有指明由哪些已引工作推出"})
    doc["gap"] = {"id": "gap", "path": "gap", "text": gtext, "from": grefs, "type": gtype}

    contribs = _as_list(intro.get("contributions") or intro.get("contribution")
                        or intro.get("contrib") or intro.get("contribution_list"))
    for ci, item in enumerate(contribs, 1):
        cpath = "contributions[%d]" % (ci - 1)
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            errors.append({"path": cpath, "issue": "贡献条目必须是对象或字符串"})
            continue
        text = _text(item)
        if len(text) < 6:
            errors.append({"path": cpath, "issue": "贡献表述为空或过短"})
            continue
        evidence = [norm(e) for e in _as_list(item.get("evidence") or item.get("anchors")) if norm(e)]
        refs, missing = _resolve_refs(item.get("refs"), index)
        if missing:
            errors.append({"path": cpath + ".refs", "issue": "引用不存在: %s" % ", ".join(missing)})
        if not evidence and not refs:
            errors.append({"path": cpath + ".evidence", "issue": "贡献没有对应证据（fig/tab/sec 或引用）"})
        doc["contributions"].append({"id": "c%d" % ci, "path": cpath, "text": text,
                                     "evidence": evidence, "refs": refs})

    if not doc["background"]:
        errors.append({"path": "background", "issue": "没有研究背景段落"})
    if len(doc["groups"]) < 2:
        errors.append({"path": "groups", "issue": "相关工作少于两个分组，无法体现比较"})
    if not doc["contributions"]:
        errors.append({"path": "contributions", "issue": "没有贡献条目"})

    return doc, errors, warnings


def parse_evidence(anchor):
    m = EVIDENCE_RE.match(anchor.strip())
    if not m:
        return None, None
    kind = m.group(1).lower()
    kind = {"table": "tab", "section": "sec", "图": "fig", "表": "tab", "节": "sec"}.get(kind, kind)
    return kind, m.group(2)


def evidence_present(anchor, paper):
    """An anchor counts as present when the paper names that figure/table/section or quotes it."""
    kind, number = parse_evidence(anchor)
    if not kind:
        return False
    patterns = {
        "fig": [r"(?:fig(?:ure)?\.?|图)\s*%s\b" % re.escape(number)],
        "tab": [r"(?:tab(?:le)?\.?|表)\s*%s\b" % re.escape(number)],
        "sec": [r"(?:sec(?:tion)?\.?|节|§)\s*%s\b" % re.escape(number),
                r"^[#\s]*%s[\s、.．]" % re.escape(number)],
        "eq": [r"\(%s\)" % re.escape(number), r"eq(?:uation)?\.?\s*%s\b" % re.escape(number)],
        "alg": [r"alg(?:orithm)?\.?\s*%s\b" % re.escape(number)],
        "app": [r"app(?:endix)?\.?\s*%s\b" % re.escape(number)],
    }
    return any(re.search(p, paper, re.I | re.M) for p in patterns.get(kind, []))


def cited_ids(doc):
    ids = []
    for item in doc["background"]:
        ids.extend(item["refs"])
    for group in doc["groups"]:
        for work in group["works"]:
            ids.extend(work["refs"])
    ids.extend(doc["gap"].get("from") or [])
    for contrib in doc["contributions"]:
        ids.extend(contrib["refs"])
    out = []
    for rid in ids:
        if rid not in out:
            out.append(rid)
    return out


def author_year(record, language="en"):
    fam = model.surname(record) or ""
    year = model.year_of(record) or "n.d."
    authors = [model.family_of(a) for a in record.get("authors") or [] if model.family_of(a)]
    if language == "zh":
        if len(authors) <= 3:
            return "%s（%s）" % ("、".join(authors) if authors else fam, year)
        return "%s等（%s）" % (authors[0], year)
    if len(authors) == 1:
        return "%s (%s)" % (fam, year)
    if len(authors) == 2:
        return "%s & %s (%s)" % (authors[0], authors[1], year)
    return "%s et al. (%s)" % (fam, year)


def is_chinese(text):
    return has_cjk(text or "")
