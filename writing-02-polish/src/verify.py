"""Verification: did the polish keep what it was not allowed to change?

This is the part a chat rewrite cannot do. Eight invariants are checked mechanically, and every
failure points at a unit id:

  protected   numbers, units, citations, cross-references, maths and identifiers survive verbatim
  numbers     a numeric value may not change silently (surface forms such as 0.50 -> 0.5 are fine)
  citations   the first-appearance order of citation keys is preserved
  hedge       claim strength may only change when the edit says so, and then it is flagged for the author
  terms       no new terminology drift is introduced
  closure     every token-level difference is attributable to a declared edit
  edit budget no unit is rewritten beyond recognition
  syntax      braces and $ stay balanced (LaTeX); no placeholder leaks into the deliverable
"""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

import diagnose
import glossary as gloss
import hedge
import protect
from protect import KIND_FAMILY, find_spans
from util import cjk_ratio, words

FAMILY_LABEL = {"num": "数值与单位", "cite": "引用", "ref": "图表/章节指向", "math": "公式",
                "identifier": "标识符", "latex": "LaTeX 结构"}
BLOCKING_CODE = "blocking"
WARN_CODE = "warning"


def _tok_spans(text):
    return [(m.group(0), m.start(), m.end()) for m in re.finditer(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]|[^\w\s]", text)]


def _cover(a0, a1, spans):
    if a1 <= a0:
        return 1.0
    total = covered = 0
    for i in range(a0, a1):
        total += 1
        if any(s <= i < e for s, e in spans):
            covered += 1
    return covered / float(total) if total else 1.0


def _family_keys(text):
    out = {}
    for span in find_spans(text):
        fam = KIND_FAMILY.get(span["kind"], span["kind"])
        out.setdefault(fam, Counter())[span["key"]] += 1
    return out


def run(doc, revised, rows, applied, rejected, glossary, meta):
    by_id = {u["unit_id"]: u for u in doc["units"]}
    texts = {u["unit_id"]: u["text"] for u in revised}
    language = meta.get("language", "en")
    target = meta.get("target_language", language)
    blocking, warnings, checks, uncovered = [], [], [], []

    def add(check_id, ok, detail, items=None, severity=BLOCKING_CODE):
        checks.append({"id": check_id, "status": "pass" if ok else "fail", "detail": detail})
        if not ok:
            bucket = blocking if severity == BLOCKING_CODE else warnings
            for item in items or [{"detail": detail}]:
                item = dict(item)
                item["check"] = check_id
                bucket.append(item)

    # 1. edits were actually applied -----------------------------------------------------------
    add("edits_applied", not rejected,
        "%d 条修改全部落地" % len(applied) if not rejected else "%d 条修改未能应用" % len(rejected),
        rejected)

    # 2. protected spans ----------------------------------------------------------------------
    protected_gaps = []
    for uid, unit in by_id.items():
        src = _family_keys(unit["text"])
        dst = _family_keys(texts.get(uid, unit["text"]))
        unit_rows = [r for r in applied if r["unit_id"] == uid]
        for fam in set(src) | set(dst):
            missing = src.get(fam, Counter()) - dst.get(fam, Counter())
            added = dst.get(fam, Counter()) - src.get(fam, Counter())
            if not missing and not added:
                continue
            # 译文整句重写时，单位的书写形式会跟着语种变（"8 周" -> "8 weeks"），数值本身不变
            translated = any(r["kind"] == "translation" for r in unit_rows)
            allowed = translated or \
                fam == "num" and any(r["kind"] == "number" for r in unit_rows) or \
                fam == "cite" and any(r["kind"] == "citation" for r in unit_rows)
            for key, n in missing.items():
                protected_gaps.append({"unit_id": uid, "family": fam, "change": "removed",
                                       "key": key, "count": n, "allowed": allowed})
            for key, n in added.items():
                protected_gaps.append({"unit_id": uid, "family": fam, "change": "added",
                                       "key": key, "count": n, "allowed": allowed})
    hard_gaps = [g for g in protected_gaps if not g["allowed"]]
    total_spans = sum(len(find_spans(u["text"])) for u in doc["units"])
    add("protected_spans", not hard_gaps,
        "%d 处受保护片段（数值/引用/公式/标识符）全部保持原样" % total_spans if not hard_gaps
        else "%d 处受保护片段被改动" % len(hard_gaps),
        [dict(g, detail="%s %s: %s" % (FAMILY_LABEL.get(g["family"], g["family"]),
                                       "丢失" if g["change"] == "removed" else "新增", g["key"]))
         for g in hard_gaps])

    # 3. numeric values -----------------------------------------------------------------------
    value_changes = []
    for g in protected_gaps:
        if g["family"] != "num" or g["change"] != "removed":
            continue
        base = g["key"].split("|")[0]
        same_unit = [o for o in protected_gaps
                     if o["unit_id"] == g["unit_id"] and o["family"] == "num" and o["change"] == "added"]
        if any(o["key"].split("|")[0] == base for o in same_unit):
            continue
        value_changes.append({"unit_id": g["unit_id"], "from": g["key"],
                              "to": ", ".join(o["key"] for o in same_unit) or "(缺失)"})
    add("number_values", not value_changes,
        "无数值被改写" if not value_changes else "%d 个数值被改写" % len(value_changes),
        [dict(v, detail="%s -> %s" % (v["from"], v["to"])) for v in value_changes])

    # 4. citation order --------------------------------------------------------------------
    def first_order(units):
        seen, order = set(), []
        for u in units:
            for span in find_spans(u["text"]):
                if KIND_FAMILY.get(span["kind"]) != "cite":
                    continue
                for key in span["key"].replace("cite:", "").split("|"):
                    if key and key not in seen:
                        seen.add(key)
                        order.append(key)
        return order
    src_order, dst_order = first_order(doc["units"]), first_order(revised)
    common = [k for k in src_order if k in set(dst_order)]
    reordered = common != [k for k in dst_order if k in set(src_order)]
    add("citation_order", not reordered,
        "引用首次出现顺序未变" if not reordered else "引用首次出现顺序发生变化",
        [{"detail": "before=%s after=%s" % (",".join(src_order[:8]), ",".join(dst_order[:8]))}]
        if reordered else None, WARN_CODE)

    # 5. claim strength ---------------------------------------------------------------------
    hedge_changes, undeclared = [], []
    for u in revised:
        before = (by_id[u["unit_id"]].get("hedge") or {}).get("tier")
        if before is None:
            before = hedge.tier(by_id[u["unit_id"]]["text"], language)[0]
        after = hedge.tier(u["text"], target)[0]
        if before == after:
            continue
        unit_rows = [r for r in applied if r["unit_id"] == u["unit_id"]]
        declared = [r for r in unit_rows if r.get("hedge_change")]
        direction = hedge.direction(before, after)
        record = {"unit_id": u["unit_id"], "before": before, "after": after,
                  "before_name": hedge.TIER_NAME[before], "after_name": hedge.TIER_NAME[after],
                  "direction": direction, "declared": bool(declared),
                  "source": by_id[u["unit_id"]]["text"], "revised": u["text"]}
        hedge_changes.append(record)
        if not declared:
            undeclared.append(dict(record, detail="%s: %s -> %s（未声明）" % (
                u["unit_id"], hedge.TIER_NAME[before], hedge.TIER_NAME[after])))
        elif declared[-1]["hedge_change"] != direction:
            undeclared.append(dict(record, detail="%s: 声明为 %s，实际 %s（%s -> %s）" % (
                u["unit_id"], declared[-1]["hedge_change"], direction,
                hedge.TIER_NAME[before], hedge.TIER_NAME[after])))
        else:
            warnings.append({"check": "claim_strength", "unit_id": u["unit_id"],
                             "detail": "%s: %s -> %s（%s，已声明，需作者确认）" % (
                                 u["unit_id"], hedge.TIER_NAME[before], hedge.TIER_NAME[after],
                                 direction)})
    add("claim_strength", not undeclared,
        "限定强度未变" if not hedge_changes else "%d 处限定强度变化，均已声明" % len(hedge_changes) if not undeclared
        else "%d 处限定强度被悄悄改变" % len(undeclared),
        undeclared)

    # 6. terminology -----------------------------------------------------------------------
    gloss.rebind(glossary, revised)
    term_after = gloss.evaluate(revised, glossary)
    term_before = meta.get("term_before") or []
    base_codes = {(v["code"], v["found"].lower()) for v in term_before}
    regressions = [v for v in term_after if (v["code"], v["found"].lower()) not in base_codes]
    add("term_regression", not regressions,
        "未引入新的术语漂移" if not regressions else "%d 处新增术语漂移" % len(regressions),
        [{"unit_id": v["first_unit"], "detail": "%s: %s -> %s" % (v["code"], v["found"], v["expected"])}
         for v in regressions])
    add("term_open", not term_after,
        "术语表全部落实" if not term_after else "%d 处术语问题仍存在（不阻断）" % len(term_after),
        [{"unit_id": v["first_unit"], "detail": "%s: %s -> %s" % (v["code"], v["found"], v["expected"])}
         for v in term_after], WARN_CODE)

    # 7. diff closure ----------------------------------------------------------------------
    for u in doc["units"]:
        uid = u["unit_id"]
        src, dst = u["text"], texts.get(uid, u["text"])
        if src == dst:
            continue
        sa, sb = _tok_spans(src), _tok_spans(dst)
        unit_rows = [r for r in applied if r["unit_id"] == uid]
        src_spans = [(r["src_start"], r["src_end"]) for r in unit_rows]
        dst_spans = [(r["dst_start"], r["dst_end"]) for r in unit_rows]
        sm = SequenceMatcher(None, [t for t, _, _ in sa], [t for t, _, _ in sb], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            a0 = sa[i1][1] if i1 < len(sa) else len(src)
            a1 = sa[i2 - 1][2] if i2 > i1 else a0
            b0 = sb[j1][1] if j1 < len(sb) else len(dst)
            b1 = sb[j2 - 1][2] if j2 > j1 else b0
            cov_a = _cover(a0, a1, src_spans)
            cov_b = _cover(b0, b1, dst_spans)
            if (a1 > a0 and cov_a < 0.5) or (b1 > b0 and cov_b < 0.5):
                uncovered.append({"unit_id": uid, "before": src[a0:a1][:80], "after": dst[b0:b1][:80],
                                  "coverage_src": round(cov_a, 2), "coverage_dst": round(cov_b, 2)})
    add("diff_closure", not uncovered,
        "改动全部可追溯到修改条目" if not uncovered else "%d 处改动没有对应条目" % len(uncovered),
        [dict(u, detail="%s: %r -> %r" % (u["unit_id"], u["before"], u["after"])) for u in uncovered])

    # 8. edit budget -----------------------------------------------------------------------
    over = []
    for u in doc["units"]:
        src, dst = u["text"], texts.get(u["unit_id"], u["text"])
        if src == dst:
            continue
        ratio = len(dst) / float(max(len(src), 1))
        translated = any(r["kind"] == "translation" for r in applied if r["unit_id"] == u["unit_id"])
        if translated:
            continue  # 中英互译必然整句重写，长度比不适用
        if ratio < 0.5 or ratio > 2.0:
            over.append({"unit_id": u["unit_id"], "detail": "长度比 %.2f（%d -> %d 字符）" % (
                ratio, len(src), len(dst))})
    add("edit_budget", not over,
        "无整段重写" if not over else "%d 句改动幅度超过 50%%" % len(over), over, WARN_CODE)

    # 9. syntax and placeholders ------------------------------------------------------------
    leaks = []
    for u in revised:
        for pattern, label in ((r"TODO|TBD|FIXME|XXX|\{\{|\u0001", "占位符"),
                               (r"\[\[|\]\]", "标记残留")):
            m = re.search(pattern, u["text"])
            if m:
                leaks.append({"unit_id": u["unit_id"], "detail": "%s: %s" % (label, m.group(0))})
    add("placeholder_leak", not leaks, "无占位符或标记残留" if not leaks else "存在残留标记", leaks)

    if meta.get("format") == "latex":
        bad = []
        for block in doc["blocks"]:
            if block["kind"] == "verbatim":
                continue
            text = "".join(texts.get(uid, by_id[uid]["text"]) for uid in block["unit_ids"]) \
                if block["unit_ids"] else block["text"]
            if text.count("{") != text.count("}"):
                bad.append({"unit_id": block.get("pid"), "detail": "花括号不平衡: %d vs %d" % (
                    text.count("{"), text.count("}"))})
            if len(re.findall(r"(?<!\\)(?:\\\\)*\$", text)) % 2:
                bad.append({"unit_id": block.get("pid"), "detail": "行内公式 $ 数量为奇数"})
        add("latex_syntax", not bad, "LaTeX 结构平衡" if not bad else "LaTeX 结构被破坏", bad)

    # 10. language -------------------------------------------------------------------------
    joined = "\n".join(u["text"] for u in revised)
    cjk = cjk_ratio(joined)
    lang_ok = True
    detail = "目标语言 %s，CJK 占比 %.2f" % (target, cjk)
    if target == "en" and cjk > 0.2:
        lang_ok = False
    if target == "zh" and cjk < 0.3:
        lang_ok = False
    add("target_language", lang_ok, detail,
        [{"detail": "输出语言与目标语言不符"}] if not lang_ok else None, WARN_CODE)

    # 11. lint re-run ----------------------------------------------------------------------
    after_issues = diagnose.run(revised, target)
    after_sum = diagnose.summarize(after_issues, revised)
    before_sum = meta.get("lint_before") or {}
    remaining_hard = [i for i in after_issues if i["severity"] == "hard"]
    add("lint_hard_after", after_sum["hard"] == 0,
        "硬错误 %d -> %d" % (before_sum.get("hard", 0), after_sum["hard"]),
        [{"unit_id": i["unit_id"], "detail": "%s: %s" % (i["code"], i["message"])}
         for i in remaining_hard[:15]] +
        ([{"detail": "另有 %d 条硬错误，见 diagnose.json" % (len(remaining_hard) - 15)}]
         if len(remaining_hard) > 15 else []),
        WARN_CODE)
    worse = after_sum["hard"] > before_sum.get("hard", 0)
    add("lint_regression", not worse,
        "硬错误未增加" if not worse else "硬错误由 %d 增至 %d" % (before_sum.get("hard", 0), after_sum["hard"]),
        [{"detail": "润色引入新的硬错误"}] if worse else None)

    status = "fail" if blocking else ("warn" if warnings else "pass")
    stats = {
        "units": len(doc["units"]),
        "units_edited": len(set(r["unit_id"] for r in applied)),
        "ops": len(applied),
        "ops_by_kind": dict(Counter(r["kind"] for r in applied).most_common()),
        "words_before": sum(words(u["text"]) for u in doc["units"]),
        "words_after": sum(words(u["text"]) for u in revised),
        "protected_spans": sum(len(find_spans(u["text"])) for u in revised),
        "protected_gaps": len(hard_gaps),
        "claims_changed": len(hedge_changes),
        "unlogged_blocks": len(uncovered),
        "hard_before": before_sum.get("hard", 0),
        "hard_after": after_sum["hard"],
        "soft_before": before_sum.get("soft", 0),
        "soft_after": after_sum["soft"],
        "term_violations_before": len(term_before),
        "term_violations_after": len(term_after),
    }
    return {
        "status": status,
        "blocking": blocking,
        "warnings": warnings,
        "checks": checks,
        "stats": stats,
        "hedge_changes": hedge_changes,
        "uncovered": uncovered,
        "term_violations": term_after,
        "lint_after": {"summary": after_sum,
                       "issues": [i for i in after_issues if i["severity"] == "hard"][:20]},
    }
