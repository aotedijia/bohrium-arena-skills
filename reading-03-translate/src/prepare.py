"""Turn a parsed paper into translation units and a term base.

The unit of work is a *sentence group*: consecutive sentences from the same block,
merged up to a character budget. Grouping keeps cross-sentence context (pronouns,
"however", "as shown above") inside one unit while still bounding the output size,
which is what makes batching possible under a fixed per-response token budget.

Segment ids are stable: ``s{page:02d}-{block}-{idx}``. They are written into the
submitted trace and into every output, so a reviewer can map a translated line
back to a PDF page and block without rerunning anything.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9(\[\u4e00-\u9fff\"“])")
SKIP_PAT = re.compile(r"^(?:figure|fig\.?|table|algorithm|listing|references?)\s*[0-9]", re.I)
STOP = {
    "the", "a", "an", "of", "in", "on", "for", "and", "or", "to", "with", "by", "as", "at",
    "from", "that", "this", "these", "those", "is", "are", "was", "were", "be", "been", "we",
    "our", "it", "its", "their", "can", "may", "which", "while", "than", "such", "both",
    "has", "have", "had", "not", "but", "also", "more", "most", "all", "each", "other",
}
UNIT_CHARS = 700  # bilingual output budget per unit


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    raw = [s.strip() for s in SENT_SPLIT.split(text) if s.strip()]
    out: list[str] = []
    for s in raw:
        if out and re.match(r"^\d{1,2}[:：]", s):
            out[-1] = f"{out[-1]} {s}"
        else:
            out.append(s)
    return [s for s in out if len(s) > 12]


def block_texts(parsed: dict) -> list[dict]:
    """正文块按阅读顺序展开，带页码与所属章节。"""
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
                continue  # 参考文献条目整条照录，不做翻译单元
            out.append(
                {
                    "block_id": b.get("id"),
                    "page": page["page"],
                    "section": section,
                    "text": text,
                    "math": bool(b.get("math")),
                }
            )
    return out


AUTHOR_PAT = re.compile(r"^(?:[A-Z][\w\-\u00b4']+[0-9,]*\s+){4,}")


def build_segments(parsed: dict, unit_chars: int = UNIT_CHARS) -> list[dict]:
    segs: list[dict] = []
    for blk in block_texts(parsed):
        sents = sentences(blk["text"])
        if not sents:
            continue
        keep = bool(blk["page"] == 1 and AUTHOR_PAT.match(blk["text"]) and blk["block_id"] <= 4)
        group: list[str] = []
        idx = 0
        for s in sents:
            if group and sum(len(x) for x in group) + len(s) > unit_chars:
                segs.append(_seg(blk, idx, group, keep))
                idx += 1
                group = []
            group.append(s)
        if group:
            segs.append(_seg(blk, idx, group, keep))
    return segs


def _seg(blk: dict, idx: int, group: list[str], keep: bool = False) -> dict:
    src = " ".join(group)
    return {
        "id": f"s{blk['page']:02d}-{blk['block_id']}-{idx}",
        "page": blk["page"],
        "block_id": blk["block_id"],
        "section": blk["section"],
        "src": src,
        "zh": src if keep else "",
        "note": "人名/机构行，保留原文" if keep else "",
        "keep": keep,
        "chars": len(src),
        "math": blk["math"],
    }


# --- term base ---------------------------------------------------------------
ABBR_PAT = re.compile(
    r"\b([A-Z][A-Za-z\-]*(?:(?:\s+(?:for|of|and|the|in|on|to|with|a|an)\s+|\s+)"
    r"[A-Z][A-Za-z\-]*){0,5})\s*\(([A-Z]{2,6})\)"
)
CJK = re.compile(r"[\u4e00-\u9fff]")
# 功能词与句子碎片：出现在任何一端就不当术语
BAD_EDGE = STOP | {
    "if", "so", "please", "you", "your", "should", "shall", "must", "use", "used", "using",
    "there", "then", "than", "thus", "also", "may", "might", "will", "would", "could",
    "one", "two", "three", "first", "second", "next", "following", "given", "however",
    "therefore", "because", "when", "where", "how", "what", "why", "whether", "either",
    "example", "provide", "provided", "description", "per", "based", "shown", "shows",
}


def ngrams(text: str, n: int) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{1,}", text)
    out = []
    for i in range(len(words) - n + 1):
        gram = words[i : i + n]
        if gram[0].lower() in BAD_EDGE or gram[-1].lower() in BAD_EDGE:
            continue
        if any(w.lower() in {"please", "should", "shall", "must", "you", "your"} for w in gram):
            continue
        out.append(" ".join(gram))
    return out


TERM_STOPWORDS = set("""a an the of in on at to for from by with without into than that this these those
we our us they their it its is are was were be been being can could may might should would will do does
did done have has had not no also such as and or but if while using used use uses reduce reduces reduced
require requires required show shows showed propose proposes proposed perform performs performed based
model models method methods result results table figure section we""".split())


def term_candidates(segments: list[dict], limit: int = 40) -> list[dict]:
    text = " ".join(s["src"] for s in segments)
    acr: dict[str, str] = {}
    for m in ABBR_PAT.finditer(text):
        acr.setdefault(m.group(2), m.group(1).strip())
    seg_count: Counter = Counter()
    pages_of: dict[str, set] = {}
    early = " ".join(s["src"] for s in segments[:3])  # 标题/摘要/引言：领域词多在此出现
    for n in (2, 3):
        for i, s in enumerate(segments):
            for gram in set(ngrams(s["src"], n)):
                seg_count[gram] += 1
                pages_of.setdefault(gram, set()).add(s["page"])
    rows = []
    for abbr, full in sorted(acr.items()):
        rows.append({"term": abbr, "full": full, "count": len(re.findall(rf"\b{re.escape(abbr)}\b", text)),
                     "kind": "abbreviation", "zh": "", "locked": False})
    seen = {r["term"].lower() for r in rows}
    # 短文档（≤20 段）里 3 次共现几乎不可能，阈值随段数放宽，否则术语表会是空的
    min_count = 3 if len(segments) >= 20 else (2 if len(segments) >= 6 else 1)
    scored = []
    for term, c in seg_count.items():
        low = term.lower()
        if c < min_count or low in seen or any(ch.isdigit() for ch in term):
            continue
        words = low.split()
        if words[0] in TERM_STOPWORDS or words[-1] in TERM_STOPWORDS:
            continue  # "reduces annotation" / "model does" 是句子片段，不是术语
        if len(words) == 1 and len(low) < 4:
            continue
        pages = pages_of.get(term, set())
        # 只出现在首页的人名/机构行不当术语
        if pages == {1} and term[0].isupper():
            continue
        boost = 2.0 if term in early else 1.0
        scored.append((c * boost, c, term))
    scored.sort(key=lambda t: -t[0])
    for _s, c, term in scored:
        if term.lower() in seen:
            continue
        seen.add(term.lower())
        rows.append({"term": term, "full": "", "count": c, "kind": "phrase", "zh": "", "locked": False})
        if len(rows) >= limit:
            break
    return rows


def write_segments(out_dir: Path, segments: list[dict], terms: list[dict], parsed: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": parsed.get("source", {}),
        "title": parsed.get("title"),
        "segments": segments,
        "stats": {
            "segments": len(segments),
            "chars": sum(s["chars"] for s in segments),
            "pages": parsed.get("source", {}).get("pages"),
            "translated": 0,
        },
    }
    (out_dir / "segments.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["term,count,kind,full,zh,locked"]
    for t in terms:
        full = (t["full"] or "").replace(",", " ")
        lines.append(f'{t["term"]},{t["count"]},{t["kind"]},{full},,false')
    (out_dir / "glossary.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
