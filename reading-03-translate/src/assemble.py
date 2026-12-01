"""Assemble the bilingual deliverables from translated segments."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from checks import check_all


def build(out_dir: Path, payload: dict, terms: list[dict]) -> dict:
    segments = payload["segments"]
    chk = check_all(segments, terms)
    translated = [s for s in segments if (s.get("zh") or "").strip()]

    # 双语对照：段号、页码、章节、原文、译文一一对应
    lines = [f"# {payload.get('title') or 'Bilingual translation'}", "",
             f"> 原文 {payload['stats']['pages']} 页，切分 {len(segments)} 段，已译 {len(translated)} 段。",
             "> 每段标注 `[p页码 · 段号]`，段号可回 `segments.json` 与 PDF 区块。", ""]
    section = None
    for s in segments:
        if s.get("section") and s["section"] != section:
            section = s["section"]
            lines.append(f"## {section}")
            lines.append("")
        lines.append(f"**[p{s['page']} · {s['id']}]**")
        lines.append("")
        lines.append(s["src"].strip())
        lines.append("")
        zh = (s.get("zh") or "").strip()
        lines.append(zh if zh else "> （未翻译：本段超出预算或待人工处理）")
        if s.get("note"):
            lines.append("")
            lines.append(f"> 译注：{s['note']}")
        lines.append("")
    (out_dir / "bilingual.md").write_text("\n".join(lines).strip() + "\n", encoding="utf-8")

    # 纯译文
    zh_lines = [f"# {payload.get('title') or ''}（译文）", ""]
    last_sec = None
    for s in translated:
        sec = s.get("section") or ""
        if sec and sec != last_sec:
            zh_lines.append(f"### {sec}")
            last_sec = sec
        zh_lines.append(s["zh"].strip())
        zh_lines.append("")
    (out_dir / "translation.md").write_text("\n".join(zh_lines).strip() + "\n", encoding="utf-8")

    # 术语表定稿 + 问题清单
    with (out_dir / "glossary_locked.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["term", "zh", "kind", "count", "locked"])
        w.writeheader()
        for t in terms:
            w.writerow({"term": t["term"], "zh": t.get("zh", ""), "kind": t.get("kind", ""),
                        "count": t.get("count", 0), "locked": t.get("locked", False)})

    (out_dir / "checks.json").write_text(json.dumps(chk, ensure_ascii=False, indent=1), encoding="utf-8")

    # 章节清单：页码区间与已译比例，便于抽查"哪一节还没译"
    outline = [f"# {payload.get('title') or ''}", "", "| 章节 | 起始页 | 段落 | 已译 |", "|---|---|---|---|"]
    order: list[str] = []
    stat: dict[str, list] = {}
    for s in segments:
        sec = s.get("section") or "（无章节）"
        if sec not in stat:
            stat[sec] = [s["page"], 0, 0]
            order.append(sec)
        stat[sec][1] += 1
        if (s.get("zh") or "").strip():
            stat[sec][2] += 1
    for sec in order:
        page, total, done = stat[sec]
        outline.append(f"| {sec} | p{page} | {total} | {done} |")
    (out_dir / "outline.md").write_text("\n".join(outline) + "\n", encoding="utf-8")
    return chk
