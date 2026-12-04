"""End-to-end PDF parsing: layout -> structure -> tables/figures -> evidence.

Deterministic: the same PDF and flags give byte-identical JSON apart from the
run timestamp, which callers can suppress.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from extract import block_record, document_stats, load_pages, order_document  # noqa: E402
from layout import Block, Line, Rect  # noqa: E402
from structure import (  # noqa: E402
    build_sections,
    caption_of,
    link_captions,
    section_tree,
    split_references,
)
from tables import crop_region, extract_tables  # noqa: E402
from util import norm_text, sha1, write_json  # noqa: E402

CAPTION_MAX = 400


def parse(pdf_path: Path, out_dir: Path, *, render_figures: bool = True) -> dict:
    pages, meta = load_pages(pdf_path)
    page_sizes = meta.get("page_sizes") or [(612.0, 792.0)] * max(1, len(pages))
    order_document(pages, page_sizes)
    stats = document_stats(pages)

    # Global block ids follow reading order across pages.
    ordered: list[tuple[int, Block]] = []
    for blocks in pages:
        for b in blocks:
            if b.furniture or b.kind != "text":
                continue
            ordered.append((len(ordered) + 1, b))

    doc_title, front_ids = extract_front_matter(
        ordered, stats["body_size"], page_sizes[0][0], page_sizes[0][1]
    )
    sections = build_sections(ordered, stats["body_size"], skip_ids=front_ids)
    # Captions -------------------------------------------------------------
    captions: list[dict] = []
    for gid, b in ordered:
        cap = caption_of(b.text)
        if not cap or len(b.text) > CAPTION_MAX:
            continue
        cap.update({"page": b.page, "block_id": gid, "bbox": b.rect.as_list(), "_rect": b.rect})
        captions.append(cap)
    by_page: dict[int, list[Block]] = {}
    for pg in pages:
        if pg:
            by_page[pg[0].page] = pg
    for pno, caps in _group_by(captions, "page").items():
        link_captions(by_page.get(pno, []), caps)

    # Tables ---------------------------------------------------------------
    tables: list[dict] = []
    table_dir = out_dir / "tables"
    table_dir.mkdir(parents=True, exist_ok=True)
    pymupdf = _pymupdf()
    doc = _safe_open(pymupdf, pdf_path) if pymupdf else None
    if doc is not None:
        raw_tables: list[dict] = []
        for pno in range(min(doc.page_count, len(pages))):
            raw_tables.extend(extract_tables(doc[pno], pno + 1, table_dir))
        doc.close()
        tables = filter_tables(raw_tables, captions)
        _prune_tables(table_dir, tables)

    # Figures --------------------------------------------------------------
    figures: list[dict] = []
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    table_images: list[dict] = []
    if render_figures and pymupdf is not None:
        doc = _safe_open(pymupdf, pdf_path)
        if doc is None:
            render_figures = False
    if render_figures and doc is not None:
        for pno in range(min(doc.page_count, len(pages))):
            page = doc[pno]
            clusters = cluster_images(pages[pno], page.rect.width, page.rect.height)
            for cb in clusters:
                fid = f"f{len(figures) + 1}"
                png = fig_dir / f"{fid}-p{pno + 1}.png"
                if not crop_region(page, cb.as_list(), png):
                    continue
                cap = next(
                    (c for c in captions if c["page"] == pno + 1 and c.get("linked_bbox") == cb.as_list()),
                    None,
                )
                figures.append(
                    {
                        "id": fid,
                        "page": pno + 1,
                        "bbox": cb.as_list(),
                        "png": f"figures/{png.name}",
                        "caption": cap["text"] if cap else None,
                        "caption_block": cap["block_id"] if cap else None,
                    }
                )

        # Table captions with no recoverable grid: keep a rendered region so the
        # reviewer still gets the table, labelled as an image rather than a grid.
        anchored = {(t["page"], tuple(t.get("caption_bbox") or [])) for t in tables}
        for cap in captions:
            if cap["kind"] != "table":
                continue
            if (cap["page"], tuple(cap["bbox"])) in anchored:
                continue
            page = doc[cap["page"] - 1]
            x0, y0, x1, y1 = cap["bbox"]
            region = _table_region(page, pages[cap["page"] - 1], x0, y0, x1, y1)
            png = table_dir / f"table-p{cap['page']:02d}-{len(table_images) + 1}.png"
            if crop_region(page, region, png):
                table_images.append(
                    {
                        "id": f"ti{len(table_images) + 1}",
                        "page": cap["page"],
                        "bbox": [round(v, 2) for v in region],
                        "png": f"tables/{png.name}",
                        "caption": cap["text"],
                        "method": "image",
                        "note": "无框线表格：保留图像与题注，未还原单元格",
                    }
                )
        doc.close()

    # References -----------------------------------------------------------
    refs: list[dict] = []
    ref_heads = [s for s in sections if s.title.strip().lower().rstrip(":") in {"references", "bibliography", "参考文献"}]
    if ref_heads:
        head = ref_heads[-1]
        ref_blocks = [
            (gid, b)
            for gid, b in ordered
            if b.page > head.page or (b.page == head.page and b.rect.y0 > head.bbox[1])
        ]
        ref_blocks = [x for x in ref_blocks if x[0] not in {c["block_id"] for c in captions}]
        refs = split_references(ref_blocks[:400])

    # Assemble -------------------------------------------------------------
    id_of = {id(b): gid for gid, b in ordered}
    page_records = []
    for i, blocks in enumerate(pages):
        recs = []
        for b in blocks:
            if b.kind != "text":
                continue
            rec = block_record(b, i + 1)
            rec["id"] = id_of.get(id(b))
            recs.append(rec)
        page_records.append(
            {
                "page": i + 1,
                "width": round(page_sizes[i][0], 1),
                "height": round(page_sizes[i][1], 1),
                "blocks": recs,
            }
        )

    parsed = {
        "source": {
            "file": pdf_path.name,
            "sha256_16": _fingerprint(pdf_path),
            "pages": len(pages),
            "engine": meta.get("engine"),
            "error": meta.get("error"),
            "pdf_metadata": meta.get("pdf_metadata", {}),
        },
        "title": doc_title,
        "stats": stats,
        "scanned_pages": meta.get("scanned_pages", []),
        "ocr_pages": meta.get("ocr_pages", []),
        "warnings": meta.get("warnings", []),
        "pages": page_records,
        "sections": section_tree(sections),
        "captions": [{k: v for k, v in c.items() if not k.startswith("_")} for c in captions],
        "tables": tables,
        "table_images": table_images,
        "figures": figures,
        "references": refs,
    }
    parsed["checks"] = run_checks(pages, parsed, pdf_path, meta.get("raw_chars"))
    write_outputs(out_dir, parsed, ordered)
    return parsed


def parse_text_source(text: str, source_name: str, out_dir: Path) -> dict:
    """Parse plain text or Markdown into the same parsed.json bundle schema."""
    import hashlib

    raw_chunks = [c.strip() for c in re.split(r"\r?\n\s*\r?\n", text or "") if c.strip()]
    blocks: list[Block] = []
    doc_title = ""
    y = 36.0
    for idx, chunk in enumerate(raw_chunks):
        md_h = re.match(r"^(#{1,4})\s+(.+)$", chunk)
        if md_h:
            lvl = len(md_h.group(1))
            clean_txt = md_h.group(2).strip()
            if lvl == 1 and not doc_title and idx <= 2:
                doc_title = clean_txt
                continue
            size = {1: 16.0, 2: 14.0, 3: 12.0, 4: 11.0}.get(lvl, 11.0)
            bold = True
        else:
            clean_txt = re.sub(r"\s+", " ", chunk).strip()
            size = 10.0
            bold = False
        if not clean_txt:
            continue
        rect = Rect(36.0, y, 576.0, y + 14.0)
        ln = Line(rect=rect, text=clean_txt, size=size, bold=bold, font="text")
        blocks.append(Block(rect=rect, kind="text", lines=[ln], column=0, order=len(blocks), page=1))
        y += 20.0

    ordered: list[tuple[int, Block]] = [(i + 1, b) for i, b in enumerate(blocks)]
    pages = [blocks]
    body_size = 10.0
    front_ids: set[int] = set()
    if not doc_title and ordered:
        doc_title, front_ids = extract_front_matter(ordered, body_size, 612.0, max(792.0, y + 40.0))
    sections = build_sections(ordered, body_size, skip_ids=front_ids)
    captions: list[dict] = []
    for gid, b in ordered:
        cap = caption_of(b.text)
        if cap and len(b.text) <= CAPTION_MAX:
            cap.update({"page": 1, "block_id": gid, "bbox": b.rect.as_list()})
            captions.append(cap)

    id_of = {id(b): gid for gid, b in ordered}
    recs = []
    for b in blocks:
        rec = block_record(b, 1)
        rec["id"] = id_of.get(id(b))
        recs.append(rec)

    raw_chars = sum(len("".join(b.text.split())) for b in blocks)
    parsed = {
        "source": {
            "file": source_name,
            "sha256_16": hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16],
            "pages": 1,
            "engine": "text",
            "error": None,
            "pdf_metadata": {},
        },
        "title": doc_title or Path(source_name).stem,
        "stats": document_stats(pages),
        "scanned_pages": [],
        "ocr_pages": [],
        "warnings": ["输入为纯文本/Markdown，未经过 PDF 版面解析"],
        "pages": [{"page": 1, "width": 612.0, "height": round(max(792.0, y + 40.0), 1), "blocks": recs}],
        "sections": section_tree(sections),
        "captions": captions,
        "tables": [],
        "table_images": [],
        "figures": [],
        "references": [],
    }
    parsed["checks"] = run_checks(pages, parsed, Path(source_name), [raw_chars])
    write_outputs(out_dir, parsed, ordered)
    return parsed


def _table_region(page, blocks: list[Block], x0: float, y0: float, x1: float, y1: float) -> list[float]:
    """Crop around a table caption, choosing the side the table is actually on.

    Journals put the caption above the table (elsewhere below it); the numeric
    rows give the direction away.
    """
    above = [
        b for b in blocks
        if b.kind == "text" and b.rect.y1 <= y0 + 2 and y0 - b.rect.y1 < 320
        and min(x1, b.rect.x1) - max(x0, b.rect.x0) > 0.3 * (x1 - x0)
        and sum(1 for t in b.text.split() if any(ch.isdigit() for ch in t)) >= 2
    ]
    if above:
        top = min(b.rect.y0 for b in above) - 6
        return [max(0, x0 - 6), max(8, top), min(page.rect.x1, x1 + 6), min(page.rect.y1 - 16, y1 + 8)]
    bottom = min(page.rect.y1 - 24, y0 + 260)
    top = y0 - 8
    if bottom - top < 60:
        top = max(16, y0 - 260)
    return [max(0, x0 - 6), top, min(page.rect.x1, x1 + 6), bottom]


def _group_by(items, key):
    out: dict = {}
    for it in items:
        out.setdefault(it[key], []).append(it)
    return out


ABSTRACT_HEADS = {"abstract", "摘要", "summary"}


def extract_front_matter(
    ordered: list[tuple[int, Block]], body_size: float, page_w: float, page_h: float = 792.0
) -> tuple[str, set[int]]:
    """Split the title block from authors/affiliations on page 1.

    Supports both centered titles (arXiv/ACM/IEEE) and left-aligned journal
    titles (Nature/Science/Elsevier/PNAS). Returns the merged document title
    and the ids that must not become sections.
    """
    page1 = [(gid, b) for gid, b in ordered if b.page == 1]
    if not page1:
        return "", set()

    cut_y = min(
        (
            b.rect.y0
            for gid, b in page1
            if b.text.strip().lower().rstrip(":") in ABSTRACT_HEADS
            or re.match(r"^(?:abstract|summary|摘要)\s*[:：—–\-]", b.text.strip(), re.I)
            or re.match(r"^(?:1\.?\s+introduction|一、)", b.text.strip(), re.I)
        ),
        default=1e9,
    )
    max_y = cut_y if cut_y < 1e9 else page_h * 0.45

    head = [
        (gid, b) for gid, b in page1
        if b.rect.y0 < max_y and b.rect.w < page_w * 0.96
        and (abs(b.rect.cx - page_w / 2) < page_w * 0.25 or b.rect.x0 < page_w * 0.28)
        and not b.text.strip().lower().startswith(("arxiv", "doi", "http"))
    ]
    if not head:
        return "", set()
    biggest = max(b.size for _, b in head)
    if biggest < body_size * 1.35:
        return "", set()

    title_blocks = [(gid, b) for gid, b in head if b.size >= biggest - 1.0]
    title_parts = [b.text.strip() for _, b in title_blocks]
    title = re.sub(r"\s+", " ", " ".join(title_parts)).strip()
    if cut_y < 1e9:
        front_ids = {gid for gid, _ in head}
    else:
        title_bottom = max(b.rect.y1 for _, b in title_blocks)
        front_ids = {
            gid for gid, b in head
            if b.size >= biggest - 1.0 or (b.rect.y0 <= title_bottom + 120 and len(b.text) < 260)
        }
    return title, front_ids


def _prune_tables(table_dir: Path, tables: list[dict]) -> None:
    """Delete markdown files for regions that did not survive filtering."""
    keep = {Path(t["markdown_file"]).name for t in tables if t.get("markdown_file")}
    for p in table_dir.glob("*.md"):
        if p.name not in keep:
            p.unlink(missing_ok=True)


def filter_tables(tables: list[dict], captions: list[dict]) -> list[dict]:
    """Keep only regions that behave like a real grid.

    ``find_tables`` also fires on plot frames, dashed boxes and figure panels, so
    a region must have at least 3x3 cells and 12 non-empty cells before it is
    reported as a table. A nearby "Table N" caption then supplies the label.
    """
    caps = [c for c in captions if c["kind"] == "table"]
    kept: list[dict] = []
    for t in tables:
        x0, y0, x1, y1 = t["bbox"]
        if t["rows"] < 3 or t["cols"] < 3 or t["non_empty_cells"] < 12:
            continue
        fill = t["non_empty_cells"] / max(1, t["rows"] * t["cols"])
        if fill < 0.35:
            continue
        anchor = None
        for c in caps:
            if c["page"] != t["page"]:
                continue
            cx0, cy0, cx1, cy1 = c["bbox"]
            overlap = min(x1, cx1) - max(x0, cx0)
            if overlap <= 0.3 * (x1 - x0):
                continue
            if min(abs(cy0 - y1), abs(y0 - cy1)) < 160:
                anchor = c
                break
        t["id"] = f"t{len(kept) + 1}"
        t["caption"] = anchor["text"] if anchor else None
        t["caption_bbox"] = anchor["bbox"] if anchor else None
        kept.append(t)
    return kept


def _fingerprint(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _pymupdf():
    import os

    if os.environ.get("PDFPARSE_NO_PYMUPDF"):
        return None
    try:
        import pymupdf  # type: ignore
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError:
            return None
    return pymupdf


def _safe_open(pymupdf, pdf_path: Path):
    """Open a PDF for the optional passes; unreadable or locked files return None."""
    if pymupdf is None:
        return None
    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception:
        return None
    if getattr(doc, "needs_pass", False):
        doc.close()
        return None
    return doc


def cluster_images(blocks: list[Block], page_w: float, page_h: float, gap: float = 10.0) -> list[Rect]:
    """Merge adjacent image tiles into figure regions; drop icons and rules."""
    imgs = [b.rect for b in blocks if b.kind == "image"]
    imgs = [r for r in imgs if r.w > 25 and r.h > 25 and r.w * r.h > page_w * page_h * 0.004]
    imgs.sort(key=lambda r: (round(r.y0, 1), r.x0))
    merged: list[Rect] = []
    for r in imgs:
        hit = None
        for i, m in enumerate(merged):
            if _near(m, r, gap):
                hit = i
                break
        if hit is None:
            merged.append(Rect(r.x0, r.y0, r.x1, r.y1))
        else:
            m = merged[hit]
            merged[hit] = Rect(min(m.x0, r.x0), min(m.y0, r.y0), max(m.x1, r.x1), max(m.y1, r.y1))
    return [m for m in merged if m.w * m.h > page_w * page_h * 0.01 or (m.h > 120 and m.w > 120)]


def _near(a: Rect, b: Rect, gap: float) -> bool:
    return not (
        a.x1 + gap < b.x0 or b.x1 + gap < a.x0 or a.y1 + gap < b.y0 or b.y1 + gap < a.y0
    )


def run_checks(pages: list[list[Block]], parsed: dict, pdf_path: Path, raw_per_page=None) -> dict:
    """Coverage, reading-order and evidence self-checks used by selfcheck.py."""
    all_chars = sum(len("".join(b.text.split())) for pg in pages for b in pg if b.kind == "text")
    kept_chars = sum(len("".join(b.text.split())) for pg in pages for b in pg if b.kind == "text" and not b.furniture)
    raw_chars = sum(raw_per_page) if raw_per_page else all_chars
    violations = 0
    for pg in pages:
        cols: dict[int, list[Block]] = {}
        for b in pg:
            if b.kind == "text" and not b.furniture:
                cols.setdefault(b.column, []).append(b)
        for blocks in cols.values():
            ys = [b.rect.y0 for b in sorted(blocks, key=lambda x: x.order)]
            violations += sum(1 for a, b2 in zip(ys, ys[1:]) if b2 < a - 1.0)
    evidence_rows = sum(1 for pg in parsed["pages"] for b in pg["blocks"] if b.get("id"))
    return {
        "chars_kept": kept_chars,
        "chars_blocks": all_chars,
        "chars_on_page": raw_chars,
        "coverage": round(all_chars / raw_chars, 4) if raw_chars else 0.0,
        "body_coverage": round(kept_chars / raw_chars, 4) if raw_chars else 0.0,
        "order_violations": violations,
        "blocks_with_evidence": evidence_rows,
        "tables": len(parsed["tables"]),
        "table_images": len(parsed.get("table_images", [])),
        "figures": len(parsed["figures"]),
        "sections": _count_sections(parsed["sections"]),
        "captions": len(parsed["captions"]),
        "references": len(parsed["references"]),
    }


def _count_sections(nodes: list[dict]) -> int:
    return sum(1 + _count_sections(n.get("children", [])) for n in nodes)


def write_outputs(out_dir: Path, parsed: dict, ordered: list[tuple[int, Block]]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "parsed.json", parsed)

    lines = [f"# {parsed.get('title') or Path(parsed['source']['file']).stem}", ""]
    for node in parsed["sections"]:
        _emit_section(node, lines)
    (out_dir / "outline.md").write_text("\n".join(lines).strip() + "\n", encoding="utf-8")

    md = []
    for pg in parsed["pages"]:
        md.append(f"\n<!-- page {pg['page']} -->\n")
        for b in pg["blocks"]:
            if b["furniture"]:
                continue
            if b["text"].strip():
                md.append(b["text"].strip() + "\n")
    (out_dir / "fulltext.md").write_text("\n".join(md).strip() + "\n", encoding="utf-8")

    with (out_dir / "evidence.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["block_id", "page", "column", "order", "x0", "y0", "x1", "y1", "chars", "text_sha1", "text_head"])
        for pg in parsed["pages"]:
            for b in pg["blocks"]:
                if not b.get("id"):
                    continue
                x0, y0, x1, y1 = b["bbox"]
                w.writerow(
                    [
                        b["id"], b["page"], b["column"], b["order"],
                        x0, y0, x1, y1, len(b["text"]), sha1(b["text"]), b["text"][:60].replace("\n", " "),
                    ]
                )

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": parsed["source"],
        "stats": parsed["stats"],
        "checks": parsed["checks"],
        "scanned_pages": parsed["scanned_pages"],
        "warnings": parsed["warnings"],
        "limits": default_limits(parsed),
    }
    write_json(out_dir / "run_report.json", report)


def default_limits(parsed: dict) -> list[str]:
    limits = []
    if parsed["scanned_pages"]:
        limits.append(
            f"第 {len(parsed['scanned_pages'])} 页无文字层（{parsed['scanned_pages'][:8]}），未做 OCR 时按图像处理"
        )
    if parsed["checks"]["coverage"] < 0.9:
        limits.append(f"字符覆盖 {parsed['checks']['coverage']:.2%}，低于 90% 阈值，需人工复核缺失页")
    if parsed["checks"]["order_violations"]:
        limits.append(f"阅读顺序存在 {parsed['checks']['order_violations']} 处跨栏或回跳，需按页复核")
    if not parsed["tables"]:
        limits.append("未检测到带框线的表格；表页以图块记录，未还原单元格")
    return limits


def _emit_section(node: dict, lines: list[str]) -> None:
    indent = "  " * (node["level"] - 1)
    lines.append(f"{indent}- {node['title']}  (p.{node['page']}, {len(node['blocks'])} blocks)")
    for ch in node.get("children", []):
        _emit_section(ch, lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Parse a PDF into structure + evidence")
    ap.add_argument("pdf")
    ap.add_argument("--out", default="output")
    ap.add_argument("--no-figures", action="store_true")
    args = ap.parse_args(argv)
    parsed = parse(Path(args.pdf), Path(args.out), render_figures=not args.no_figures)
    c = parsed["checks"]
    print(
        f"pages={parsed['source']['pages']} chars={c['chars_kept']} coverage={c['coverage']:.2%} "
        f"sections={c['sections']} tables={c['tables']} figures={c['figures']} refs={c['references']} "
        f"order_violations={c['order_violations']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
