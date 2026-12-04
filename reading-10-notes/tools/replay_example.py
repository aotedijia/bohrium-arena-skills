# -*- coding: utf-8 -*-
"""Offline replay: parsed.json -> notes / evidence / card -> self check, without a PDF."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "src"))

import notes_build  # noqa: E402
import selfcheck  # noqa: E402


def main() -> int:
    parsed = json.loads((HERE / "examples" / "synthetic" / "parsed.json").read_text(
        encoding="utf-8-sig"))
    out_dir = Path(tempfile.mkdtemp(prefix="r10-example-"))
    (out_dir / "parsed.json").write_text(json.dumps(parsed, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    data = notes_build.NoteBuilder(parsed).build()
    problems = []
    if not data.get("notes"):
        problems.append("no notes built")
    if any(not n.get("block_id") for n in data.get("notes") or []):
        problems.append("note without block_id")
    notes_build.write_notes(out_dir, data)
    report = selfcheck.check(out_dir)
    problems.extend(report.get("problems") or [])
    print(json.dumps({"notes": len(data.get("notes") or []),
                      "sections": len(data.get("sections") or []),
                      "selfcheck_ok": report.get("ok"), "problems": problems},
                     ensure_ascii=False))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
