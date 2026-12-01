"""Table extraction: real cell grids when the PDF has ruling lines, image crops
when it does not. Never invents rows to make a table look complete.
"""
from __future__ import annotations

from pathlib import Path

from util import md_escape, norm_text


def extract_tables(page, page_no: int, out_dir: Path, min_cells: int = 4) -> list[dict]:
    """Return table records for one PyMuPDF page object."""
    records: list[dict] = []
    finder = getattr(page, "find_tables", None)
    if finder is None:
        return records
    try:
        found = finder()
    except Exception:  # pragma: no cover - depends on page content
        return records

    for i, tab in enumerate(getattr(found, "tables", []) or []):
        try:
            rows = tab.extract()
        except Exception:
            continue
        rows = [[norm_text(c) if c is not None else "" for c in row] for row in rows]
        cells = sum(1 for r in rows for c in r if c.strip())
        if cells < min_cells:
            continue
        ncol = max((len(r) for r in rows), default=0)
        if ncol < 2:
            continue
        bbox = [round(v, 2) for v in tab.bbox]
        md = to_markdown(rows)
        name = f"table-p{page_no:02d}-{i + 1:02d}.md"
        (out_dir / name).write_text(md, encoding="utf-8")
        records.append(
            {
                "id": f"t{len(records) + 1}-p{page_no}",
                "page": page_no,
                "bbox": bbox,
                "rows": len(rows),
                "cols": ncol,
                "non_empty_cells": cells,
                "markdown_file": f"tables/{name}",
                "preview": rows[:2],
                "method": "ruling-lines",
            }
        )
    return records


def to_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    fixed = [list(r) + [""] * (width - len(r)) for r in rows]
    head, body = fixed[0], fixed[1:]
    lines = ["| " + " | ".join(md_escape(c) for c in head) + " |"]
    lines.append("|" + "---|" * width)
    for r in body:
        lines.append("| " + " | ".join(md_escape(c) for c in r) + " |")
    return "\n".join(lines) + "\n"


def crop_region(page, bbox: list[float], path: Path, dpi: int = 200) -> bool:
    """Render a region to PNG for tables that have no recoverable grid."""
    try:
        import pymupdf

        pix = page.get_pixmap(clip=pymupdf.Rect(*bbox), dpi=dpi)
        path.parent.mkdir(parents=True, exist_ok=True)
        pix.save(str(path))
        return True
    except Exception:
        return False
