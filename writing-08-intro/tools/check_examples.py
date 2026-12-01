"""Re-run every example and compare with the recorded expected output.

    python tools/check_examples.py            # verify
    python tools/check_examples.py --update   # rewrite expected/ from the current run

Timestamps are dropped before comparison. The exit code is part of the contract: pass/warn = 0,
fail (blocking) = 2, unusable input = 3. A `shapes` block checks case shapes the official inputs may
take (inline structure, style alias, short material), kept out of examples/ to stay inside the file
budget.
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
    ("en", 0, ["introduction.md", "check.json", "result.json"]),
    ("zh", 0, ["introduction.md", "check.json"]),
    ("negative", 2, ["check.json"]),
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
    intro = ROOT / "examples" / name / "intro.json"
    expected_dir = ROOT / "examples" / name / "expected"
    tmp = Path(tempfile.mkdtemp(prefix="intro-%s-" % name))
    try:
        proc = subprocess.run([sys.executable, str(SRC), "finish", "--case", str(case),
                               "--intro", str(intro), "--out", str(tmp)],
                              capture_output=True, text=True, encoding="utf-8")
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


def check_shapes():
    """Structure inline in case.json, style alias, and a short material string."""
    problems = []
    paper = (ROOT / "examples" / "en" / "paper.md").read_text(encoding="utf-8")
    intro = json.loads((ROOT / "examples" / "en" / "intro.json").read_text(encoding="utf-8"))
    lib = (ROOT / "examples" / "zh" / "library.bib").read_text(encoding="utf-8")
    case = {"case_id": "shape-1", "style": "APA（第7版）", "paper": paper,
            "references": lib, "intro": intro}
    tmp = Path(tempfile.mkdtemp(prefix="intro-shape-"))
    try:
        path = tmp / "case.json"
        path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        out = tmp / "out"
        proc = subprocess.run([sys.executable, str(SRC), "finish", "--case", str(path), "--out", str(out)],
                              capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            problems.append("inline-intro exit %d" % proc.returncode)
        else:
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            if (res.get("style") or {}).get("applied") != "apa":
                problems.append("style alias -> %s" % (res.get("style") or {}).get("applied"))
            if not (out / "introduction.md").is_file():
                problems.append("no introduction.md")
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    return problems


def main(argv):
    update = "--update" in argv
    failed = 0
    for name, code, files in DEMOS:
        ok, note = run(name, code, files, update)
        print("%-9s %s%s" % (name, "ok" if update else ("ok" if ok else "FAIL"), "" if ok else "  " + note))
        if not ok:
            failed += 1
    problems = check_shapes()
    print("%-9s %s" % ("shapes", "ok" if not problems else "FAIL  " + "; ".join(problems)))
    if problems:
        failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
