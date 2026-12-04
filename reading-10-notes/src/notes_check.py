"""Check that every note still points at text that exists in the paper.

Run after any agent rewrite: a note whose quote no longer matches its block is
reported instead of silently keeping a stale anchor.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def norm(s: str) -> str:
    """Whitespace-insensitive form: a quote may cross line breaks in the block."""
    return re.sub(r"\s+", "", (s or "").replace("\u00ad", "")).lower()


def check(out_dir: Path) -> dict:
    notes_path = out_dir / "notes.json"
    parsed_path = out_dir / "parsed.json"
    if not notes_path.exists():
        return {"ok": False, "notes": 0, "checked": 0, "problems": ["notes.json 缺失"], "problem_count": 1}
    notes = json.loads(notes_path.read_text(encoding="utf-8-sig"))
    if not parsed_path.exists():
        return {
            "ok": False,
            "notes": len(notes.get("notes") or []),
            "checked": 0,
            "problems": ["parsed.json 缺失"],
            "problem_count": 1,
        }
    parsed = json.loads(parsed_path.read_text(encoding="utf-8-sig"))

    blocks = {b["id"]: b for pg in parsed["pages"] for b in pg["blocks"] if b.get("id")}
    problems: list[str] = []
    checked = 0
    note_list = notes.get("notes") or []
    for n in note_list:
        bid = n.get("block_id")
        if bid not in blocks:
            problems.append(f"note 的 block_id 不存在：{bid} ({(n.get('text') or '')[:40]})")
            continue
        checked += 1
        expected_page = blocks[bid].get("page")
        if expected_page is not None and n.get("page") != expected_page:
            problems.append(f"页码与块 {bid} 不一致：note p.{n.get('page')} != block p.{expected_page}")
        quote = norm(n.get("quote") or n.get("text"))
        body = norm(blocks[bid]["text"])
        if not quote or quote not in body:
            problems.append(f"引文与块 {bid} 不一致：{(n.get('text') or '')[:60]}")

    # numbers in a note must appear in its block (word/digit-boundary aware)
    for n in note_list:
        bid = n.get("block_id")
        if bid not in blocks:
            continue
        body = blocks[bid]["text"]
        for num in re.findall(r"(?<!\d)\d+(?:\.\d+)?(?!\d)", n.get("text") or ""):
            if not re.search(rf"(?<!\d)(?<!\d\.){re.escape(num)}(?!\d)(?!\.\d)", body):
                problems.append(f"数值 {num} 不在块 {bid} 中：{(n.get('text') or '')[:50]}")
                break

    return {
        "ok": not problems,
        "notes": len(note_list),
        "checked": checked,
        "problems": problems[:40],
        "problem_count": len(problems),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="校验笔记与原文锚点是否一致")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)
    res = check(Path(args.out))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
