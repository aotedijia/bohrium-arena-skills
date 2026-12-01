"""Verification for translated segments.

Everything here is a *mechanical* check on the pair (src, zh). It cannot judge
fluency, but it can catch the failures that matter in scientific translation:
dropped numbers, changed units, lost citation markers, flipped negation, ignored
glossary terms, and segments that were never translated at all.
"""
from __future__ import annotations

import re

NUM_RE = re.compile(
    r"(\d+(?:[.,]\d+)*)\s*"
    r"(%|‰|[KkMmBbGgTt](?![A-Za-z])|万|亿|千|百|倍|"
    r"billion|million|thousand|trillion|percent)?"
)
CITE_RE = re.compile(r"\[[\d,\s\-–]+\]|\(\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?\s*\)")
FIG_RE = re.compile(r"\b(?:Figure|Fig\.?|Table|Eq\.?|Equation|Section|Sec\.?|Appendix)\s*(\d+[A-Za-z]?)", re.I)
FIG_ZH_RE = re.compile(r"(图|表|式|公式|节|附录)\s*(\d+[A-Za-z]?)")
NEG_EN = ("not", "no", "none", "never", "without", "cannot", "can't", "nor", "neither", "fail")
NEG_ZH = ("不", "未", "无", "非", "没有", "无法", "不能", "并非", "否")
UNIT = {"k": 1e3, "K": 1e3, "m": 1e6, "M": 1e6, "b": 1e9, "B": 1e9,
        "g": 1e9, "G": 1e9, "t": 1e12, "T": 1e12,
        "千": 1e3, "万": 1e4, "百": 1e2, "亿": 1e8, "倍": 1.0,
        "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12,
        "percent": 1.0, "%": 1.0, "‰": 1.0}
LABEL_ZH = {"figure": "图", "fig": "图", "fig.": "图", "table": "表", "eq": "式", "eq.": "式",
            "equation": "式", "section": "节", "sec": "节", "sec.": "节", "appendix": "附录"}
CJK = re.compile(r"[\u4e00-\u9fff]")


def numbers(text: str) -> set[float]:
    """Numeric values with unit multipliers folded in: 1.1B -> 1.1e9, 1100万 -> 1.1e7."""
    out: set[float] = set()
    for m in NUM_RE.finditer(text or ""):
        raw, unit = m.group(1), m.group(2)
        try:
            val = float(raw.replace(",", ""))
        except ValueError:
            continue
        if unit:
            val *= UNIT.get(unit, 1.0)
        out.add(round(val, 6))
    return out


def citations(text: str) -> set[str]:
    return {re.sub(r"\s+", "", m.group(0)).lower() for m in CITE_RE.finditer(text or "")}


def refs(text: str) -> set[str]:
    """Figure/table/equation numbers, normalised to 'label:number'."""
    out = set()
    for m in FIG_RE.finditer(text or ""):
        label = re.sub(r"\.$", "", m.group(0).split()[0].lower())
        out.add(f"{label}:{m.group(1)}")
    for m in FIG_ZH_RE.finditer(text or ""):
        label = {v: k for k, v in LABEL_ZH.items()}.get(m.group(1), m.group(1))
        out.add(f"{label}:{m.group(2)}")
    return out


def has_negation(text: str, cues) -> bool:
    low = (text or "").lower()
    return any(re.search(rf"\b{c}\b", low) if c.isascii() else c in low for c in cues)


def check_segment(seg: dict, glossary: list[dict]) -> list[dict]:
    src, zh = seg.get("src", ""), (seg.get("zh") or "").strip()
    sid = seg.get("id")
    if seg.get("keep"):
        return []  # 人名、机构、代码仓库等按约定保留原文
    problems: list[dict] = []
    if not zh:
        return [{"id": sid, "kind": "untranslated", "detail": "该段没有译文"}]

    cjk = len(CJK.findall(zh))
    latin = len(re.findall(r"[A-Za-z]", zh))
    if cjk == 0 and latin > 20:
        problems.append({"id": sid, "kind": "untranslated",
                         "detail": "译文没有中文字符，疑似未翻译"})
    elif latin > max(40, cjk * 2):
        problems.append({"id": sid, "kind": "mostly_latin",
                         "detail": f"译文含 {latin} 个拉丁字母、仅 {cjk} 个汉字，可能只译了部分"})

    miss = numbers(src) - numbers(zh)
    if miss:
        problems.append({"id": sid, "kind": "number_missing",
                         "detail": "原文数字未在译文中出现：" + ", ".join(_fmt(v) for v in sorted(miss))})
    extra = numbers(zh) - numbers(src)
    if extra:
        problems.append({"id": sid, "kind": "number_added",
                         "detail": "译文出现原文没有的数字：" + ", ".join(_fmt(v) for v in sorted(extra))})

    lost_cite = citations(src) - citations(zh)
    if lost_cite:
        problems.append({"id": sid, "kind": "citation_lost",
                         "detail": "文献标记缺失：" + ", ".join(sorted(lost_cite))})

    lost_ref = refs(src) - refs(zh)
    if lost_ref:
        problems.append({"id": sid, "kind": "reference_lost",
                         "detail": "图表/公式编号缺失：" + ", ".join(sorted(lost_ref))})

    if has_negation(src, NEG_EN) and not has_negation(zh, NEG_ZH) and "not only" not in src.lower():
        problems.append({"id": sid, "kind": "negation_lost",
                         "detail": "原文含否定，译文未见否定词，需人工确认"})

    words = len(re.findall(r"[A-Za-z][A-Za-z\-']*", src)) or 1
    ratio = cjk / words  # 英文词 -> 汉字数，正常区间约 1.0–2.6
    if ratio < 0.6 or ratio > 3.2:
        problems.append({"id": sid, "kind": "length_ratio",
                         "detail": f"每英文词对应 {ratio:.2f} 个汉字，超出 0.6–3.2 的经验区间"})

    low_src, low_zh = src.lower(), zh.lower()
    for term in glossary:
        t, z = term.get("term", ""), (term.get("zh") or "").strip()
        if not z or not t:
            continue
        if not re.search(rf"\b{re.escape(t.lower())}\b", low_src):
            continue
        if z in zh or t.lower() in low_zh:
            continue  # 用锁定译名，或按惯例保留原文（模型名、方法名）
        problems.append({"id": sid, "kind": "glossary_miss",
                         "detail": f"术语「{t}」在译文中未使用锁定译名「{z}」"})
    return problems


def _fmt(v: float) -> str:
    if v >= 1e8 and v % 1e7 == 0:
        return f"{v / 1e8:g}亿"
    if v >= 1e4 and v % 1e4 == 0:
        return f"{v / 1e4:g}万"
    return f"{v:g}"


def check_all(segments: list[dict], glossary: list[dict]) -> dict:
    problems: list[dict] = []
    for seg in segments:
        problems.extend(check_segment(seg, glossary))
    translated = [s for s in segments if (s.get("zh") or "").strip()]
    by_kind: dict[str, int] = {}
    for p in problems:
        by_kind[p["kind"]] = by_kind.get(p["kind"], 0) + 1
    hard = {"number_missing", "number_added", "citation_lost", "reference_lost",
            "negation_lost", "glossary_miss"}  # 未译由 coverage 反映，不重复计入
    blocking = [p for p in problems if p["kind"] in hard]
    return {
        "segments": len(segments),
        "translated": len(translated),
        "coverage": round(len(translated) / max(1, len(segments)), 4),
        "problems": problems,
        "by_kind": by_kind,
        "blocking": len(blocking),
        "ok": not blocking and len(translated) == len(segments),
    }
