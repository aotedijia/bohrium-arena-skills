"""Re-run every example and compare with the recorded expected output.

    python tools/check_examples.py            # verify
    python tools/check_examples.py --update   # rewrite expected/ from the current run

Exit codes are part of the contract: pass/warn = 0, fail (blocking) = 2, unusable input = 3.
The `shapes` block covers inputs the official cases may take (inline material text, a material
directory, and prepare -> edit elements.json -> finish), kept out of examples/ to limit file count.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "src" / "cli.py"
DEMOS = [
    ("en", 0, ["methods.md", "check.json", "result.json", "gaps.md"]),
    ("zh", 0, ["methods.md", "check.json"]),
    ("negative", 2, ["check.json", "gaps.md"]),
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
    tmp = Path(tempfile.mkdtemp(prefix="methods-%s-" % name))
    try:
        proc = subprocess.run([sys.executable, str(CLI), "finish", "--case", str(case),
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


def check_shapes():
    problems = []
    en = ROOT / "examples" / "en"
    case = json.loads((en / "case.json").read_text(encoding="utf-8"))
    base = Path(tempfile.mkdtemp(prefix="methods-shape-"))
    try:
        # 1. inline material text instead of file paths
        inline = dict(case, case_id="shape-inline")
        for field, fname in (("config", "config.yaml"), ("log", "train_log.txt"),
                             ("code", "run.py"), ("draft", "draft.md")):
            inline[field] = (en / fname).read_text(encoding="utf-8")
        path = base / "inline.json"
        path.write_text(json.dumps(inline, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(CLI), "finish", "--case", str(path),
                               "--out", str(base / "out-inline")],
                              capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            problems.append("inline exit %d" % proc.returncode)
        else:
            res = json.loads((base / "out-inline" / "result.json").read_text(encoding="utf-8"))
            if res.get("status") not in ("pass", "warn"):
                problems.append("inline status %s" % res.get("status"))
            if res.get("counts", {}).get("gaps") != res.get("summary", {}).get("gaps"):
                problems.append("inline gaps mismatch")

        # 2. a directory of materials
        materials = base / "mats"
        materials.mkdir()
        for fname in ("config.yaml", "train_log.txt", "run.py", "draft.md"):
            shutil.copy(str(en / fname), str(materials / fname))
        dircase = {"case_id": "shape-dir", "materials_dir": "mats", "output_contract": {"methods": "x"}}
        dpath = base / "dir.json"
        dpath.write_text(json.dumps(dircase, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(CLI), "finish", "--case", str(dpath),
                               "--out", str(base / "out-dir")],
                              capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            problems.append("dir exit %d" % proc.returncode)

        # 3. prepare -> edit elements.json -> finish
        prep = base / "prep"
        subprocess.run([sys.executable, str(CLI), "prepare", "--case", str(en / "case.json"),
                        "--out", str(prep)], capture_output=True, text=True, encoding="utf-8")
        elements = json.loads((prep / "elements.json").read_text(encoding="utf-8"))
        elements["limitations"] = [{"text": "When the lesion is subpleural the mask under-segments, "
                                            "so the pipeline fails on contact lesions.",
                                    "source": "", "author_confirmed": True}]
        edited = base / "elements.json"
        edited.write_text(json.dumps(elements, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(CLI), "finish", "--case", str(en / "case.json"),
                               "--elements", str(edited), "--out", str(base / "out-edit")],
                              capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            problems.append("elements edit exit %d" % proc.returncode)
        else:
            text = (base / "out-edit" / "methods.md").read_text(encoding="utf-8")
            if "subpleural" not in text:
                problems.append("author-confirmed limitation not rendered")
    finally:
        shutil.rmtree(str(base), ignore_errors=True)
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
