"""Read a manuscript or library that the case points at instead of inlining.

Handles .md/.txt/.tex/.json/.docx/.pdf for the manuscript and .bib/.ris/.json for the library. The
.docx path reads word/document.xml only: paragraphs, no styles, no comments, no footnotes.
"""
from __future__ import annotations

import json
import re
import subprocess
import zipfile
from pathlib import Path

TAG_RE = re.compile(r"<[^>]+>")
PARA_RE = re.compile(r"</w:p>")
MULTI_NL = re.compile(r"\n{3,}")
SUFFIXES = (".md", ".txt", ".tex", ".markdown", ".docx", ".pdf", ".json", ".bib", ".ris", ".nbib", ".enw")


def _docx(path):
    with zipfile.ZipFile(str(path)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    xml = PARA_RE.sub("\u0000", xml)
    text = TAG_RE.sub("", xml).replace("\u0000", "\n\n")
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
        text = text.replace(a, b)
    return MULTI_NL.sub("\n\n", text).strip()


def _pdf(path):
    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return MULTI_NL.sub("\n\n", proc.stdout).strip()
    except (OSError, subprocess.SubprocessError):
        pass
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            pages = [(page.extract_text() or "") for page in reader.pages]
            text = "\n\n".join(p.strip() for p in pages if p.strip())
            if text:
                return MULTI_NL.sub("\n\n", text).strip()
        except Exception:
            pass
    try:
        import fitz  # PyMuPDF

        with fitz.open(str(path)) as doc:
            pages = [page.get_text("text") or "" for page in doc]
        text = "\n\n".join(p.strip() for p in pages if p.strip())
        if text:
            return MULTI_NL.sub("\n\n", text).strip()
    except Exception:
        pass
    raise RuntimeError("PDF extraction unavailable (pdftotext, pypdf, and PyMuPDF failed or missing)")


def read_any(path):
    p = Path(path)
    if not p.exists() or not p.is_file():
        return "", "missing"
    try:
        suffix = p.suffix.lower()
        if suffix == ".docx":
            return _docx(p), "docx"
        if suffix == ".pdf":
            return _pdf(p), "pdf"
        return p.read_text(encoding="utf-8-sig"), suffix.lstrip(".")
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError, RuntimeError) as exc:
        return "", "error:%s" % exc


def find_side_file(case_path, names, suffixes=None, exclude_suffixes=None):
    directory = Path(case_path).parent
    if not directory.is_dir():
        return None
    allowed = tuple(s.lower() for s in (suffixes or SUFFIXES))
    excluded = {s.lower() for s in (exclude_suffixes or ())}
    skip_names = {"case.json", "task.json", "config.json", "manifest.json",
                  "task.md", "task.txt", "intro.json", "intro.template.json"}
    candidates = [
        p for p in directory.iterdir()
        if p.is_file()
        and p.suffix.lower() in allowed
        and p.suffix.lower() not in excluded
        and p.name.lower() not in skip_names
    ]
    named = [p for p in candidates if any(n in p.name.lower() for n in names)]
    pool = named or candidates
    pool.sort(key=lambda p: (-p.stat().st_size, p.name))
    return pool[0] if pool else None
