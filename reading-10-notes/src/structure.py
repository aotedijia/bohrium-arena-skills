"""Document structure: headings, section tree, captions, references.

Everything here is rule-based and reversible: each decision keeps the page and
bbox that produced it, so a reviewer can check the claim against the PDF.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from layout import Block

NUMBERED = re.compile(r"^(\d+)((?:\.\d+)*)\.?\s+\S")
ROMAN = re.compile(r"^([IVXLC]{2,})\.?\s+\S")
LETTER = re.compile(r"^([A-Z])\.\s+\S")
ZH_CHAPTER = re.compile(r"^第[一二三四五六七八九十百零\d]+[章节部分](?:\s*\S.*)?$")
ZH_NUM_L1 = re.compile(r"^[一二三四五六七八九十]+[、.．]\s*\S")
ZH_NUM_L2 = re.compile(r"^(?:（[一二三四五六七八九十]+）|\([一二三四五六七八九十]+\))\s*\S")
ZH_NUM_ARABIC = re.compile(r"^(\d+)[、]\s*\S")
INLINE_ABSTRACT = re.compile(r"^(?:abstract|summary|摘要)\s*[:：—–\-]", re.I)
# arXiv / journal stamps printed sideways in the margin, not section headings.
STAMP = re.compile(r"^(arXiv:\d{4}\.\d{4,5}|bioRxiv|medRxiv|doi:|https?://)", re.I)
CAPTION_EN = re.compile(r"^(Fig(?:ure)?\.?|FIGURE|TABLE|Table|Extended Data Fig(?:ure)?\.?)\s*([0-9]+[a-zA-Z]?|[IVXLC]+)\b")
CAPTION_ZH = re.compile(r"^(图|表)\s*([0-9]+(?:[-.][0-9]+)?)")
KNOWN_HEADS = {
    "abstract", "introduction", "related work", "background", "method", "methods",
    "approach", "experiments", "results", "discussion", "conclusion", "conclusions",
    "references", "acknowledgements", "acknowledgments", "appendix", "supplementary",
    "limitations", "摘要", "引言", "前言", "相关工作", "方法", "实验", "结果",
    "讨论", "结论", "参考文献", "致谢", "附录",
}
REF_HEAD = {"references", "reference", "bibliography", "参考文献", "引用文献"}


@dataclass
class Section:
    id: str
    level: int
    title: str
    page: int
    bbox: list[float]
    block_ids: list[int] = field(default_factory=list)
    children: list["Section"] = field(default_factory=list)


def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def _looks_rotated(b: Block) -> bool:
    """Vertical margin stamps: tall narrow blocks with multi-line content."""
    r = b.rect
    return r.h > 3 * max(1.0, r.w) and len(b.lines) > 1


def heading_level(b: Block, body_size: float) -> int:
    """Return 0 when the block is body text, otherwise a 1-based heading level."""
    if b.kind != "text" or b.furniture:
        return 0
    txt = _clean(b.text)
    if not txt or len(txt) > 140 or len(b.lines) > 2:
        return 0
    if STAMP.match(txt) or _looks_rotated(b):
        return 0
    size = b.size
    m = NUMBERED.match(txt)
    bigger = size >= body_size * 1.08
    if m:
        depth = 1 + m.group(2).count(".")
        if bigger or b.bold:
            return min(depth, 4)
        return 0
    if not txt.endswith((".", "。", "；", ";")):
        if ZH_CHAPTER.match(txt) and (bigger or b.bold or len(txt) <= 32):
            return 1
        if ZH_NUM_L1.match(txt) and (bigger or b.bold or len(txt) <= 32):
            return 1
        if ZH_NUM_L2.match(txt) and (bigger or b.bold or len(txt) <= 32):
            return 2
        if ZH_NUM_ARABIC.match(txt) and (bigger or b.bold or len(txt) <= 32):
            return 1 if bigger else 2
    if ROMAN.match(txt) and (bigger or b.bold):
        return 1
    low = txt.lower().rstrip(":")
    if low in KNOWN_HEADS and (bigger or b.bold or len(txt) <= 24):
        return 1
    if LETTER.match(txt) and b.bold and len(txt) < 80:
        return 2
    if bigger and b.bold and not txt.endswith("."):
        return 1 if size >= body_size * 1.25 else 2
    if bigger and not txt.endswith(".") and len(txt) < 60:
        return 1 if size >= body_size * 1.3 else 2
    return 0


def build_sections(
    ordered_blocks: list[tuple[int, Block]],
    body_size: float,
    skip_ids: set[int] | None = None,
) -> list[Section]:
    """Build a flat section list; ``ordered_blocks`` is (global_id, block)."""
    skip_ids = skip_ids or set()
    sections: list[Section] = []
    current: Section | None = None
    for gid, b in ordered_blocks:
        if gid in skip_ids:
            continue
        lvl = heading_level(b, body_size)
        if lvl:
            sec = Section(
                id=f"s{len(sections) + 1}",
                level=lvl,
                title=_clean(b.text),
                page=b.page if hasattr(b, "page") else 0,
                bbox=b.rect.as_list(),
            )
            sections.append(sec)
            current = sec
        elif current is not None:
            current.block_ids.append(gid)
        else:
            txt = _clean(b.text)
            if txt:
                title = "Abstract" if INLINE_ABSTRACT.match(txt) else "Front Matter / Abstract"
                sec = Section(
                    id=f"s{len(sections) + 1}",
                    level=1,
                    title=title,
                    page=b.page if hasattr(b, "page") else 0,
                    bbox=b.rect.as_list(),
                    block_ids=[gid],
                )
                sections.append(sec)
                current = sec
    return sections


def section_tree(sections: list[Section]) -> list[dict]:
    """Nest sections by level using a stack; returns JSON-ready dicts."""
    roots: list[Section] = []
    stack: list[Section] = []
    for sec in sections:
        while stack and stack[-1].level >= sec.level:
            stack.pop()
        if stack:
            stack[-1].children.append(sec)
        else:
            roots.append(sec)
        stack.append(sec)

    def dump(s: Section) -> dict:
        return {
            "id": s.id,
            "level": s.level,
            "title": s.title,
            "page": s.page,
            "bbox": s.bbox,
            "blocks": s.block_ids,
            "children": [dump(c) for c in s.children],
        }

    return [dump(r) for r in roots]


def caption_of(text: str) -> dict | None:
    t = _clean(text)
    m = CAPTION_EN.match(t)
    if m:
        kind = "table" if m.group(1).lower().startswith("table") else "figure"
        return {"kind": kind, "label": m.group(1), "number": m.group(2), "text": t[:400]}
    m = CAPTION_ZH.match(t)
    if m:
        kind = "table" if m.group(1) == "表" else "figure"
        return {"kind": kind, "label": m.group(1), "number": m.group(2), "text": t[:400]}
    return None


def link_captions(page_blocks: list[Block], captions: list[dict]) -> None:
    """Attach each caption to the nearest image block on the same page."""
    images = [b for b in page_blocks if b.kind == "image"]
    for cap in captions:
        cb = cap["_rect"]
        best, best_d = None, 1e9
        for img in images:
            overlap = min(cb.x1, img.rect.x1) - max(cb.x0, img.rect.x0)
            if overlap <= 0:
                continue
            gap = min(abs(cb.y0 - img.rect.y1), abs(img.rect.y0 - cb.y1))
            if gap < best_d:
                best, best_d = img, gap
        if best is not None and best_d < 120:
            cap["linked_bbox"] = best.rect.as_list()
            cap["link_distance"] = round(best_d, 1)


def split_references(blocks: list[tuple[int, Block]]) -> list[dict]:
    """Split a reference list into entries; keeps page and bbox per entry."""
    entries: list[dict] = []
    buf: list[str] = []
    first: Block | None = None
    for gid, b in blocks:
        txt = _clean(b.text)
        starts = bool(re.match(r"^(\[\d+\]|\d{1,3}\.\s|[A-Z][a-z]+,\s[A-Z]\.)", txt))
        if starts and buf:
            entries.append({"text": " ".join(buf), "page": first.page, "bbox": first.rect.as_list()})
            buf, first = [], b
        elif not buf:
            first = b
        buf.append(txt)
    if buf and first is not None:
        entries.append({"text": " ".join(buf), "page": first.page, "bbox": first.rect.as_list()})
    return entries
