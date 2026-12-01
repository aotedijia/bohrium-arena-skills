"""Read and patch claim drafts without rewriting the whole file.

``show`` prints a batch of drafts for review; ``apply`` merges a patch keyed by
claim id. Merging is field-wise: a patch may send only ``relation`` and
``object`` and leave evidence untouched, which is the common case when the
draft's evidence is already right.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

EDITABLE = ("text", "subject", "relation", "object", "qualifiers", "evidence", "confidence")


def load(out_dir: Path) -> dict:
    return json.loads((out_dir / "claims.json").read_text(encoding="utf-8-sig"))


def cmd_show(args) -> int:
    payload = load(Path(args.out))
    claims = payload["claims"]
    picked = [c for c in claims if c.get("draft")] if args.drafts else claims
    picked = picked[args.start : args.start + args.count]
    print(json.dumps({"total": len(claims), "drafts": sum(1 for c in claims if c.get("draft")),
                      "claims": picked}, ensure_ascii=False, indent=1))
    return 0


def cmd_apply(args) -> int:
    out_dir = Path(args.out)
    payload = load(out_dir)
    patch = json.loads(Path(args.patch).read_text(encoding="utf-8-sig"))
    by_id = {c["id"]: c for c in payload["claims"]}
    applied, unknown = 0, []
    for cid, fields in patch.items():
        claim = by_id.get(cid)
        if claim is None:
            unknown.append(cid)
            continue
        for k, v in fields.items():
            if k not in EDITABLE:
                continue
            if isinstance(v, dict) and isinstance(claim.get(k), dict):
                claim[k].update(v)
            else:
                claim[k] = v
        claim["draft"] = False
        applied += 1
    payload["stats"]["drafts"] = sum(1 for c in payload["claims"] if c.get("draft"))
    (out_dir / "claims.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"applied": applied, "unknown": unknown,
                      "drafts_left": payload["stats"]["drafts"]}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="断言草稿：show 取一批，apply 回填")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("show")
    s1.add_argument("--out", default="/app/output")
    s1.add_argument("--start", type=int, default=0)
    s1.add_argument("--count", type=int, default=10)
    s1.add_argument("--drafts", action="store_true")
    s1.set_defaults(func=cmd_show)
    s2 = sub.add_parser("apply")
    s2.add_argument("--out", default="/app/output")
    s2.add_argument("--patch", required=True)
    s2.set_defaults(func=cmd_apply)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
