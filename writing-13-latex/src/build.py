"""Compile the project when a TeX distribution is present.

The pass loop is the point: bibliography needs bibtex between two runs, and cross-references need one
more run after that. The build stops when the .aux stops changing, and records every command it ran
so someone else can repeat it.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import time
from pathlib import Path

CANDIDATES = ("latexmk", "pdflatex", "xelatex", "lualatex")
DEFAULT_TIMEOUT = 240
# TeX is often installed outside PATH in the evaluation image; look where TeX Live keeps binaries.
GLOBS = ("/usr/local/texlive/*/bin/*/pdflatex", "/usr/local/texlive/*/bin/*/latexmk",
         "/usr/share/texlive/*/bin/*/pdflatex", "/opt/texlive/*/bin/*/pdflatex",
         "/usr/local/bin/pdflatex", "/opt/homebrew/bin/pdflatex",
         "/Library/TeX/texbin/pdflatex", "/Library/TeX/texbin/latexmk")


def detect(requested=None, prefer=None):
    """Find a compiler: explicit flag, TEX_COMPILER, PATH, then common TeX Live locations.

    `prefer` puts a specific engine first: ctex documents need xelatex/lualatex because pdflatex
    cannot handle their fonts and Unicode input.
    """
    for candidate in (requested, os.environ.get("TEX_COMPILER")):
        if not candidate:
            continue
        path = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        if path:
            return {"name": Path(candidate).stem, "path": path, "explicit": True}
    order = list(CANDIDATES)
    if prefer and prefer in order:
        order.remove(prefer)
        order.insert(0, prefer)
    for name in order:
        path = shutil.which(name)
        if path:
            return {"name": name, "path": path, "explicit": False}
    for engine in ([prefer] if prefer else []) + list(CANDIDATES):
        for pattern in GLOBS:
            for hit in sorted(Path("/").glob(pattern.lstrip("/"))):
                if hit.is_file() and hit.stem == engine:
                    return {"name": hit.stem, "path": str(hit), "explicit": False, "found_by": "glob"}
    return None


def _run(cmd, cwd, timeout, log):
    env = dict(os.environ)
    env.setdefault("TEXMFVAR", str(Path(cwd) / ".texmf-var"))
    started = time.time()
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env)
        code = proc.returncode
        out = (proc.stdout or "") + (proc.stderr or "")
    except FileNotFoundError:
        code, out = 127, "command not found: %s" % cmd[0]
    except subprocess.TimeoutExpired:
        code, out = 124, "timeout after %ss" % timeout
    log.append({"command": " ".join(cmd), "exit": code, "seconds": round(time.time() - started, 2),
                "tail": out.strip().splitlines()[-3:]})
    return code


def _engine_chain(found):
    """The detected engine first, then any other engine on this machine, so a broken engine or a
    font/encoding problem in one can be retried with another before giving up."""
    chain = [found]
    for name in CANDIDATES:
        if name == found["name"]:
            continue
        path = shutil.which(name)
        if path:
            chain.append({"name": name, "path": path, "explicit": False})
    return chain[:3]


def _aux_signature(build_dir):
    aux = Path(build_dir) / "main.aux"
    if not aux.is_file():
        return ""
    return hashlib.sha256(aux.read_bytes()).hexdigest()[:16]


def build(project_dir, main_name, out_dir, compiler=None, max_passes=4, timeout=DEFAULT_TIMEOUT,
          prefer=None):
    """Return a build record: commands, passes, log text, and whether it converged."""
    found = detect(compiler, prefer=prefer)
    record = {"available": bool(found), "compiler": found, "main": main_name, "commands": [],
              "passes": 0, "converged": False, "pdf": None, "log_text": "", "exit_codes": [],
              "seconds": 0.0, "notes": []}
    if not found:
        record["notes"].append("环境中未找到 TeX 编译器（latexmk/pdflatex/xelatex/lualatex），"
                               "本次只做静态检查与已有 .log 分析")
        return record

    project_dir = Path(project_dir)
    build_dir = Path(out_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    pdf = build_dir / (Path(main_name).stem + ".pdf")
    for engine in _engine_chain(found):
        name = engine["name"]
        if name == "latexmk":
            code = _run([engine["path"], "-pdf", "-interaction=nonstopmode", "-file-line-error",
                         "-silent", "-outdir=%s" % str(build_dir), main_name], project_dir, timeout,
                        record["commands"])
            record["exit_codes"].append(code)
            record["passes"] = 1
            record["converged"] = code == 0
        else:
            base = [engine["path"], "-interaction=nonstopmode", "-file-line-error",
                    "-output-directory=%s" % str(build_dir), main_name]
            previous, stable = None, 0
            for i in range(1, max_passes + 1):
                code = _run(base, project_dir, timeout, record["commands"])
                record["exit_codes"].append(code)
                record["passes"] = i
                aux = build_dir / "main.aux"
                if i == 1 and aux.is_file() and "\\citation" in aux.read_text(encoding="utf-8", errors="replace"):
                    bib = list(project_dir.glob("*.bib"))
                    if bib:
                        bibtex = shutil.which("bibtex")
                        if bibtex:
                            code_bib = _run([bibtex, "main"], build_dir, 120, record["commands"])
                            record["commands"][-1]["kind"] = "bibtex"
                            record["notes"].append("运行 bibtex 生成 .bbl（exit=%s）" % code_bib)
                        else:
                            record["notes"].append("检测到 \\citation 但未找到 bibtex，参考文献可能为空")
                signature = _aux_signature(build_dir)
                if signature and signature == previous:
                    stable += 1
                previous = signature
                if stable >= 1 and code == 0:
                    record["converged"] = True
                    break
        record["compiler"] = engine
        if pdf.is_file() and pdf.stat().st_size > 1500:
            break
        remaining = [e["name"] for e in _engine_chain(found) if e is not engine]
        if remaining:
            record["notes"].append("%s 未产出有效 PDF，改用 %s 重试" % (name, remaining[0]))
    log_path = build_dir / (Path(main_name).stem + ".log")
    if log_path.is_file():
        record["log_text"] = log_path.read_text(encoding="utf-8", errors="replace")
    pdf = build_dir / (Path(main_name).stem + ".pdf")
    if pdf.is_file():
        record["pdf"] = str(pdf)
        size = pdf.stat().st_size
        record["pdf_bytes"] = size
        if size < 1500:
            record["notes"].append("PDF 只有 %d 字节，可能是空文档" % size)
    record["seconds"] = round(time.time() - started, 2)
    if not record["converged"]:
        record["notes"].append("编译未收敛：检查是否还需要一轮，或存在未解决错误")
    return record
