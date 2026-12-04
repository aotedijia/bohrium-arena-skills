"""Page layout analysis: furniture removal, reading order, line grouping.

Pure geometry over PyMuPDF text blocks; no model calls, no network.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median


@dataclass
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    def as_list(self) -> list[float]:
        return [round(self.x0, 2), round(self.y0, 2), round(self.x1, 2), round(self.y1, 2)]


@dataclass
class Line:
    rect: Rect
    text: str
    size: float
    bold: bool
    font: str
    spans: list[dict] = field(default_factory=list)


@dataclass
class Block:
    rect: Rect
    kind: str                      # text | image | drawing
    lines: list[Line] = field(default_factory=list)
    column: int = 0
    order: int = 0
    furniture: bool = False
    page: int = 0
    ocr: bool = False

    @property
    def text(self) -> str:
        grid = render_grid(self.lines)
        if grid:
            return grid
        return join_lines([ln.text for ln in self.lines])

    @property
    def size(self) -> float:
        sizes = [ln.size for ln in self.lines if ln.text.strip()]
        return median(sizes) if sizes else 0.0

    @property
    def bold(self) -> bool:
        return bool(self.lines) and sum(ln.bold for ln in self.lines) * 2 > len(self.lines)


HYPHEN_END = re.compile(r"[A-Za-z]-$")
CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def render_grid(lines: list["Line"]) -> str | None:
    """Rebuild a cell grid from lines that sit in rows and columns.

    Borderless tables arrive as many short lines (one per cell). Joining them
    loses the row/column relation; grouping by y and ordering by x restores it.
    Returns None when the lines read as prose.
    """
    if len(lines) < 4:
        return None
    short = sum(1 for ln in lines if len(ln.text.split()) <= 4)
    digit = sum(1 for ln in lines if any(ch.isdigit() for ch in ln.text))
    if short < len(lines) * 0.7 or digit < len(lines) * 0.3:
        return None

    rows: list[list[Line]] = []
    for ln in sorted(lines, key=lambda l: (l.rect.cy, l.rect.x0)):
        if rows and abs(rows[-1][0].rect.cy - ln.rect.cy) <= max(2.0, ln.rect.h * 0.45):
            rows[-1].append(ln)
        else:
            rows.append([ln])
    if len(rows) < 3 or sum(1 for r in rows if len(r) >= 2) < 2:
        return None
    out = []
    for row in rows:
        cells = [c.text.strip() for c in sorted(row, key=lambda l: l.rect.x0) if c.text.strip()]
        if cells:
            out.append("  ".join(cells))
    return "\n".join(out) if len(out) >= 3 else None


def is_tabular(b: "Block") -> bool:
    """Deprecated shim kept for callers that only need the boolean decision."""
    return render_grid(b.lines) is not None


def join_lines(lines: list[str]) -> str:
    """Join physical lines into a logical paragraph.

    Dehyphenates Latin line breaks, joins CJK without a space, keeps a single
    space for other scripts.
    """
    out = ""
    for raw in lines:
        ln = raw.strip()
        if not ln:
            continue
        if not out:
            out = ln
            continue
        if HYPHEN_END.search(out) and ln[:1].islower():
            out = out[:-1] + ln
        elif CJK.match(out[-1:]) and CJK.match(ln[:1]):
            out += ln
        else:
            out += " " + ln
    return re.sub(r"\s{2,}", " ", out).strip()


def page_furniture(blocks: list[Block], page_h: float) -> list[Block]:
    """Mark running headers/footers: page numbers and margin-band short lines."""
    out = []
    for b in blocks:
        if b.kind != "text":
            out.append(b)
            continue
        txt = b.text.strip()
        in_band = b.rect.y1 < page_h * 0.08 or b.rect.y0 > page_h * 0.9
        numeric = bool(re.fullmatch(r"[-–—\s]*\d{1,4}[-–—\s]*", txt))
        if in_band and (numeric or len(txt) <= 90):
            b.furniture = True
        out.append(b)
    return out


def merge_running_furniture(pages: list[list[Block]], page_h: float) -> None:
    """Second pass: text repeating in the same margin band on >=30% of pages."""
    from collections import Counter

    counts: Counter[str] = Counter()
    for blocks in pages:
        seen = set()
        for b in blocks:
            if b.kind != "text" or not b.furniture:
                continue
            key = re.sub(r"\d+", "#", b.text.strip().lower())
            if key and key not in seen:
                seen.add(key)
                counts[key] += 1
    need = max(2, int(len(pages) * 0.3))
    for blocks in pages:
        for b in blocks:
            if b.kind != "text" or b.furniture:
                continue
            key = re.sub(r"\d+", "#", b.text.strip().lower())
            in_band = b.rect.y1 < page_h * 0.08 or b.rect.y0 > page_h * 0.9
            if in_band and counts.get(key, 0) >= need:
                b.furniture = True


def _split_groups(items: list[Block], key, gap: float) -> list[list[Block]]:
    """Split sorted blocks wherever the 1-D gap exceeds ``gap``."""
    groups: list[list[Block]] = []
    cur: list[Block] = []
    prev_end = None
    for it in sorted(items, key=key):
        start = key(it)[0]
        if cur and prev_end is not None and start - prev_end > gap:
            groups.append(cur)
            cur = []
        cur.append(it)
        prev_end = max(prev_end or 0.0, key(it)[1])
    if cur:
        groups.append(cur)
    return groups


def _xy_cut(blocks: list[Block], body: Rect, depth: int = 0) -> list[Block]:
    """Recursive XY-cut: full-width elements cut horizontally, gutters vertically."""
    if len(blocks) <= 1 or depth > 12:
        return sorted(blocks, key=lambda b: (round(b.rect.y0, 1), b.rect.x0))

    body_w = body.w
    line_h = median([ln.rect.h for b in blocks for ln in b.lines] or [10.0])

    h_groups = _split_groups(blocks, lambda b: (b.rect.y0, b.rect.y1), max(6.0, line_h * 0.85))
    if len(h_groups) > 1:
        return [b for g in h_groups for b in _xy_cut(g, body, depth + 1)]

    v_groups = _split_groups(blocks, lambda b: (b.rect.x0, b.rect.x1), max(12.0, body_w * 0.018))
    if len(v_groups) > 1 and all(_width(g) > body_w * 0.12 for g in v_groups):
        return [b for g in v_groups for b in _xy_cut(g, body, depth + 1)]
    return sorted(blocks, key=lambda b: (round(b.rect.y0, 1), b.rect.x0))


def _width(group: list[Block]) -> float:
    return max(b.rect.x1 for b in group) - min(b.rect.x0 for b in group)


def detect_columns(blocks: list[Block], page_w: float) -> list[tuple[float, float]]:
    """Infer column bands from long body-text blocks.

    Two-column papers give two x-ranges; single-column papers give none (or one),
    in which case the caller falls back to top-to-bottom order.
    """
    cands = [
        b for b in blocks
        if b.kind == "text" and not b.furniture and len(b.lines) >= 3
        and 0.22 * page_w <= b.rect.w <= 0.62 * page_w
    ]
    if len(cands) < 4:
        return []
    xs = sorted(b.rect.x0 for b in cands)
    tol = max(12.0, page_w * 0.05)
    groups: list[list[Block]] = [[cands[0]]]
    for b in cands[1:]:
        if b.rect.x0 - groups[-1][-1].rect.x0 <= tol:
            groups[-1].append(b)
        else:
            groups.append([b])
    bands = [(min(b.rect.x0 for b in g), max(b.rect.x1 for b in g)) for g in groups if len(g) >= 2]
    if len(bands) < 2:
        return []
    return sorted(bands)


def _band_of(b: Block, bands: list[tuple[float, float]]) -> int:
    best, best_ov = 0, -1.0
    for i, (x0, x1) in enumerate(bands):
        ov = min(b.rect.x1, x1) - max(b.rect.x0, x0)
        if ov > best_ov:
            best, best_ov = i, ov
    return best


def order_page(blocks: list[Block], page_w: float, page_h: float) -> list[Block]:
    """Column-major reading order with full-width elements as separators.

    Full-width figures/captions split the page into horizontal segments; text
    inside a segment is read column by column, top to bottom. Falls back to
    XY-cut order when no stable column structure is found.
    """
    body_blocks = [b for b in blocks if not b.furniture]
    if not body_blocks:
        return []

    bands = detect_columns(body_blocks, page_w)
    sep_w = page_w * 0.72

    def is_separator(b: Block) -> bool:
        return b.rect.w >= sep_w and b.rect.h <= page_h * 0.45

    ordered: list[Block] = []
    segment: list[Block] = []

    def flush() -> None:
        if not segment:
            return
        if bands:
            by_col: dict[int, list[Block]] = {}
            for b in segment:
                by_col.setdefault(_band_of(b, bands), []).append(b)
            for col in sorted(by_col):
                ordered.extend(sorted(by_col[col], key=lambda x: (round(x.rect.y0, 1), x.rect.x0)))
        else:
            ordered.extend(sorted(segment, key=lambda x: (round(x.rect.y0, 1), x.rect.x0)))
        segment.clear()

    for b in sorted(body_blocks, key=lambda x: (round(x.rect.y0, 1), x.rect.x0)):
        if is_separator(b):
            flush()
            ordered.append(b)
        else:
            segment.append(b)
    flush()

    if not bands:
        ordered = _xy_cut(body_blocks, _body_rect(body_blocks))

    for i, b in enumerate(ordered):
        b.order = i
        b.column = _band_of(b, bands) if bands else 0
    return ordered


def _body_rect(blocks: list[Block]) -> Rect:
    return Rect(
        min(b.rect.x0 for b in blocks),
        min(b.rect.y0 for b in blocks),
        max(b.rect.x1 for b in blocks),
        max(b.rect.y1 for b in blocks),
    )


def body_metrics(blocks: list[Block]) -> tuple[float, float]:
    """Return (body font size, median line height) from text blocks."""
    sizes: list[float] = []
    heights: list[float] = []
    for b in blocks:
        for ln in b.lines:
            n = len(ln.text.strip())
            if n:
                sizes.extend([ln.size] * n)
                heights.append(ln.rect.h)
    return (median(sizes) if sizes else 10.0, median(heights) if heights else 12.0)
