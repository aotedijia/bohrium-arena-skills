"""PDF extraction layer: geometry-preserving text blocks, images and tables.

Uses PyMuPDF when available. Falls back to ``pdftotext -bbox-layout`` for pages
where PyMuPDF is missing, and reports the reduction honestly instead of
pretending the layout was recovered.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from layout import (  # noqa: E402
    Block,
    Line,
    Rect,
    body_metrics,
    merge_running_furniture,
    order_page,
    page_furniture,
)
from util import norm_text  # noqa: E402

BOLD_FLAG = 16
SUPER_FLAG = 1
ITALIC_FLAG = 2
PANEL_TITLE = __import__("re").compile(r"^\((?:[a-zA-Z]|[ivx]+)\)\s+\S")


def _require_pymupdf():
    if os.environ.get("PDFPARSE_NO_PYMUPDF"):
        return None
    try:
        import pymupdf  # type: ignore
    except ImportError:  # pragma: no cover
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError:
            return None
    return pymupdf


def _spans_of(line: dict) -> list[dict]:
    out = []
    for s in line.get("spans", []):
        txt = s.get("text", "")
        if not txt:
            continue
        flags = int(s.get("flags", 0))
        out.append(
            {
                "text": txt,
                "bbox": [round(v, 2) for v in s["bbox"]],
                "size": round(float(s.get("size", 0)), 2),
                "font": s.get("font", ""),
                "bold": bool(flags & BOLD_FLAG),
                "italic": bool(flags & ITALIC_FLAG),
                "superscript": bool(flags & SUPER_FLAG),
                "color": s.get("color", 0),
            }
        )
    return out


def _line_from_dict(line: dict) -> Line | None:
    spans = _spans_of(line)
    text = "".join(s["text"] for s in spans)
    if not text.strip():
        return None
    sizes = [s["size"] for s in spans if s["text"].strip()]
    bold = sum(len(s["text"]) for s in spans if s["bold"]) * 2 > max(1, len(text))
    bbox = line["bbox"]
    return Line(
        rect=Rect(*bbox),
        text=text,
        size=max(sizes) if sizes else 0.0,
        bold=bold,
        font=spans[0]["font"] if spans else "",
        spans=spans,
    )


def _tesseract_lang(tess_bin: str) -> str:
    """Return 'eng+chi_sim' when chi_sim is installed, otherwise 'eng'."""
    try:
        res = subprocess.run(
            [tess_bin, "--list-langs"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        langs = {ln.strip() for ln in (res.stdout + "\n" + res.stderr).splitlines() if ln.strip()}
        if "chi_sim" in langs and "eng" in langs:
            return "eng+chi_sim"
        if "chi_sim" in langs:
            return "chi_sim"
    except Exception:
        pass
    return "eng"


def _ocr_page(page, page_no: int, tess_bin: str, lang: str) -> list[Block]:
    """Render a scanned page via PyMuPDF and recover paragraph blocks via tesseract."""
    import re

    with tempfile.TemporaryDirectory() as td:
        img_path = Path(td) / f"page_{page_no}.png"
        try:
            pix = page.get_pixmap(dpi=200)
            pix.save(str(img_path))
            res = subprocess.run(
                [tess_bin, str(img_path), "stdout", "-l", lang, "--psm", "3"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            if res.returncode != 0:
                return []
            raw_text = (res.stdout or "").strip()
        except Exception:
            return []
    if not raw_text:
        return []
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\r?\n\s*\r?\n", raw_text) if p.strip()]
    if not paras:
        return []
    pw = float(page.rect.width or 612.0)
    ph = float(page.rect.height or 792.0)
    margin_x = min(36.0, pw * 0.06)
    usable_h = max(40.0, ph - 72.0)
    step = usable_h / max(1, len(paras))
    out: list[Block] = []
    for idx, para in enumerate(paras):
        y0 = 36.0 + idx * step
        y1 = min(ph - 24.0, y0 + max(12.0, step * 0.85))
        rect = Rect(margin_x, y0, max(margin_x + 20.0, pw - margin_x), y1)
        ln = Line(rect=rect, text=para, size=10.0, bold=False, font="ocr")
        out.append(Block(rect=rect, kind="text", lines=[ln], page=page_no, ocr=True))
    return out


def load_pages(pdf_path: str | os.PathLike) -> tuple[list[list[Block]], dict]:
    """Return per-page blocks plus a bookkeeping dict."""
    pymupdf = _require_pymupdf()
    meta: dict = {"engine": "pymupdf", "pages": 0, "scanned_pages": [], "ocr_pages": [], "warnings": []}
    if pymupdf is None:
        meta["engine"] = "pdftotext"
        meta["warnings"].append("pymupdf 不可用，退回 pdftotext -bbox-layout，几何精度下降")
        return _load_with_pdftotext(pdf_path, meta)

    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception as exc:  # corrupt / not a PDF / unsupported
        meta["error"] = "unreadable"
        meta["warnings"].append(f"无法打开 PDF：{type(exc).__name__}: {exc}")
        return [], meta
    if getattr(doc, "needs_pass", False):
        meta["error"] = "encrypted"
        meta["warnings"].append("PDF 有打开口令，未做破解，按无法读取处理")
        doc.close()
        return [], meta
    meta["pages"] = doc.page_count
    meta["pdf_metadata"] = {k: v for k, v in (doc.metadata or {}).items() if v}
    pages: list[list[Block]] = []
    page_sizes: list[tuple[float, float]] = []
    raw_chars: list[int] = []
    tess_bin = shutil.which("tesseract")
    tess_lang = _tesseract_lang(tess_bin) if tess_bin else "eng"
    for pno in range(doc.page_count):
        try:
            page = doc[pno]
            page_sizes.append((page.rect.width, page.rect.height))
            raw_chars.append(len("".join(page.get_text("text").split())))
            raw = page.get_text("dict")
            blocks: list[Block] = []
            for b in raw.get("blocks", []):
                rect = Rect(*b["bbox"])
                if b.get("type") == 1:
                    blocks.append(Block(rect=rect, kind="image", page=pno + 1))
                    continue
                lines = [ln for ln in (_line_from_dict(l) for l in b.get("lines", [])) if ln]
                if lines and norm_text("".join(ln.text for ln in lines)).strip():
                    blocks.append(Block(rect=rect, kind="text", lines=lines, page=pno + 1))
            page_h = page.rect.height
            blocks = page_furniture(blocks, page_h)
            mark_figure_labels(page, blocks)
            if not any(b.kind == "text" for b in blocks) and page.get_images(full=True):
                ocr_blocks = _ocr_page(page, pno + 1, tess_bin, tess_lang) if tess_bin else []
                if ocr_blocks:
                    blocks.extend(ocr_blocks)
                    raw_chars[-1] = sum(len("".join(ob.text.split())) for ob in ocr_blocks)
                    meta["ocr_pages"].append(pno + 1)
                    meta["warnings"].append(f"第 {pno + 1} 页无文字层，已通过 tesseract({tess_lang}) 经 OCR 识别，需人工复核数值与公式")
                else:
                    meta["scanned_pages"].append(pno + 1)
            pages.append(blocks)
        except Exception as exc:  # one damaged page must not abort the document
            meta["warnings"].append(f"第 {pno + 1} 页解析失败：{type(exc).__name__}")
            page_sizes.append(page_sizes[-1] if page_sizes else (612.0, 792.0))
            raw_chars.append(0)
            pages.append([])
    doc.close()

    meta["page_sizes"] = page_sizes
    meta["raw_chars"] = raw_chars
    merge_running_furniture(pages, median_h(page_sizes))
    return pages, meta


def median_h(page_sizes: list[tuple[float, float]]) -> float:
    from statistics import median

    return median([h for _, h in page_sizes]) if page_sizes else 792.0


def mark_figure_labels(page, blocks: list[Block]) -> None:
    """Reclassify short text that sits on top of figure geometry as ``label``.

    A diagram label is a short string whose area is largely covered by drawing
    rects or images. Body text, captions and headings are never covered, so the
    test is local and does not depend on guessing a figure bounding box.
    """
    rects: list[Rect] = []
    try:
        for d in page.get_drawings():
            r = d.get("rect")
            if r is not None and r.width * r.height > 20:
                rects.append(Rect(r.x0, r.y0, r.x1, r.y1))
    except Exception:
        pass
    rects.extend(b.rect for b in blocks if b.kind == "image")
    if not rects:
        return

    captions = [b for b in blocks if b.kind == "text" and _is_caption(b.text)]
    for b in blocks:
        if b.kind != "text" or b.furniture or len(b.text) > 200:
            continue
        if _is_caption(b.text):
            continue
        if any(_distance(b.rect, c.rect) < 14 and _overlap_x(b.rect, c.rect) for c in captions):
            continue
        if PANEL_TITLE.match(b.text.strip()) and not _looks_like_heading(b):
            b.kind = "label"
            continue
        if _covered_ratio(b.rect, rects) > 0.45 and not _looks_like_heading(b):
            b.kind = "label"

    # Propagate: a short string surrounded by labels is a label too (diagram text).
    for _ in range(3):
        added = False
        for b in blocks:
            if b.kind != "text" or b.furniture or len(b.text) > 120:
                continue
            neighbours = [
                o for o in blocks
                if o is not b and o.kind == "label" and _overlap_x(o.rect, b.rect)
                and abs(o.rect.cy - b.rect.cy) < 55
            ]
            if len(neighbours) >= 2:
                b.kind = "label"
                added = True
        if not added:
            break

    # Diagram areas that are mostly lines: containment in a dense vector cluster.
    dense = [c for c in _merge_rects(rects, 12.0) if _count_inside(c, rects) >= 8]
    for b in blocks:
        if b.kind != "text" or b.furniture or len(b.text) > 160:
            continue
        if _is_caption(b.text) or _looks_like_heading(b):
            continue
        if any(_distance(b.rect, c.rect) < 12 for c in captions):
            continue
        for c in dense:
            if _inside_ratio(b.rect, c) > 0.98:
                b.kind = "label"
                break

    # Small type next to a figure caption is usually diagram annotation.
    body = _body_size(blocks)
    fig_caps = [b for b in blocks if b.kind == "text" and b.text.strip().lower().startswith(("figure", "fig.", "图"))]
    if body and fig_caps:
        for b in blocks:
            if b.kind != "text" or b.furniture or len(b.text) > 120:
                continue
            if b.size > body * 0.85 or _is_caption(b.text):
                continue
            tokens = b.text.split()
            digits = any(ch.isdigit() for ch in b.text)
            # Table rows carry numbers and several columns; axis ticks and panel
            # labels are short and numeric-free, or a run of bare numbers.
            if _axis_like(tokens) or len(tokens) <= 1 or (not digits and len(tokens) <= 6):
                if any(_distance(b.rect, c.rect) < 420 for c in fig_caps):
                    b.kind = "label"


def _axis_like(tokens: list[str]) -> bool:
    run = 0
    for t in tokens:
        if __import__("re").match(r"^[<>≤≥]?[-−]?\d", t):
            run += 1
        else:
            break
    return run >= 3


def _body_size(blocks: list[Block]) -> float:
    """Char-weighted median span size: body text dominates labels by volume."""
    from statistics import median

    sizes: list[float] = []
    for b in blocks:
        if b.kind != "text":
            continue
        for ln in b.lines:
            n = len(ln.text.strip())
            if n:
                sizes.extend([ln.size] * n)
    return median(sizes) if sizes else 0.0


def _is_caption(text: str) -> bool:
    t = text.strip().lower()
    return t.startswith(("figure", "fig.", "fig ", "table", "表", "图")) and len(t) < 400


def _looks_like_heading(b: Block) -> bool:
    """Centred short bold line such as 'Abstract' is a heading even if boxed in."""
    if not b.lines or not b.bold:
        return False
    txt = b.text.strip()
    return len(txt) <= 40 and not any(ch in txt for ch in ":=→←↑↓")


def _covered_ratio(inner: Rect, rects: list[Rect]) -> float:
    """Fraction of sample points inside ``inner`` that fall in any rect."""
    if inner.w <= 0 or inner.h <= 0:
        return 0.0
    hits = total = 0
    for i in range(6):
        for j in range(3):
            x = inner.x0 + inner.w * (i + 0.5) / 6
            y = inner.y0 + inner.h * (j + 0.5) / 3
            total += 1
            for r in rects:
                if r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1:
                    hits += 1
                    break
    return hits / total if total else 0.0


def _is_table_caption(text: str) -> bool:
    t = text.strip().lower()
    return t.startswith(("table", "表")) and len(t) < 400


def _merge_rects(rects: list[Rect], gap: float) -> list[Rect]:
    out: list[Rect] = []
    for r in sorted(rects, key=lambda r: (r.y0, r.x0)):
        merged = False
        for i, m in enumerate(out):
            if not (m.x1 + gap < r.x0 or r.x1 + gap < m.x0 or m.y1 + gap < r.y0 or r.y1 + gap < m.y0):
                out[i] = Rect(min(m.x0, r.x0), min(m.y0, r.y0), max(m.x1, r.x1), max(m.y1, r.y1))
                merged = True
                break
        if not merged:
            out.append(Rect(r.x0, r.y0, r.x1, r.y1))
    return out


def _inside_ratio(inner: Rect, outer: Rect) -> float:
    x0, y0 = max(inner.x0, outer.x0), max(inner.y0, outer.y0)
    x1, y1 = min(inner.x1, outer.x1), min(inner.y1, outer.y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return ((x1 - x0) * (y1 - y0)) / max(1e-6, inner.w * inner.h)


def _count_inside(zone: Rect, rects: list[Rect]) -> int:
    return sum(1 for r in rects if _inside_ratio(r, zone) > 0.5)


def _overlap_x(a: Rect, b: Rect) -> bool:
    return min(a.x1, b.x1) - max(a.x0, b.x0) > 0


def _distance(a: Rect, b: Rect) -> float:
    dx = max(0.0, max(a.x0, b.x0) - min(a.x1, b.x1))
    dy = max(0.0, max(a.y0, b.y0) - min(a.y1, b.y1))
    return (dx * dx + dy * dy) ** 0.5


def _load_with_pdftotext(pdf_path, meta: dict):
    """Fallback extractor using poppler's ``pdftotext -bbox-layout``.

    poppler on Windows opens files through the ANSI code page, so a non-ASCII
    path (a user directory with CJK characters) fails with "I/O Error". The PDF
    is copied into the temp directory and passed by a relative ASCII name.
    """
    import re
    import shutil

    pages: list[list[Block]] = []
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        local_pdf = work / "in.pdf"
        try:
            shutil.copyfile(pdf_path, local_pdf)
        except OSError as exc:
            meta["warnings"].append(f"pdftotext 回退失败：无法复制输入文件（{exc}）")
            return pages, meta
        out = work / "out.html"
        try:
            subprocess.run(
                ["pdftotext", "-bbox-layout", local_pdf.name, out.name],
                cwd=str(work), check=True, capture_output=True,
            )
        except Exception as exc:  # pragma: no cover
            meta["warnings"].append(f"pdftotext 失败: {exc}")
            return pages, meta
        html = out.read_text("utf-8", errors="replace")
    page_blocks = re.split(r"<page\b", html)
    page_sizes: list[tuple[float, float]] = []
    for chunk in page_blocks[1:]:
        lines: list[Line] = []
        size = re.search(r'width="([\d.]+)" height="([\d.]+)"', chunk)
        page_sizes.append((float(size.group(1)), float(size.group(2))) if size else (612.0, 792.0))
        for m in re.finditer(
            r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>',
            chunk,
            re.S,
        ):
            x0, y0, x1, y1 = (float(m.group(i)) for i in range(1, 5))
            txt = re.sub(r"<[^>]+>", "", m.group(5)).replace("&amp;", "&")
            if not txt.strip():
                continue
            ln = Line(rect=Rect(x0, y0, x1, y1), text=txt, size=y1 - y0, bold=False, font="")
            lines.append(ln)
        merged = _merge_lines_into_paragraphs(lines, page_sizes[-1][0])
        for b in merged:
            b.page = len(pages) + 1
        pages.append(merged)
    meta["page_sizes"] = page_sizes
    return pages, meta


def _merge_lines_into_paragraphs(lines: list[Line], page_w: float) -> list[Block]:
    """Group single lines into paragraph blocks for the pdftotext fallback.

    Without this every line is its own block, so column detection has nothing to
    cluster and the page falls back to a y-order that interleaves columns.
    """
    blocks: list[Block] = []
    for ln in sorted(lines, key=lambda l: (round(l.rect.y0, 1), l.rect.x0)):
        placed = False
        for b in reversed(blocks[-6:]):
            last = b.lines[-1]
            overlap = min(b.rect.x1, ln.rect.x1) - max(b.rect.x0, ln.rect.x0)
            width = max(1.0, min(b.rect.w, ln.rect.w))
            if overlap / width > 0.6 and 0 <= ln.rect.y0 - last.rect.y1 < max(4.0, ln.rect.h * 0.9):
                b.lines.append(ln)
                b.rect = Rect(
                    min(b.rect.x0, ln.rect.x0), min(b.rect.y0, ln.rect.y0),
                    max(b.rect.x1, ln.rect.x1), max(b.rect.y1, ln.rect.y1),
                )
                placed = True
                break
        if not placed:
            blocks.append(Block(rect=Rect(ln.rect.x0, ln.rect.y0, ln.rect.x1, ln.rect.y1), kind="text", lines=[ln]))
    return blocks


def order_document(pages: list[list[Block]], page_sizes: list[tuple[float, float]]):
    """Order blocks on every page; returns the same list with order/column set."""
    for blocks, (pw, ph) in zip(pages, page_sizes):
        order_page(blocks, pw, ph)
    return pages


def document_stats(pages: list[list[Block]]) -> dict:
    sizes, line_h = body_metrics([b for pg in pages for b in pg])
    text_blocks = [b for pg in pages for b in pg if b.kind == "text" and not b.furniture]
    chars = sum(len(b.text) for b in text_blocks)
    images = sum(1 for pg in pages for b in pg if b.kind == "image")
    return {
        "body_size": round(sizes, 2),
        "line_height": round(line_h, 2),
        "text_blocks": len(text_blocks),
        "chars": chars,
        "images": images,
        "pages": len(pages),
        "furniture_blocks": sum(1 for pg in pages for b in pg if b.furniture),
    }


def block_record(b: Block, page_no: int) -> dict:
    rec = {
        "page": page_no,
        "kind": b.kind,
        "bbox": b.rect.as_list(),
        "column": b.column,
        "order": b.order,
        "furniture": b.furniture,
    }
    if b.kind == "text":
        fonts = sorted({ln.font for ln in b.lines if ln.font})
        rec.update(
            {
                "text": norm_text(b.text),
                "size": round(b.size, 2),
                "bold": b.bold,
                "lines": len(b.lines),
                "font": fonts[0] if fonts else "",
                "math": has_math(b),
            }
        )
        if getattr(b, "ocr", False):
            rec["ocr"] = True
    return rec


MATH_FONTS = ("cmmi", "cmsy", "cmex", "symbol", "math", "stix", "mtmi", "mtsy")
MATH_CHARS = set("∫∑∏√∞≤≥≈≠±×÷∂∇αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ")


def has_math(b: Block) -> bool:
    """Heuristic: math font or a dense cluster of mathematical characters."""
    if any(f.lower().startswith(MATH_FONTS) for f in (ln.font for ln in b.lines)):
        return True
    txt = b.text
    if not txt:
        return False
    hits = sum(1 for ch in txt if ch in MATH_CHARS)
    return hits >= 3 and hits / max(1, len(txt)) > 0.04


__all__ = ["load_pages", "order_document", "document_stats", "block_record", "asdict"]
