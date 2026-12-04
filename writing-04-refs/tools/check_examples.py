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
    # 1. Duplicate before cited numbers (post-dedupe index shift regression)
    with tempfile.TemporaryDirectory(prefix="refs-shapes-") as tmp:
        dup_bib = """@article{A2020,
  author = {Alpha, Ann}, title = {First paper}, journal = {J1}, year = {2020}, doi = {10.1000/dup1}
}
@article{A2020dup,
  author = {Alpha, Ann}, title = {First paper duplicate}, journal = {J1}, year = {2020}, doi = {10.1000/dup1}
}
@article{B2021,
  author = {Beta, Bob}, title = {Target third paper}, journal = {J2}, year = {2021}, doi = {10.1000/b2021}
}
@article{C2022,
  author = {Gamma, Carol}, title = {Target fourth paper}, journal = {J3}, year = {2022}, doi = {10.1000/c2022}
}
"""
        code, out, res = _run_case({
            "case_id": "dup-shift", "style": "gbt7714",
            "manuscript": "第三篇文献提出了方法[3]。第四篇文献给出了验证[4]。\n",
            "references": dup_bib,
        }, tmp)
        if code != 0:
            problems.append("dup-shift exit %d" % code)
        else:
            bib_txt = (out / "bibliography.md").read_text(encoding="utf-8")
            chk = json.loads((out / "check.json").read_text(encoding="utf-8"))
            if "Target third paper" not in bib_txt or "Target fourth paper" not in bib_txt:
                problems.append("dup-shift resolved wrong records")
            if (res.get("summary") or {}).get("missing") != 0:
                problems.append("dup-shift unexpected missing")
            unit_ids = {c["unit_id"] for c in chk.get("claims") or []}
            if len(unit_ids) < 2:
                problems.append("zh-sentence-split did not separate sentences: %s" % sorted(unit_ids))
    # 2. Trailing ## 参考文献 exclusion + embedded references fallback
    with tempfile.TemporaryDirectory(prefix="refs-shapes-") as tmp:
        ms_with_refs = (
            "# 正文\n\n免疫微环境影响预后[2]。该发现在队列中得到验证[1]。\n\n"
            "## 参考文献\n\n"
            "[1] ZHANG W, CHEN Y. Immune microenvironment of liver cancer[J]. Hepatology, 2020, 42(1): 1-9.\n"
            "[2] SMITH J. Immune profiling in liver cancer[J]. Hepatology, 2020, 72(2): 10-20.\n"
            "[3] LEE K. Unused trailing entry[J]. Gut, 2019, 68(3): 100-110.\n"
        )
        code, _out, res = _run_case({
            "case_id": "trailing-refs-sep", "style": "gbt7714",
            "manuscript": ms_with_refs, "references": BIB + "\n" + "@article{S2020, author={Smith, John}, title={Immune profiling in liver cancer}, journal={Hepatology}, year={2020}}\n",
        }, tmp)
        if code != 0 or (res.get("summary") or {}).get("occurrences") != 2:
            problems.append("trailing-refs-sep code=%d occ=%s" % (code, (res.get("summary") or {}).get("occurrences")))
        code2, out2, res2 = _run_case({
            "case_id": "trailing-refs-embedded", "style": "gbt7714",
            "manuscript": ms_with_refs,
        }, tmp)
        if code2 != 0 or (res2.get("summary") or {}).get("occurrences") != 2:
            problems.append("trailing-refs-embedded code=%d occ=%s" % (code2, (res2.get("summary") or {}).get("occurrences")))
        elif "[J]" not in (out2 / "bibliography.md").read_text(encoding="utf-8"):
            problems.append("trailing-refs-embedded missing [J] in bibliography")
    # 3. Multi-file library list
    with tempfile.TemporaryDirectory(prefix="refs-shapes-") as tmp:
        cnki_txt = (
            "RT 期刊\nA1 张三\nT1 肝癌免疫微环境分析\nJF 中华肿瘤杂志\nYR 2021\nVO 43\nIS 2\nSP 88\nEP 95\n"
        )
        code, out, res = _run_case(
            {"case_id": "multi-lib", "style": "gbt7714",
             "manuscript": "国外研究显示[1]，国内队列同样证实[2]。\n",
             "references": ["wos.ris", "cnki.txt"]},
            tmp,
            extra_files={"wos.ris": RIS, "cnki.txt": cnki_txt},
        )
        if code != 0 or (res.get("summary") or {}).get("records") != 2 or (res.get("summary") or {}).get("missing") != 0:
            problems.append("multi-lib code=%d summary=%s" % (code, res.get("summary")))
    # 4. Numeric <-> APA conversion + non-citation parenthetical filter
    with tempfile.TemporaryDirectory(prefix="refs-shapes-") as tmp:
        code, out, res = _run_case({
            "case_id": "num-to-apa", "style": "apa",
            "manuscript": "Profiling predicts outcome (e.g., 2019-2021) as shown in (Figure 1, 2020) [1].\n",
            "references": RIS,
        }, tmp)
        ms = (out / "manuscript.md").read_text(encoding="utf-8") if (out / "manuscript.md").is_file() else ""
        if code != 0 or "(Smith, 2020)" not in ms or (res.get("summary") or {}).get("missing") != 0:
            problems.append("num-to-apa code=%d ms=%r summary=%s" % (code, ms[:120], res.get("summary")))
    with tempfile.TemporaryDirectory(prefix="refs-shapes-") as tmp:
        code, out, res = _run_case({
            "case_id": "apa-to-num", "style": "gbt7714",
            "manuscript": "Immune profiling predicts outcome (Smith, 2020).\n",
            "references": RIS,
        }, tmp)
        ms = (out / "manuscript.md").read_text(encoding="utf-8") if (out / "manuscript.md").is_file() else ""
        if code != 0 or "[1]" not in ms or "(Smith, 2020)" in ms:
            problems.append("apa-to-num code=%d ms=%r" % (code, ms[:120]))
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
    if not case.is_file():
        alt = sorted((ROOT / "examples" / name).glob("case*.json"))
        if alt:
            case = alt[0]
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
