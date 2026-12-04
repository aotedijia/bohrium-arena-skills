"""Read, patch, add, split, drop, and validate claim drafts without rewriting the whole file.

``show`` prints a batch of drafts for review; ``apply`` merges a patch keyed by
claim id:
- existing id + fields -> field-wise merge (sets ``draft: false`` unless specified)
- existing id + ``{"_drop": true}`` -> delete noisy/irrelevant draft
- existing id + ``{"_split": [{...}, {...}]}`` -> replace compound claim with atomic claims
- new id + full claim fields (at least ``text`` or ``subject``+``object``) -> add new claim
``validate`` runs the validator on current ``claims.json`` against ``parsed.json``.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import assertion  # noqa: E402
from validate import validate as run_validate  # noqa: E402

EDITABLE = ("text", "subject", "relation", "object", "qualifiers", "evidence", "confidence", "draft")


def load(out_dir: Path) -> dict:
    return json.loads((out_dir / "claims.json").read_text(encoding="utf-8-sig"))


def _merge_fields(base: dict, fields: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in fields.items():
        if k not in EDITABLE:
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = copy.deepcopy(v)
    if "draft" not in fields:
        out["draft"] = False
    out["assertion_id"] = assertion.assertion_id(out)
    return out


def _new_claim(cid: str, fields: dict) -> dict:
    base = {
        "id": cid,
        "text": "",
        "subject": {"label": "", "type": "method"},
        "relation": "is_a",
        "object": {"label": "", "type": "result"},
        "qualifiers": {"condition": "", "scope": ""},
        "evidence": {"quote": "", "page": 1, "block_id": None, "section": "", "type": "direct"},
        "confidence": {"basis": "", "level": "medium"},
        "draft": False,
    }
    return _merge_fields(base, fields)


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
    claims: list[dict] = payload["claims"]
    by_id = {c["id"]: c for c in claims}
    applied, added, split_cnt, dropped, unknown = 0, 0, 0, 0, []
    to_drop: set[str] = set()
    replacements: dict[str, list[dict]] = {}
    new_items: list[dict] = []

    for cid, fields in patch.items():
        if not isinstance(fields, dict):
            unknown.append(cid)
            continue
        claim = by_id.get(cid)
        if fields.get("_drop"):
            if claim is not None:
                to_drop.add(cid)
                dropped += 1
            else:
                unknown.append(cid)
            continue
        if isinstance(fields.get("_split"), list):
            if claim is None:
                unknown.append(cid)
                continue
            parts: list[dict] = []
            for idx, item in enumerate(fields["_split"]):
                if not isinstance(item, dict):
                    continue
                sub_id = str(item.get("id") or f"{cid}_{chr(ord('a') + idx)}")
                merged = _merge_fields(claim, item)
                merged["id"] = sub_id
                parts.append(merged)
            if parts:
                replacements[cid] = parts
                split_cnt += 1
            continue
        if claim is None:
            if fields.get("_add") or fields.get("text") or (fields.get("subject") and fields.get("object")):
                new_items.append(_new_claim(cid, fields))
                added += 1
            else:
                unknown.append(cid)
            continue
        merged = _merge_fields(claim, fields)
        claim.clear()
        claim.update(merged)
        applied += 1

    rebuilt: list[dict] = []
    for c in claims:
        cid = c["id"]
        if cid in to_drop:
            continue
        if cid in replacements:
            rebuilt.extend(replacements[cid])
        else:
            rebuilt.append(c)
    rebuilt.extend(new_items)
    payload["claims"] = rebuilt
    payload.setdefault("stats", {})
    payload["stats"]["claims"] = len(rebuilt)
    payload["stats"]["drafts"] = sum(1 for c in rebuilt if c.get("draft"))
    (out_dir / "claims.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({
        "applied": applied, "added": added, "split": split_cnt, "dropped": dropped,
        "unknown": unknown, "total": len(rebuilt), "drafts_left": payload["stats"]["drafts"],
    }, ensure_ascii=False))
    return 0


def cmd_validate(args) -> int:
    out_dir = Path(args.out)
    payload = load(out_dir)
    parsed = json.loads((out_dir / "parsed.json").read_text(encoding="utf-8-sig"))
    report = run_validate(payload["claims"], parsed)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="断言草稿：show 取一批，apply 修订/增删拆分，validate 核验")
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
    s3 = sub.add_parser("validate")
    s3.add_argument("--out", default="/app/output")
    s3.set_defaults(func=cmd_validate)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
