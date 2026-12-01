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
import zipfile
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

BIB = """@article{Zhang2020,
  author = {Zhang, Wei and Chen, Yu},
  title = {Immune microenvironment of liver cancer},
  journal = {Hepatology},
  year = {2020}, volume = {42}, number = {1}, pages = {1--9}
}
"""
RIS = """TY  - JOUR
AU  - Smith, John
TI  - Immune profiling in liver cancer
JO  - Hepatology
PY  - 2020
VL  - 72
SP  - 1
EP  - 9
ER  - 
"""


def _run_case(case, tmp, extra_files=None):
    for name, content in (extra_files or {}).items():
        (Path(tmp) / name).write_text(content, encoding="utf-8")
    case_path = Path(tmp) / "case.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    out = Path(tmp) / "out"
    proc = subprocess.run([sys.executable, str(SRC), "finish", "--case", str(case_path),
                           "--out", str(out)], capture_output=True, text=True, encoding="utf-8")
    result = {}
    if (out / "result.json").is_file():
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    return proc.returncode, out, result


def check_shapes():
    """Case shapes the official inputs may take, kept out of examples/ to stay inside the file budget."""
    problems = []
    with tempfile.TemporaryDirectory(prefix="refs-shapes-") as tmp:
        code, _out, _res = _run_case({"case_id": "short", "manuscript": "Immune profiling predicts outcome [1].\n",
                                      "references": RIS}, tmp)
        if code != 0:
            problems.append("short-manuscript exit %d" % code)
    with tempfile.TemporaryDirectory(prefix="refs-shapes-") as tmp:
        doc = ("<?xml version='1.0' encoding='UTF-8'?><w:document xmlns:w='http://schemas.openxmlformats.org/"
               "wordprocessingml/2006/main'><w:body><w:p><w:r><w:t>Immune profiling predicts outcome [1]."
               "</w:t></w:r></w:p></w:body></w:document>")
        with zipfile.ZipFile(str(Path(tmp) / "manuscript.docx"), "w") as zf:
            zf.writestr("word/document.xml", doc)
        code, out, _res = _run_case({"case_id": "docx", "manuscript": "manuscript.docx",
                                     "references": BIB}, tmp)
        if code != 0:
            problems.append("docx exit %d" % code)
        elif "Immune profiling" not in (out / "manuscript.md").read_text(encoding="utf-8"):
            problems.append("docx text not carried over")
    with tempfile.TemporaryDirectory(prefix="refs-shapes-") as tmp:
        code, _out, res = _run_case({"case_id": "style", "style": "APA（第7版）",
                                     "manuscript": "Immune profiling predicts outcome (Smith, 2020).\n",
                                     "references": RIS}, tmp)
        if code != 0:
            problems.append("style-alias exit %d" % code)
        elif (res.get("style") or {}).get("applied") != "apa":
            problems.append("style-alias applied %s" % (res.get("style") or {}).get("applied"))
    return problems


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
    problems = check_shapes()
    print("%-9s %s" % ("shapes", "ok" if not problems else "FAIL  " + "; ".join(problems)))
    if problems:
        failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
