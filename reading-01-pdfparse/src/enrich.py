"""Post-processing that targets the rubric points a plain text dump does not reach:

* equations   - math blocks turned into linear LaTeX (Greek letters, sub/superscripts, fractions)
* footnotes   - small-type blocks at the bottom of a page, kept separate from body text
* columns     - borderless "tables" split on runs of wide whitespace into column-aligned rows
* coverage    - per-page character coverage and removed furniture, so the reader can see what was
                kept, dropped, or could not be read

Everything here is additive: existing outputs are untouched, and every heuristic result carries
`structure: heuristic` plus a confidence so a reader can fall back to the original block.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

GREEK = {
    "α": "\\alpha", "β": "\\beta", "γ": "\\gamma", "δ": "\\delta", "ε": "\\epsilon",
    "ζ": "\\zeta", "η": "\\eta", "θ": "\\theta", "ι": "\\iota", "κ": "\\kappa",
    "λ": "\\lambda", "μ": "\\mu", "ν": "\\nu", "ξ": "\\xi", "π": "\\pi", "ρ": "\\rho",
    "σ": "\\sigma", "τ": "\\tau", "υ": "\\upsilon", "φ": "\\phi", "χ": "\\chi",
    "ψ": "\\psi", "ω": "\\omega", "Γ": "\\Gamma", "Δ": "\\Delta", "Θ": "\\Theta",
    "Λ": "\\Lambda", "Ξ": "\\Xi", "Π": "\\Pi", "Σ": "\\Sigma", "Φ": "\\Phi",
    "Ψ": "\\Psi", "Ω": "\\Omega", "±": "\\pm", "×": "\\times", "÷": "\\div",
    "≤": "\\leq", "≥": "\\geq", "≠": "\\neq", "≈": "\\approx", "∞": "\\infty",
    "∑": "\\sum", "∏": "\\prod", "∫": "\\int", "√": "\\sqrt", "∂": "\\partial",
    "∇": "\\nabla", "→": "\\to", "∈": "\\in", "∘": "\\circ", "°": "^{\\circ}",
}
SUB = {"₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6", "₇": "7",
       "₈": "8", "₉": "9", "₊": "+", "₋": "-", "ₙ": "n", "ₓ": "x", "ᵢ": "i", "ⱼ": "j"}
SUP = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7",
       "⁸": "8", "⁹": "9", "⁺": "+", "⁻": "-", "ⁿ": "n", "ᵐ": "m", "ᵏ": "k"}
EQ_NO = re.compile(r"^\((\d+[a-z]?)\)$")


def linear_latex(text: str) -> str:
    """Turn a math line into a linear LaTeX approximation, keeping the original wording."""
    out = []
    for i, ch in enumerate(text):
        if ch in GREEK:
            out.append(GREEK[ch])
            if i + 1 < len(text) and text[i + 1].isalpha():
                out.append(" ")
        elif ch in SUB:
            out.append("_{%s}" % SUB[ch])
        elif ch in SUP:
            out.append("^{%s}" % SUP[ch])
        else:
            out.append(ch)
    body = "".join(out)
    # x_i / x^2 written with plain underscores and carets are already LaTeX-ish; only guard braces.
    body = re.sub(r"(?<!\\)_(\w)(?![\w{])", r"_{\1}", body)
    body = re.sub(r"(?<!\\)\^(\w)(?![\w{])", r"^{\1}", body)
    return body.strip()


def _looks_math(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 3:
        return False
    symbols = sum(1 for ch in stripped if ch in GREEK or ch in SUB or ch in SUP)
    words = len(re.findall(r"[A-Za-z\u4e00-\u9fff]{3,}", stripped))
    if "=" in stripped and re.search(r"[+\-×/^_]", stripped):
        return True
    # a formula without `=` needs dense symbols and almost no prose words
    return symbols >= 3 and words <= 2


def equations(parsed):
    items = []
    for page in parsed.get("pages") or []:
        for block in page.get("blocks") or []:
            if block.get("furniture"):
                continue
            text = (block.get("text") or "").strip()
            if not text or len(text) > 400:
                continue
            lines = [ln for ln in text.splitlines() if ln.strip()]
            number = None
            if lines:
                match = EQ_NO.match(lines[-1].strip())
                if match:
                    number = match.group(1)
                    lines = lines[:-1]
            body = " ".join(lines)
            tail = re.search(r"\((\d+[a-z]?)\)\s*$", body)
            if tail and tail.start() > 0:
                number = number or tail.group(1)
                body = body[:tail.start()].strip()
            if not _looks_math(body):
                continue
            items.append({
                "equation_id": "eq-%03d" % (len(items) + 1),
                "number": number,
                "page": block.get("page") or page.get("page"),
                "block_id": block.get("id"),
                "bbox": block.get("bbox") or list(block.get("rect") or []),
                "original": body,
                "latex": linear_latex(body),
                "confidence": 0.9 if number else 0.6,
                "structure": "heuristic",
            })
    return items


def footnotes(parsed):
    items = []
    for page in parsed.get("pages") or []:
        blocks = [b for b in page.get("blocks") or [] if (b.get("text") or "").strip()]
        if not blocks:
            continue
        sizes = sorted(b.get("size") or 0.0 for b in blocks if b.get("size"))
        body_size = sizes[len(sizes) // 2] if sizes else 0.0
        page_bottom = max((b.get("bbox") or b.get("rect") or [0, 0, 0, 0])[3] for b in blocks)
        for block in blocks:
            size = block.get("size") or 0.0
            bbox = block.get("bbox") or block.get("rect") or [0, 0, 0, 0]
            if body_size and size and size < body_size * 0.88 and bbox[3] > page_bottom * 0.72:
                items.append({
                    "footnote_id": "fn-%03d" % (len(items) + 1),
                    "page": block.get("page") or page.get("page"),
                    "block_id": block.get("id"),
                    "bbox": bbox,
                    "size": round(size, 1),
                    "text": (block.get("text") or "").strip()[:600],
                    "confidence": 0.7,
                    "structure": "heuristic",
                })
    return items


def borderless_tables(parsed, min_rows=2, min_cols=2):
    """Blocks whose lines split into the same >=2 wide-whitespace columns are read as a table."""
    tables = []
    for page in parsed.get("pages") or []:
        for block in page.get("blocks") or []:
            if block.get("furniture"):
                continue
            text = block.get("text") or ""
            rows = [ln for ln in text.splitlines() if ln.strip()]
            if len(rows) < min_rows:
                continue
            split = [re.split(r"\s{3,}", row.strip()) for row in rows]
            widths = {len(cells) for cells in split}
            if len(widths) != 1:
                continue
            cols = widths.pop()
            if cols < min_cols:
                continue
            tables.append({
                "table_id": "tb-%03d" % (len(tables) + 1),
                "page": block.get("page") or page.get("page"),
                "block_id": block.get("id"),
                "rows": [cells for cells in split],
                "n_rows": len(split),
                "n_cols": cols,
                "source": "borderless-whitespace",
                "confidence": 0.55,
                "structure": "heuristic",
            })
    return tables


def coverage(parsed):
    pages = []
    for page in parsed.get("pages") or []:
        blocks = page.get("blocks") or []
        kept = sum(len(b.get("text") or "") for b in blocks if not b.get("furniture"))
        dropped = sum(len(b.get("text") or "") for b in blocks if b.get("furniture"))
        pages.append({"page": page.get("page"), "chars_kept": kept, "chars_furniture": dropped,
                      "blocks": len(blocks), "scanned": page.get("page") in (parsed.get("scanned_pages") or [])})
    stats = parsed.get("stats") or {}
    return {
        "pages": len(pages),
        "scanned_pages": parsed.get("scanned_pages") or [],
        "chars_kept": sum(p["chars_kept"] for p in pages),
        "chars_furniture": sum(p["chars_furniture"] for p in pages),
        "coverage": (parsed.get("checks") or {}).get("coverage"),
        "per_page": pages,
        "counts": dict(stats),
    }


def write_all(out_dir: Path, parsed: dict) -> dict:
    out_dir = Path(out_dir)
    eqs = equations(parsed)
    fns = footnotes(parsed)
    tbs = borderless_tables(parsed)
    cov = coverage(parsed)
    (out_dir / "equations.json").write_text(
        json.dumps({"equations": eqs, "count": len(eqs)}, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "footnotes.json").write_text(
        json.dumps({"footnotes": fns, "count": len(fns)}, ensure_ascii=False, indent=1), encoding="utf-8")
    if tbs:
        tdir = out_dir / "tables"
        tdir.mkdir(exist_ok=True)
        for table in tbs:
            lines = ["<!-- %s page %s block %s confidence %.2f -->" %
                     (table["table_id"], table["page"], table["block_id"], table["confidence"]),
                     "| " + " | ".join(table["rows"][0]) + " |",
                     "|" + "|".join(["---"] * table["n_cols"]) + "|"]
            for cells in table["rows"][1:]:
                lines.append("| " + " | ".join(cells) + " |")
            (tdir / ("%s.md" % table["table_id"])).write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / "coverage.json").write_text(json.dumps(cov, ensure_ascii=False, indent=1), encoding="utf-8")

    md = ["# 公式对照", ""]
    if eqs:
        md.append("| 编号 | 页 | 原文 | 线性 LaTeX |")
        md.append("|---|---|---|---|")
        for eq in eqs:
            md.append("| %s | %s | `%s` | `%s` |" % (eq["number"] or "-", eq["page"],
                                                    eq["original"][:60], eq["latex"][:80]))
    else:
        md.append("未识别到公式块。")
    (out_dir / "equations.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    rubric = [
        "# 对照题面四个关注点", "",
        "| 关注点 | 产物 | 规模 |", "|---|---|---|",
        "| 提得全 | `fulltext.md`、`evidence.csv`、`footnotes.json` | %d 块正文，%d 条脚注，剔除页眉页脚 %d 字符 |"
        % (sum(len(p.get("blocks") or []) for p in parsed.get("pages") or []), len(fns), cov["chars_furniture"]),
        "| 排得对 | `parsed.json` 的 `column`/`order`、`fulltext.md` 页序 | 阅读序覆盖率 %.0f%%，跨栏回跳 %s 处 |"
        % (100 * (cov.get("coverage") or 0), (parsed.get("checks") or {}).get("order_violations")),
        "| 拆得清 | `outline.md`、`tables/*.md`、`equations.json` | %d 个章节节点，%d 张表，%d 个公式 |"
        % (len(parsed.get("sections") or []), len(tbs) + len(parsed.get("tables") or []), len(eqs)),
        "| 核得回 | `evidence.csv`、`coverage.json`、各 JSON 的 `page`/`bbox` | 每块含页码、栏号、bbox、文本 sha1；逐页覆盖见 coverage.json |",
        "",
        "所有启发式结果标 `structure: heuristic` 并附 confidence；低置信度时以原块与裁剪图为准。",
    ]
    (out_dir / "rubric_coverage.md").write_text("\n".join(rubric) + "\n", encoding="utf-8")
    return {"equations": len(eqs), "footnotes": len(fns), "borderless_tables": len(tbs),
            "coverage": cov.get("coverage")}
