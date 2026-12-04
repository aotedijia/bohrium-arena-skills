"""Checks for the four qualities the task names: 立得住 / 分得清 / 说得实 / 对得上.

Structural gaps are blocking (a missing dimension, a contribution with no evidence, a dangling
citation). Judgement calls — a generic opening, a gap with no lexical link to the limitations it
cites, an absolute phrasing — are warnings, because the rule cannot see the argument, only its
surface.
"""
from __future__ import annotations

import re

import lint
import model
import schema
import styles
from util import cjk_ratio


def _add(checks, blocking, warnings, check_id, ok, detail, items=None, severity="blocking"):
    checks.append({"id": check_id, "status": "pass" if ok else "fail", "detail": detail})
    if ok:
        return
    target = blocking if severity == "blocking" else warnings
    for item in items or [{"detail": detail}]:
        target.append(dict(item, check=check_id))


def run(doc, library, paper, schema_errors, schema_warnings, language, style="gbt7714"):
    by_id = {r["id"]: r for r in library}
    checks, blocking, warnings = [], [], []
    background = doc["background"]
    groups = doc["groups"]
    gap = doc["gap"]
    contributions = doc["contributions"]

    # 1. four parts present
    missing = []
    if not background:
        missing.append("研究背景")
    if len(groups) < 2:
        missing.append("相关工作（≥2 组）")
    if not gap.get("text"):
        missing.append("研究空白")
    if not contributions:
        missing.append("贡献")
    _add(checks, blocking, warnings, "sections_complete", not missing,
         "四部分齐全" if not missing else "缺: %s" % "、".join(missing),
         [{"detail": "缺 %s" % m} for m in missing])

    # 2. every background claim carries a source or is marked as author judgement
    unsupported = [b for b in background if not b["refs"] and b["kind"] != "author"]
    _add(checks, blocking, warnings, "background_sourced", not unsupported,
         "背景论断均有出处或标注为作者判断" if not unsupported else
         "%d 条背景论断既无引用也未标注为作者判断" % len(unsupported),
         [{"unit": b["id"], "detail": b["text"][:60]} for b in unsupported])

    # 3. the background names a concrete problem instead of only framing
    concrete = [b for b in background if lint.has_problem_statement(b["text"])]
    _add(checks, blocking, warnings, "background_problem", bool(concrete),
         "背景交代了具体未解决问题" if concrete else "背景没有任何具体问题陈述",
         [{"detail": "通篇未出现 不足/受限/尚未/难以/however/limited 一类限定词"}], severity="warning")

    framing = []
    for b in background:
        for hit in lint.empty_framing(b["text"]):
            framing.append({"unit": b["id"], "detail": "%s：%s" % (hit["label"], hit["match"])})
    _add(checks, blocking, warnings, "no_empty_framing", not framing,
         "无套话式铺垫" if not framing else "%d 处空转铺垫" % len(framing), framing, severity="warning")

    # 4. related work is grouped along named dimensions, each group comparing several works
    thin, no_comp = [], []
    for g in groups:
        if len(g["works"]) < 2:
            thin.append({"unit": g["id"], "detail": "%s 只有 %d 项工作" % (g["name"], len(g["works"]))})
        if not g["comparison"]:
            no_comp.append({"unit": g["id"], "detail": "%s 未写比较结论" % g["name"]})
    _add(checks, blocking, warnings, "groups_comparable", not thin,
         "每组至少两项工作" if not thin else "%d 组只有一项工作，未形成比较" % len(thin),
         thin, severity="warning")
    _add(checks, blocking, warnings, "groups_compared", not no_comp,
         "每组都给出比较结论" if not no_comp else "%d 组没有比较结论" % len(no_comp), no_comp)

    dims = {}
    for g in groups:
        dims.setdefault(g["dimension"] or "(未命名)", []).append(g["name"])
    paired = [d for d, names in dims.items() if len(names) >= 2]
    _add(checks, blocking, warnings, "dimensions_shared", bool(paired),
         "同一维度下有可比的多个分组" if paired else "每个维度只有一个分组，无法横向比较",
         [{"detail": "维度分布: %s" % "; ".join("%s×%d" % (d, len(n)) for d, n in dims.items())}],
         severity="warning")

    # 5. the gap is derived from cited limitations, not asserted
    from_ids = gap.get("from") or []
    in_groups = {
        rid
        for g in groups
        for w in g["works"]
        for rid in ((w.get("refs") or []) + ([w["ref"]] if w.get("ref") else []))
        if rid
    }
    not_cited = [rid for rid in from_ids if rid not in in_groups]
    _add(checks, blocking, warnings, "gap_from_cited_work", bool(from_ids) and not not_cited,
         "空白的依据都在相关工作里出现过" if from_ids and not not_cited else
         ("空白未指明依据" if not from_ids else "%d 条依据未在相关工作中出现" % len(not_cited)),
         [{"detail": "未出现: %s" % ", ".join(not_cited)}] if not_cited else None)

    limitation_text = " ".join(
        w["limitation"]
        for g in groups
        for w in g["works"]
        if (set(w.get("refs") or []) | ({w["ref"]} if w.get("ref") else set())) & set(from_ids)
    )
    score, shared = lint.overlap(gap["text"], limitation_text)
    _add(checks, blocking, warnings, "gap_linked_to_limitations", bool(shared),
         "空白复述了所引工作的局限（重合词 %d 个）" % len(shared) if shared else
         "空白与所引工作的局限没有词面联系，可能是独立断言",
         [{"detail": "重合度 %.2f，未共享实词" % score}], severity="warning")
    _add(checks, blocking, warnings, "gap_has_contrast", lint.has_contrast(gap["text"]),
         "空白段落有转折/推论连接" if lint.has_contrast(gap["text"]) else "空白段落没有转折或推论连接词",
         [{"detail": gap["text"][:60]}], severity="warning")

    # 6. every contribution points at evidence that exists, and numbers come from the paper
    bad_anchor, bad_numbers = [], []
    for c in contributions:
        for anchor in c["evidence"]:
            if not schema.evidence_present(anchor, paper):
                bad_anchor.append({"unit": c["id"], "detail": "材料中找不到 %s" % anchor})
        for num in lint.numbers(c["text"]):
            if not lint.number_in_paper(num["raw"], paper):
                bad_numbers.append({"unit": c["id"], "detail": "材料中找不到数值 %s" % num["raw"]})
    _add(checks, blocking, warnings, "contributions_evidence", not bad_anchor,
         "贡献条目均指向材料中存在的图表/章节" if not bad_anchor else
         "%d 处证据锚点在材料中找不到" % len(bad_anchor), bad_anchor)
    _add(checks, blocking, warnings, "contribution_numbers", not bad_numbers,
         "贡献中的数值都能在材料中找到" if not bad_numbers else
         "%d 个数值在材料中找不到" % len(bad_numbers), bad_numbers)

    # 7. citations resolve, and the library is actually used
    index = schema.ref_index(library)
    dangling, placed_bad, missing_keys = [], [], []
    items = (background + [w for g in groups for w in g["works"]] + [gap] + contributions)
    for item in items:
        _pairs, missing = _scan(item["text"], index)
        for key in missing:
            missing_keys.append({"unit": item.get("id", ""), "detail": "未解析 %s" % key})
        for problem in _placement(item["text"]):
            placed_bad.append({"unit": item.get("id", ""), "detail": problem})
    _add(checks, blocking, warnings, "citations_resolved", not missing_keys,
         "所有引用标记都能落到文献条目" if not missing_keys else
         "%d 个标记未解析" % len(missing_keys), missing_keys)

    cited = schema.cited_ids(doc)
    unresolved_structured = [rid for rid in cited if rid not in by_id]
    _add(checks, blocking, warnings, "refs_exist", not unresolved_structured,
         "结构化引用全部存在" if not unresolved_structured else
         "%d 条引用不在文献库中" % len(unresolved_structured),
         [{"detail": rid} for rid in unresolved_structured])

    unused = [r for r in library if r["id"] not in cited]
    _add(checks, blocking, warnings, "reference_coverage", not unused,
         "%d 条文献全部被引用" % len(library) if not unused else
         "%d 条文献未被引用" % len(unused),
         [{"record": r["id"], "detail": (r.get("title") or "")[:70]} for r in unused],
         severity="warning")

    _add(checks, blocking, warnings, "citation_placement", not placed_bad,
         "引用标记都附着在论断句内" if not placed_bad else "%d 处标记未附着于论断" % len(placed_bad),
         placed_bad, severity="warning")

    # 7b. a declared reference that never appears — as a marker or as a typed author-year citation
    unmarked = []
    by_id = {r["id"]: r for r in library}
    for item in items:
        if not item.get("refs"):
            continue
        if str(item.get("path") or "").startswith("groups") and not (item.get("text") or "").strip():
            # the work sentence is generated from problem/method/data/finding, and the renderer
            # inserts [@ref] itself, so there is no source text to look for a marker in
            continue
        declared = set(item["refs"])
        marked = set()
        for _s, _e, keys in _marker_keys(item["text"]):
            for key in keys:
                rid = index.get(key.lower())
                if rid:
                    marked.add(rid)
        for rid in sorted(declared - marked):
            rec = by_id.get(rid)
            if rec and _author_year_in_text(item["text"], rec):
                marked.add(rid)
                continue
            unmarked.append({"unit": item.get("id", ""), "detail": "声明了 %s 但正文未标出" % rid})
    _add(checks, blocking, warnings, "refs_marked_in_text", not unmarked,
         "声明的引用都在正文标出" if not unmarked else "%d 处声明引用未在正文出现" % len(unmarked),
         unmarked, severity="warning")

    # 7c. citation form must match the requested style: numeric text in APA, author-year text in numeric
    numeric_style = styles.STYLES.get(style, {}).get("system") == "numeric"
    form_bad = []
    all_prose = " ".join(i["text"] for i in items)
    has_author_year = bool(re.search(r"\((?:[A-Z][\w\-']+\s*(?:et al\.?|&[^)]*)?,?\s*)(?:19|20)\d{2}[a-z]?\)", all_prose)) \
        or bool(re.search(r"（[\u4e00-\u9fff]{2,10}(?:等)?[，,\s]*(?:19|20)\d{2}）", all_prose))
    has_numeric = bool(re.search(r"\[\d+(?:[,-]\d+)*\]", all_prose))
    if numeric_style and has_author_year:
        form_bad.append({"detail": "目标为数字制，正文出现著者—年引用"})
    if not numeric_style and has_numeric:
        form_bad.append({"detail": "目标为著者—年制，正文出现数字编号引用"})
    _add(checks, blocking, warnings, "citation_form", not form_bad,
         "引用形式与目标制式一致" if not form_bad else "引用形式与目标制式不符", form_bad,
         severity="warning")

    # 8. numbers in the author's own claims are checked against the materials; numbers quoted from
    #    cited work belong to those papers and are not verifiable here, so they are left out.
    loose_numbers = []
    for item in background + [gap] + contributions:
        for num in lint.numbers(item["text"]):
            if not lint.number_in_paper(num["raw"], paper):
                loose_numbers.append({"unit": item.get("id", ""), "detail": num["raw"]})
    _add(checks, blocking, warnings, "numbers_in_material", not loose_numbers,
         "正文数值均可在材料中核对" if not loose_numbers else
         "%d 个数值不在材料中（若引自他人工作需在文献中可查）" % len(loose_numbers),
         loose_numbers, severity="warning")

    absolutes = []
    for item in items:
        for hit in lint.absolutes(item["text"]):
            absolutes.append({"unit": item.get("id", ""), "detail": "%s：%s" % (hit["label"], hit["match"])})
    _add(checks, blocking, warnings, "no_unsupported_absolutes", not absolutes,
         "无未加证据的绝对化表述" if not absolutes else "%d 处绝对化表述" % len(absolutes),
         absolutes, severity="warning")

    all_text = " ".join(i["text"] for i in items)
    ratio = cjk_ratio(all_text)
    ok_lang = (language == "zh" and ratio >= 0.25) or (language == "en" and ratio <= 0.15)
    _add(checks, blocking, warnings, "language_consistent", ok_lang,
         "语言与目标语言一致（中文字符占比 %.0f%%）" % (ratio * 100) if ok_lang else
         "目标语言为 %s，但正文中文字符占比 %.0f%%" % (language, ratio * 100),
         [{"detail": "中文字符占比 %.2f" % ratio}], severity="warning")

    for err in schema_errors:
        blocking.append(dict(err, check="schema",
                             detail="%s: %s" % (err.get("path", "-"), err.get("issue", ""))))
    for warn in schema_warnings:
        warnings.append(dict(warn, check="schema",
                             detail="%s: %s" % (warn.get("path", "-"), warn.get("issue", ""))))

    status = "fail" if blocking else ("warn" if warnings else "pass")
    return {
        "status": status,
        "blocking": blocking,
        "warnings": warnings,
        "checks": checks,
        "stats": {
            "background": len(background),
            "groups": len(groups),
            "works": sum(len(g["works"]) for g in groups),
            "dimensions": len(dims),
            "contributions": len(contributions),
            "refs_total": len(library),
            "refs_cited": len([r for r in library if r["id"] in cited]),
            "coverage": round(len([r for r in library if r["id"] in cited]) / float(len(library)), 2) if library else 0.0,
            "words": len(re.findall(r"[A-Za-z][A-Za-z\-]+", all_text)) + len(re.findall(r"[\u4e00-\u9fff]", all_text)),
        },
    }


def _scan(text, index):
    import cites

    return cites.scan(text, index)


def _author_year_in_text(text, record):
    """A declared reference may be marked by typing the citation instead of `[@id]`."""
    fam = model.surname(record)
    year = model.year_of(record)
    if not fam or not year:
        return False
    pattern = r"%s[^()\u3002\uff1b;]{0,60}?%s" % (re.escape(fam), year)
    return bool(re.search(pattern, text or "", re.I))


def _marker_keys(text):
    import cites

    return cites.markers(text)


def _placement(text):
    import cites

    return [p["issue"] for p in cites.placement_problems(text)]
