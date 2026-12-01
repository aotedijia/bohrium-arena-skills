"""Term base: read, validate and lock the glossary the agent fills in.

The glossary is a CSV so it can be edited in any spreadsheet or by a script. A
term becomes *locked* once it has a translation; from then on every segment that
mentions it must use that translation, and ``checks.py`` enforces it.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

FIELDS = ["term", "count", "kind", "full", "zh", "locked"]


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows: list[dict] = []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if not row.get("term"):
                continue
            rows.append({
                "term": row["term"].strip(),
                "count": _int(row.get("count")),
                "kind": (row.get("kind") or "").strip(),
                "full": (row.get("full") or "").strip(),
                "zh": (row.get("zh") or "").strip(),
                "locked": str(row.get("locked", "")).strip().lower() in {"true", "1", "yes"},
            })
    return rows


def save(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def locked(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("zh")]


def duplicates(rows: list[dict]) -> list[str]:
    """Same Chinese name bound to two different English terms."""
    seen: dict[str, str] = {}
    bad = []
    for r in rows:
        zh = r.get("zh")
        if not zh:
            continue
        prev = seen.get(zh)
        if prev and prev.lower() != r["term"].lower():
            bad.append(f"「{zh}」同时对应 {prev} 与 {r['term']}")
        seen[zh] = r["term"]
    return bad


def promote(rows: list[dict]) -> int:
    """Mark every row that has a translation as locked; returns how many changed."""
    n = 0
    for r in rows:
        want = bool(r.get("zh"))
        if r.get("locked") != want:
            r["locked"] = want
            n += 1
    return n


def suggest_from_segments(rows: list[dict], segments: list[dict], top: int = 20) -> list[dict]:
    """Add frequent capitalised phrases the first pass missed."""
    have = {r["term"].lower() for r in rows}
    counts: dict[str, int] = {}
    for s in segments:
        for m in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b", s.get("src", "")):
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    for term, c in sorted(counts.items(), key=lambda kv: -kv[1]):
        if c < 3 or term.lower() in have:
            continue
        rows.append({"term": term, "count": c, "kind": "phrase", "full": "", "zh": "", "locked": False})
        if len(rows) >= top + len(have):
            break
    return rows


def _int(v) -> int:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return 0
