"""Compare two graph builds: which node ids survived an incremental rebuild.

Usage:
    python tools/compare_ids.py examples/synthetic/expected/incremental/step1_s1_only.json \
                              examples/synthetic/expected/incremental/step2_with_s2.json

Exit code 0 when every id from the first build is either still present or explicitly recorded
as absorbed by another node; 1 when an id disappeared without a record.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    first, second = load(argv[0]), load(argv[1])
    a = {n["node_id"]: n for n in first.get("nodes", [])}
    b = {n["node_id"]: n for n in second.get("nodes", [])}
    absorbed = {c["absorbed"]: c["kept"] for c in second.get("alignment", {}).get("node_collapses", [])
                or second.get("node_collapses", [])}

    live = [i for i in a if i in b]
    gone = [i for i in a if i not in b]
    lost = [i for i in gone if i not in absorbed]
    renamed = [i for i in live if a[i]["label"] != b[i]["label"] or a[i]["type"] != b[i]["type"]]
    gained = [i for i in live if len(b[i].get("sources", [])) > len(a[i].get("sources", []))]

    print(f"build 1 nodes: {len(a)}")
    print(f"build 2 nodes: {len(b)}")
    print(f"preserved     : {len(live)} live + {len(gone) - len(lost)} absorbed")
    print(f"lost          : {len(lost)}")
    print(f"renamed       : {len(renamed)}")
    print(f"gained source : {len(gained)}")
    for i in gained:
        print(f"  {i} {b[i]['label']!r} {a[i]['sources']} -> {b[i]['sources']} "
              f"basis={','.join(b[i].get('merge_basis') or [])}")
    for i, keep in absorbed.items():
        print(f"  absorbed {i} -> {keep}")
    return 0 if not lost and not renamed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
