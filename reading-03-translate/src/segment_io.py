"""Read and write translation batches without touching the rest of the file.

The agent translates a batch, writes ``patch.json`` as ``{"<segment id>": "<译文>"}``
and applies it here. Merging by id keeps the file's order, page numbers and source
text intact, so a bad batch can never silently drop or reorder segments.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load(out_dir: Path) -> dict:
    return json.loads((out_dir / "segments.json").read_text(encoding="utf-8-sig"))


def cmd_show(args) -> int:
    payload = load(Path(args.out))
    segs = payload["segments"]
    start = max(0, args.start)
    picked = segs[start : start + args.count]
    print(json.dumps(
        {
            "total": len(segs),
            "range": [start, start + len(picked)],
            "glossary": _glossary(Path(args.out)),
            "segments": [{"id": s["id"], "page": s["page"], "src": s["src"]} for s in picked],
        },
        ensure_ascii=False, indent=1,
    ))
    return 0


def cmd_apply(args) -> int:
    out_dir = Path(args.out)
    payload = load(out_dir)
    patch = json.loads(Path(args.patch).read_text(encoding="utf-8-sig"))
    by_id = {s["id"]: s for s in payload["segments"]}
    applied, unknown = 0, []
    for sid, zh in patch.items():
        seg = by_id.get(sid)
        if seg is None:
            unknown.append(sid)
            continue
        if not isinstance(zh, str) or not zh.strip():
            continue
        seg["zh"] = zh.strip()
        applied += 1
    payload["stats"]["translated"] = sum(1 for s in payload["segments"] if (s.get("zh") or "").strip())
    (out_dir / "segments.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"applied": applied, "unknown": unknown,
                      "translated": payload["stats"]["translated"],
                      "total": len(payload["segments"])}, ensure_ascii=False))
    return 0


def _glossary(out_dir: Path) -> list[dict]:
    path = out_dir / "glossary.csv"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8-sig").splitlines()[1:]:
        parts = line.split(",")
        if len(parts) >= 5 and parts[4].strip():
            rows.append({"term": parts[0], "zh": parts[4].strip()})
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="分段读写：show 取一批，apply 回填一批")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("show")
    s1.add_argument("--out", default="/app/output")
    s1.add_argument("--start", type=int, default=0)
    s1.add_argument("--count", type=int, default=10)
    s1.set_defaults(func=cmd_show)
    s2 = sub.add_parser("apply")
    s2.add_argument("--out", default="/app/output")
    s2.add_argument("--patch", required=True)
    s2.set_defaults(func=cmd_apply)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
