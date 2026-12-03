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
    terminology_audit(out_dir, segments, terms)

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


def terminology_audit(out_dir: Path, segments: list[dict], terms: list[dict]) -> dict:
    """Check every locked term against the translated text.

    A glossary is only worth having if the rendering it fixes was actually used: for each locked
    term, find the segments whose source mentions it and see whether the Chinese side carries the
    agreed translation. Mismatches are listed with segment ids so a reviewer can spot-check rather
    than re-read the whole paper.
    """
    locked = [t for t in terms if (t.get("zh") or "").strip()]
    rows = []
    for t in locked:
        needle = t["term"].lower()
        hits = [s for s in segments if needle in (s.get("src") or "").lower()]
        ok_hits = [s for s in hits if t["zh"] in (s.get("zh") or "")]
        missing = [s for s in hits if s not in ok_hits]
        rows.append({"term": t["term"], "zh": t["zh"], "kind": t.get("kind", ""),
                     "locked": bool(t.get("locked")),
                     "occurrences": len(hits), "rendered": len(ok_hits),
                     "unrendered_ids": [s["id"] for s in missing][:20]})
    audited = len(rows)
    consistent = sum(1 for r in rows if r["occurrences"] and not r["unrendered_ids"])
    payload = {"locked_terms": audited, "fully_consistent": consistent,
               "terms_with_gaps": audited - consistent, "rows": rows}
    (out_dir / "terminology_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = ["# 术语一致性核验", "",
             "对每个锁定术语，检查原文出现该词的段落里，译文是否使用了约定的译法。",
             "", "| 术语 | 定译 | 类型 | 原文出现 | 已按定译 | 未按定译的段号 |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        ids = "、".join(r["unrendered_ids"]) if r["unrendered_ids"] else "—"
        lines.append("| %s | %s | %s | %d | %d | %s |" % (
            r["term"], r["zh"], r["kind"] or "—", r["occurrences"], r["rendered"], ids))
    if not rows:
        lines.append("| — | — | — | — | — | 无锁定术语 |")
    lines += ["", "共核验 %d 个锁定术语，其中 %d 个在所有出现段落中译法一致。" % (audited, consistent)]
    (out_dir / "terminology_audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return payload
