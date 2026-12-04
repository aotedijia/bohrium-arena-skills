"""Consistency checks between manuscript, citations and bibliography.

Two kinds of finding. Structural ones are exact and can block: an unresolved citation, a number
gap, a record cited twice under different numbers, an entry nobody cites. The claim-level match is
a lexical proxy — it shares content words between the citing sentence and the reference title — and
is therefore only a warning, never a verdict on whether the source really supports the claim.
"""
from __future__ import annotations

import re

import model
import renumber

STOP = set("""a an the of in on at to for with by from and or but as is are was were be been being
this that these those we our it its their they them than then which who whom whose not no can may
might could should would using used use based between among during after before under over such more
most less least also both each other others same different however therefore thus moreover
furthermore result results study studies group groups patient patients method methods table figure
fig supplementary here there what when where why how all any some one two three four five six seven
eight nine ten new high low large small significant increased decreased compared associated
effect effects role roles analysis approach model models data set sets""".split())
NUMBER = re.compile(r"^[\d\W]+$")
ZH_STOP = set("""的 了 和 与 及 在 是 为 对 中 上 下 也 都 而 或 但 并 被 由 从 到 其 该 此 这 那 之 者
个 些 等 各 每 不 无 有 可 能 会 将 已 未 很 更 最 较 又 再 还 就 才 则 若 如 因 故 所 以 于 把 让
研究 结果 方法 分析 数据 模型 患者 组 我们 本文 该文""".split())


def _content(text):
    out = set()
    for token in re.findall(r"[A-Za-z][A-Za-z\-]{2,}|[\u4e00-\u9fff]+", text or ""):
        low = token.lower()
        if low in STOP or NUMBER.match(low):
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]+", low):
            if len(low) == 1:
                continue
            for i in range(len(low) - 1):
                gram = low[i:i + 2]
                if gram not in ZH_STOP:
                    out.add(gram)
            continue
        out.add(low)
    return out


def support_score(sentence, record):
    claim = _content(sentence)
    title = _content(record.get("title"))
    extra = _content(" ".join(record.get("keywords") or [])) | _content((record.get("abstract") or "")[:2000])
    if not claim or not title:
        return 0.0, []
    hits = sorted(claim & (title | extra))
    title_hits = claim & title
    score = len(title_hits) / float(len(title))
    return round(score, 3), hits


def claim_table(occurrences, by_id):
    rows = []
    for occ in occurrences:
        for rid in occ.get("resolved") or []:
            rec = by_id.get(rid, {})
            if _script(occ["sentence"]) != _script(rec.get("title") or ""):
                rows.append({
                    "unit_id": occ["unit_id"], "raw": occ["raw"], "record_id": rid,
                    "title": (rec.get("title") or "")[:100], "score": None,
                    "shared_terms": [], "verdict": "not_comparable",
                    "note": "正文与题名语言不同，词面重合度无意义",
                })
                continue
            score, hits = support_score(occ["sentence"], rec)
            verdict = ("lexical_match" if score >= 0.30 else
                       "weak" if score >= 0.15 else "no_overlap")
            rows.append({
                "unit_id": occ["unit_id"], "raw": occ["raw"], "record_id": rid,
                "title": (rec.get("title") or "")[:100], "score": score,
                "shared_terms": hits[:8], "verdict": verdict,
                "note": "词面重合度，仅作线索；是否真正支持论断需读原文",
            })
    return rows


def _script(text):
    return "zh" if re.search(r"[\u4e00-\u9fff]", text or "") else "en"


