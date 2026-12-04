"""Draft atomic claims with evidence anchors from a parsed paper.

The drafting step is deliberately conservative: it selects declarative sentences,
splits only on separators that keep each part grammatical, and labels every draft
``draft: true``. The agent then confirms or rewrites subject/relation/object; the
validator refuses anything that cannot be traced back to a block of the PDF.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import assertion
from relations import DEFAULT_TYPES, RELATIONS, find_hedges, guess_relation, has_broad_scope, is_declarative

SENT_SPLIT = re.compile(
    r"(?:(?<=[.!?])\s+(?=[A-Z0-9(\[\u4e00-\u9fff\"“])|(?<=[。！？])(?=\s*[^\s”’）\]】]))"
)
SKIP_PAT = re.compile(r"^(?:figure|fig\.?|table|algorithm|listing|references?|acknowledg)\s*[0-9]?", re.I)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
ARXIV_RE = re.compile(r"arXiv:(\d{4}\.\d{4,5})(v\d+)?", re.I)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
CLAIM_CUE = re.compile(
    r"\b(we|our|this|these|results?|model|method|approach|dataset|system)\b|"
    r"我们|本文|本研究|实验|结果|模型|方法|系统|数据集|表明|提出|达到|提升|降低|优于",
    re.I,
)
MAX_CLAIMS = 60

ROLE_ORDER = {"abstract": 0, "conclusion": 1, "discussion": 2, "experiment": 3,
              "intro": 4, "method": 5, "other": 6, "appendix": 7}


def role_of(section: str) -> str:
    low = (section or "").lower()
    for role, keys in (
        ("abstract", ("abstract", "摘要")),
        ("conclusion", ("conclusion", "结论", "总结")),
        ("discussion", ("discussion", "讨论")),
        ("experiment", ("result", "experiment", "evaluation", "benchmark", "analysis", "实验", "结果")),
        ("method", ("method", "approach", "model", "方法", "模型")),
        ("intro", ("introduction", "引言", "前言")),
    ):
        if any(k in low for k in keys):
            return role
    if "appendix" in low or "附录" in low:
        return "appendix"
    return "other"


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    raw = [s.strip() for s in SENT_SPLIT.split(text) if s.strip()]
    out = []
    for s in raw:
        if out and re.match(r"^\d{1,2}[:：]", s):
            out[-1] = f"{out[-1]} {s}"
        elif out and re.match(r"^[a-z]", s) and not re.search(r"[.!?。！？]\s*$", out[-1]):
            out[-1] = f"{out[-1]} {s}"  # 断词或软连字符造成的残句，接回上一句
        else:
            out.append(s)
    return out


def atomic_parts(sentence: str) -> list[str]:
    """只在分号与对比连词处切分，保持每部分仍是完整分句。"""
    parts = re.split(r";\s+|,\s+(?:whereas|while|but)\s+|\s+(?:whereas|while)\s+", sentence)
    out = [p.strip(" ,") for p in parts if len(p.strip(" ,")) > 30]
    return out or [sentence.strip()]


def blocks_with_sections(parsed: dict) -> list[dict]:
    sec_of: dict[int, str] = {}

    def walk(nodes, parent=""):
        for n in nodes:
            path = f"{parent} / {n['title']}" if parent else n["title"]
            for bid in n.get("blocks") or []:
                sec_of[bid] = path
            walk(n.get("children", []), path)

    walk(parsed.get("sections") or [])
    out = []
    for page in parsed.get("pages", []):
        for b in page.get("blocks", []):
            text = (b.get("text") or "").strip()
            if not text or SKIP_PAT.match(text):
                continue
            section = sec_of.get(b.get("id"), "")
            if re.search(r"references?|bibliography|参考文献", section, re.I):
                continue
            out.append({"block_id": b.get("id"), "page": page["page"],
                        "section": section, "text": text})
    return out


def guess_entity(text: str) -> tuple[str, str]:
    """Return (label, type) for a crude noun-phrase span."""
    t = re.sub(r"\s+", " ", text).strip(" .,:;")
    low = t.lower()
    if re.search(r"dataset|corpus|benchmark|数据集", low):
        return t[:80], "dataset"
    if re.search(r"accuracy|iou|f1|precision|recall|error|latency|time|%|指标", low):
        return t[:80], "metric"
    if re.search(r"\bmodel\b|\bmethod\b|\bapproach\b|\bsystem\b|\bnetwork\b|模型|方法", low):
        return t[:80], "model"
    if re.search(r"\blimitation|\bfail|\bcannot|局限", low):
        return t[:80], "limitation"
    if re.search(r"\btask\b|\bbenchmark\b|任务", low):
        return t[:80], "task"
    return t[:80], "result"


LEAD_ADV = re.compile(
    r"^(?:using|in|by|with|here|however|moreover|furthermore|additionally|therefore|thus|"
    r"to this end|as a result|for example|in this work|in our experiments|we|our|this|these|it)\b",
    re.I,
)


def main_entity(parsed: dict) -> tuple[str, str]:
    """论文自身的方法/系统名，用于主语退化为代词时的兜底。"""
    title = (parsed.get("title") or "").strip()
    text = title + " " + " ".join(
        (b.get("text") or "") for page in (parsed.get("pages") or [])[:2] for b in page.get("blocks", [])
    )
    acronyms = re.findall(r"\b([A-Z]{2,6})\b", text)
    if acronyms:
        from collections import Counter
        name = Counter(acronyms).most_common(1)[0][0]
        return name, "method"
    return (title[:80] or "the method"), "method"


def draft_claim(sentence: str, block: dict, idx: int, entity: tuple[str, str] = ("the method", "method")) -> dict:
    rel = guess_relation(sentence)
    m = re.search(r"\b(achiev\w*|improv\w*|reduc\w*|outperform\w*|use[sd]?|using|train\w*|"
                  r"evaluat\w*|produc\w*|generat\w*|requir\w*|caus\w*|consist\w*|"
                  r"perform\w*|introduc\w*|propos\w*|present\w*|develop\w*|build|built|"
                  r"construct\w*|collect\w*|contain\w*|includ\w*|show\w*|find|observ\w*|"
                  r"reach\w*|releas\w*|demonstrat\w*|led to|leads to|result\w* in)\b", sentence, re.I)
    if m:
        subj_raw, obj_raw = sentence[: m.start()], sentence[m.end():]
    else:
        mid = len(sentence) // 2
        cut = sentence.find(" ", mid)
        cut = len(sentence) if cut == -1 else cut
        subj_raw, obj_raw = sentence[:cut], sentence[cut:]

    subj_clean = re.sub(r"^[^,]{0,40},\s*", "", subj_raw) if LEAD_ADV.match(subj_raw.strip()) else subj_raw
    subj_clean = subj_clean.strip(" ,;:—-")
    if subj_clean[:1].islower() and " " in subj_clean:
        subj_clean = subj_clean.split(" ", 1)[1]  # 断词残片，去掉首个不完整词
    if len(subj_clean) < 4 or LEAD_ADV.match(subj_clean):
        subj, subj_t = entity  # 主语是"We/This"等代词或状语从句，退回论文主实体
    else:
        subj, subj_t = guess_entity(subj_clean[-120:])

    obj_clean = re.sub(r"^(?:that|which|to be|the fact that)\s+", "", obj_raw.strip(" ,;:"), flags=re.I)
    obj_clean = re.sub(r"^(?:on|in|to|with|by|for|at|from|of|the|a|an|its|their|our|this|these)\s+",
                       "", obj_clean, flags=re.I)
    obj_clean = re.split(r",\s*(?:and|which|where|while|but|so)\b", obj_clean)[0]
    if len(obj_clean) > 90:
        obj_clean = obj_clean[:90].rsplit(" ", 1)[0]
    obj, obj_t = guess_entity(obj_clean[:120] or sentence[-40:])

    d_sub, d_obj = DEFAULT_TYPES.get(rel, ("method", "result"))
    sub_ok, obj_ok, _ = RELATIONS.get(rel, ({d_sub}, {d_obj}, ""))
    if subj_t not in sub_ok:
        subj_t = d_sub
    if obj_t not in obj_ok:
        obj_t = d_obj

    hedges = find_hedges(sentence)
    ev_type = "inferred" if hedges else "direct"
    conf = (
        {"basis": f"原文含限定词 {'、'.join(hedges[:3])}，标为推论", "level": "inferred"}
        if hedges
        else {"basis": "原文陈述句", "level": "medium"}
    )
    claim = {
        "id": f"c{idx:03d}",
        "text": sentence.strip(),
        "subject": {"label": subj, "type": subj_t},
        "relation": rel,
        "object": {"label": obj, "type": obj_t},
        "qualifiers": {"condition": "", "scope": ""},
        "evidence": {"quote": sentence.strip(), "page": block["page"],
                     "block_id": block["block_id"], "section": block["section"],
                     "type": ev_type},
        "confidence": conf,
        "draft": True,
        "warnings": (["断言范围可能过宽（含 all/every/only 等）"] if has_broad_scope(sentence) else []),
    }
    claim["assertion_id"] = assertion.assertion_id(claim)
    return claim


def build_claims(parsed: dict, limit: int = MAX_CLAIMS) -> list[dict]:
    cands: list[tuple[int, int, str, dict]] = []
    seen: set[str] = set()
    for block in blocks_with_sections(parsed):
        role = role_of(block["section"])
        if role in ("appendix",):
            continue
        for sent in sentences(block["text"]):
            min_len = 15 if CJK_RE.search(sent) else 45
            if not (min_len <= len(sent) <= 320) or not is_declarative(sent):
                continue
            if not CLAIM_CUE.search(sent):
                continue
            for part in atomic_parts(sent):
                key = re.sub(r"\W+", "", part.lower())[:120]
                if key in seen:
                    continue
                seen.add(key)
                score = ROLE_ORDER.get(role, 6) * 10
                if re.search(r"\d", part):
                    score -= 5
                cands.append((score, block["page"], part, block))
    cands.sort(key=lambda t: (t[0], t[1]))
    entity = main_entity(parsed)
    return [draft_claim(part, block, i + 1, entity) for i, (_s, _p, part, block) in enumerate(cands[:limit])]


def _extract_year(text: str, arxiv_id: str | None, pdf_meta: dict) -> int | None:
    if arxiv_id and re.match(r"^\d{4}\.", arxiv_id):
        yy = int(arxiv_id[:2])
        return (2000 + yy) if yy <= 50 else (1900 + yy)
    for pat in (
        r"(?:©|copyright|published|accepted|submitted|proceedings|preprint)[^.\n]{0,40}\b(19\d{2}|20[0-3]\d)\b",
        r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(19\d{2}|20[0-3]\d)\b",
    ):
        m = re.search(pat, text, re.I)
        if m:
            return int(m.group(1))
    for k in ("creationDate", "modDate"):
        raw = str(pdf_meta.get(k) or "")
        m = re.search(r"D:(19\d{2}|20[0-3]\d)", raw)
        if m:
            return int(m.group(1))
    years = [int(y.group(1)) for y in YEAR_RE.finditer(text)]
    recent = [y for y in years if 1990 <= y <= 2030]
    return max(recent) if recent else (years[0] if years else None)


def paper_meta(parsed: dict) -> dict:
    src = parsed.get("source") or {}
    pdf_meta = src.get("pdf_metadata") or {}
    text = " ".join(
        (b.get("text") or "") for page in parsed.get("pages", [])[:2] for b in page.get("blocks", [])
    )
    doi = DOI_RE.search(text)
    arxiv = ARXIV_RE.search(text)
    arxiv_id = arxiv.group(1) if arxiv else None
    version = arxiv.group(2) if (arxiv and arxiv.group(2)) else None
    if not version:
        vm = re.search(r"(?:^|[\s_\-.])(v\d+)(?:$|[\s_\-.])", str(src.get("file") or ""), re.I)
        if vm:
            version = vm.group(1).lower()
    year = _extract_year(text, arxiv_id, pdf_meta)

    title = (parsed.get("title") or "").strip() or (pdf_meta.get("title") or "").strip() or None
    authors: list[str] = []
    title_norm = re.sub(r"\s+", " ", (title or "")).strip().lower()
    p1 = parsed.get("pages") or []
    if p1:
        for b in p1[0].get("blocks", [])[:5]:
            t = (b.get("text") or "").strip()
            if len(t) < 20 or re.sub(r"\s+", " ", t).strip().lower() == title_norm:
                continue
            if re.match(r"^[A-Z][\w\-.´']+(?:\s+[A-Z][\w\-.´']*){1,4}", t) and len(t) < 400:
                authors.append(t)
    if not authors and pdf_meta.get("author"):
        authors = [a.strip() for a in re.split(r"[;,]\s*", str(pdf_meta["author"])) if a.strip()][:5]

    return {
        "title": title,
        "authors": authors[:5],
        "year": year,
        "version": version,
        "doi": doi.group(0) if doi else None,
        "arxiv_id": arxiv_id,
        "file": src.get("file"),
        "pages": src.get("pages"),
        "sha256_16": src.get("sha256_16"),
    }


def write_claims(out_dir: Path, parsed: dict, claims: list[dict]) -> None:
    payload = {"source": paper_meta(parsed), "claims": claims,
               "stats": {"claims": len(claims), "drafts": sum(1 for c in claims if c.get("draft")),
                         "pages": (parsed.get("source") or {}).get("pages")}}
    (out_dir / "claims.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
