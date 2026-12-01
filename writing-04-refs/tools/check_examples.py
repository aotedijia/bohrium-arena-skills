"""Re-run every example and compare with the recorded expected output.

    python tools/check_examples.py            # verify
    python tools/check_examples.py --update   # rewrite expected/ from the current run

Timestamps are dropped before comparison, so a run on another day still matches. The exit code of
each demo is part of the contract: warn/pass = 0, fail = 2, unusable input = 3.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "cli.py"
DEMOS = [
    ("numeric", 0, ["manuscript.md", "bibliography.md", "changes.csv", "check.json", "result.json"]),
    ("apa", 0, ["manuscript.md", "bibliography.md", "check.json"]),
    ("endnote", 0, ["manuscript.md", "check.json"]),
    ("negative", 2, ["manuscript.md", "check.json"]),
    ("edge", 3, ["result.json"]),
]
STRIP = ("generated_at",)


def normalise(path):
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for key in STRIP:
                data.pop(key, None)
        return json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True)
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").rstrip() + "\n"


def run(name, expected_code, files, update):
    case = ROOT / "examples" / name / "case.json"
    expected_dir = ROOT / "examples" / name / "expected"
    tmp = Path(tempfile.mkdtemp(prefix="refs-%s-" % name))
    try:
        proc = subprocess.run([sys.executable, str(SRC), "finish", "--case", str(case),
                               "--out", str(tmp)], capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != expected_code:
            return False, "exit %d != %d\n%s" % (proc.returncode, expected_code, proc.stderr[-600:])
        problems = []
        for fname in files:
            produced = tmp / fname
            if not produced.is_file():
                problems.append("missing " + fname)
                continue
            recorded = expected_dir / fname
            if update:
                expected_dir.mkdir(parents=True, exist_ok=True)
                with open(str(recorded), "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(normalise(produced))
                continue
            if not recorded.is_file():
                problems.append("no expected " + fname)
            elif normalise(produced) != normalise(recorded):
                problems.append("differs " + fname)
        return (not problems), "; ".join(problems)
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)


def main(argv):
    update = "--update" in argv
    failed = 0
    for name, code, files in DEMOS:
        ok, note = run(name, code, files, update)
        print("%-9s %s%s" % (name, "ok" if update else ("ok" if ok else "FAIL"), "" if ok else "  " + note))
        if not ok:
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