def run(occurrences, library, numbers, numbering_problems, style_system, bibliography_lines):
    by_id = {r["id"]: r for r in library}
    blocking, warnings, checks = [], [], []

    def add(check_id, ok, detail, items=None, severity="blocking"):
        checks.append({"id": check_id, "status": "pass" if ok else "fail", "detail": detail})
        if not ok:
            (blocking if severity == "blocking" else warnings).extend(
                [dict(i, check=check_id) for i in (items or [{"detail": detail}])])

    missing = [o for o in occurrences if o.get("unresolved")]
    ambiguous = [o for o in occurrences if o.get("ambiguous")]
    add("citations_resolved", not missing,
        "%d 处引用全部落到文献条目" % len(occurrences) if not missing else
        "%d 处引用找不到对应条目" % len(missing),
        [{"unit_id": o["unit_id"], "raw": o["raw"],
          "detail": "未匹配: %s" % ", ".join(o["unresolved"])} for o in missing])
    add("citation_unambiguous", not ambiguous,
        "无歧义引用" if not ambiguous else "%d 处引用匹配到多条文献" % len(ambiguous),
        [{"unit_id": o["unit_id"], "raw": o["raw"],
          "detail": "同作者同年多条: %s" % ", ".join(o["ambiguous"])} for o in ambiguous])

    dup = renumber.duplicates_left(occurrences)
    add("no_duplicate_numbers", not dup,
        "同一引用内无重复条目" if not dup else "%d 处引用重复指向同一条目" % len(dup),
        [{"unit_id": d["unit_id"], "detail": "%s -> %s" % (d["raw"], d["resolved"])} for d in dup])

    add("numbering_continuous", not numbering_problems,
        "编号连续且按首次出现排序" if not numbering_problems else "编号存在问题",
        numbering_problems)

    unused = renumber.unused(library, occurrences)
    add("no_unused_entries", not unused,
        "%d 条文献全部被引用" % len(library) if not unused else "%d 条文献未被引用" % len(unused),
        [{"record_id": r["id"], "detail": "未引用: %s (%s)" % (r.get("title", "")[:60], r.get("year", ""))}
         for r in unused], severity="warning")

    forms = {(o.get("converted_form") or o["form"]) for o in occurrences} - {"latex"}
    mixed = len(forms) > 1
    target_ok = (style_system == "numeric" and forms <= {"numeric"}) or \
                (style_system == "author_year" and forms <= {"author_year"})
    add("system_consistent", not mixed and target_ok,
        "正文引用形式与目标制式一致" if (not mixed and target_ok) else
        "正文混用引用形式或与目标制式不符",
        [{"detail": "出现形式: %s；目标制式: %s" % (sorted(forms), style_system)}]
        if (mixed or not target_ok) else None, severity="warning")

    incomplete = [r for r in library if {"缺题名", "缺作者", "缺年份"} & set(r.get("warnings") or [])]
    add("metadata_complete", not incomplete,
        "条目基本字段齐全" if not incomplete else "%d 条文献缺关键字段" % len(incomplete),
        [{"record_id": r["id"], "detail": "%s: %s" % (r.get("title", "")[:60],
                                                      ", ".join(sorted(set(r["warnings"]) & {"缺题名", "缺作者", "缺年份"})))}
         for r in incomplete], severity="warning")

    claims = claim_table(occurrences, by_id)
    weak = [c for c in claims if c["verdict"] == "no_overlap"]
    add("claim_support", not weak,
        "%d 条引用句与文献题名有词面重合" % len(claims) if not weak else
        "%d 条引用句与所引文献题名无词面重合" % len(weak),
        [{"unit_id": c["unit_id"], "detail": "%s 与 %s" % (c["raw"], c["record_id"])} for c in weak],
        severity="warning")

    add("bibliography_written", bool(bibliography_lines),
        "%d 条文献已按目标格式输出" % len(bibliography_lines) if bibliography_lines else "文献表为空")

    status = "fail" if blocking else ("warn" if warnings else "pass")
    return {
        "status": status, "blocking": blocking, "warnings": warnings, "checks": checks,
        "claims": claims,
        "stats": {
            "occurrences": len(occurrences),
            "records": len(library),
            "cited": len({rid for o in occurrences for rid in o.get("resolved") or []}),
            "unused": len(unused),
            "missing": len(missing),
            "ambiguous": len(ambiguous),
            "claims_weak": len(weak),
            "claims_checked": len(claims),
            "numbers": len(numbers),
        },
    }
