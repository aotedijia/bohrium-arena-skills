"""Re-run the three worked examples and compare against the committed expected outputs.

    python tools/check_examples.py

Compares the polished text exactly, the change log row by row, and the verification status and
counters. `generated_at` is ignored because it is a timestamp. Exit code 0 when all examples
reproduce, 1 otherwise.
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ["abstract", "latex", "zh", "zh2en"]


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _rows(path):
    with Path(path).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def check(name, out_dir):
    expected = ROOT / "examples" / name / "expected"
    problems = []

    ext = "tex" if (expected / "polished.tex").exists() else "md"
    if (expected / "bilingual.md").exists():
        got_bi = out_dir / "bilingual.md"
        if not got_bi.exists():
            problems.append("missing bilingual.md")
        elif got_bi.read_text(encoding="utf-8") != (expected / "bilingual.md").read_text(
                encoding="utf-8"):
            problems.append("bilingual differs")
    got = out_dir / ("polished.%s" % ext)
    if not got.exists():
        problems.append("missing polished.%s" % ext)
    elif got.read_text(encoding="utf-8") != (expected / ("polished.%s" % ext)).read_text(encoding="utf-8"):
        problems.append("polished text differs")

    want_rows = _rows(expected / "changes.csv")
    got_rows = _rows(out_dir / "changes.csv")
    if len(want_rows) != len(got_rows):
        problems.append("change rows %d != %d" % (len(got_rows), len(want_rows)))
    else:
        for i, (a, b) in enumerate(zip(got_rows, want_rows), 1):
            if a != b:
                problems.append("change row %d differs" % i)
                break

    if (expected / "verify.json").exists():
        want_v, got_v = _load(expected / "verify.json"), _load(out_dir / "verify.json")
        for key in ("status", "stats", "blocking", "warnings"):
            if want_v[key] != got_v[key]:
                problems.append("verify.%s differs" % key)

    if (expected / "result.json").exists():
        want_r, got_r = _load(expected / "result.json"), _load(out_dir / "result.json")
        for key in ("status", "summary", "contract_fields", "contract_fields_unmapped", "limits"):
            if want_r[key] != got_r[key]:
                problems.append("result.%s differs" % key)
    return problems


def main():
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    failed = 0
    for name in CASES:
        case = ROOT / "examples" / name / "case.json"
        edits = ROOT / "examples" / name / "edits.jsonl.txt"
        with tempfile.TemporaryDirectory() as tmp:
            for command in (["prepare"], ["report", "--edits", str(edits)]):
                subprocess.run(
                    [sys.executable, str(ROOT / "src" / "cli.py")] + command +
                    ["--case", str(case), "--out", tmp],
                    check=False, env=env, capture_output=True)
            problems = check(name, Path(tmp))
        print("%-8s %s" % (name, "ok" if not problems else "FAIL: " + "; ".join(problems)))
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
