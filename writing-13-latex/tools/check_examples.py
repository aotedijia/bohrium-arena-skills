"""Run the three demos plus input-shape variants; exit non-zero on any mismatch."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "src" / "cli.py"
PY = sys.executable
CASES = {"broken": "fail", "fixed": "pass", "zh": "warn"}


def run(args):
    return subprocess.run([PY, str(CLI)] + args, capture_output=True, text=True, encoding="utf-8")


def demo(name, expect):
    out = Path(tempfile.mkdtemp(prefix="w13-%s-" % name))
    proc = run(["finish", "--case", str(ROOT / "examples" / name / "case.json"), "--out", str(out)])
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ok = proc.returncode == {"pass": 0, "warn": 1, "fail": 2}[expect] and result["status"] == expect
    detail = "exit=%d status=%s" % (proc.returncode, result["status"])
    problems = []
    for field in ("tex", "build_report", "errors", "fixes", "status"):
        if field not in result["contract_fields"]:
            problems.append("unmapped:%s" % field)
    if problems:
        ok = False
        detail += " " + ",".join(problems)
    print("%-9s %s  %s" % (name, "ok" if ok else "FAIL", detail))
    return ok


def shapes():
    out = Path(tempfile.mkdtemp(prefix="w13-shapes-"))
    tex = (ROOT / "examples" / "fixed" / "main.tex").read_text(encoding="utf-8")
    bib = (ROOT / "examples" / "fixed" / "refs.bib").read_text(encoding="utf-8")
    log = (ROOT / "examples" / "fixed" / "build_log.txt").read_text(encoding="utf-8")
    checks = []

    case = {"case_id": "shape-inline", "tex": tex, "bib": bib, "log": log,
            "output_contract": {"tex": "x", "build_report": "y", "status": "z"}}
    path = out / "case-inline.json"
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    res = run(["finish", "--case", str(path), "--out", str(out / "inline")])
    checks.append(("inline", res.returncode == 0))

    proj = out / "proj"
    proj.mkdir()
    (proj / "paper.tex").write_text(tex, encoding="utf-8")
    (proj / "refs.bib").write_text(bib, encoding="utf-8")
    case = {"case_id": "shape-dir", "project_dir": str(proj),
            "output_contract": {"tex": "x", "status": "z"}}
    path = out / "case-dir.json"
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    res = run(["finish", "--case", str(path), "--out", str(out / "dir")])
    body = json.loads((out / "dir" / "result.json").read_text(encoding="utf-8"))
    checks.append(("dir", res.returncode in (0, 1) and not body["checks"]["failed_blocking"]))

    case = {"case_id": "shape-logonly", "log": log + "\n! Missing $ inserted.\nl.42 x_i\n",
            "output_contract": {"errors": "x", "status": "z"}}
    path = out / "case-log.json"
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    res = run(["finish", "--case", str(path), "--out", str(out / "logonly")])
    body = json.loads((out / "logonly" / "result.json").read_text(encoding="utf-8"))
    checks.append(("log-only", res.returncode == 2 and body["errors"] >= 1))

    res = run(["finish", "--case", str(out / "missing.json"), "--out", str(out / "missing")])
    body = json.loads((out / "missing" / "result.json").read_text(encoding="utf-8"))
    checks.append(("missing-case", res.returncode == 3 and body["status"] == "failed"))

    ok = all(state for _name, state in checks)
    print("%-9s %s  %s" % ("shapes", "ok" if ok else "FAIL",
                           " ".join("%s=%s" % (n, s) for n, s in checks)))
    return ok


def main():
    results = [demo(name, expect) for name, expect in CASES.items()]
    results.append(shapes())
    if not all(results):
        print("\nFAILED")
        return 1
    print("\nall examples ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
