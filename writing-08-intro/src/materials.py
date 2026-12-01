"""Read a manuscript or library that the case points at instead of inlining.

Handles .md/.txt/.tex/.json/.docx for the manuscript and .bib/.ris/.json for the library. The
.docx path reads word/document.xml only: paragraphs, no styles, no comments, no footnotes.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

TAG_RE = re.compile(r"<[^>]+>")
PARA_RE = re.compile(r"</w:p>")
MULTI_NL = re.compile(r"\n{3,}")
SUFFIXES = (".md", ".txt", ".tex", ".markdown", ".docx", ".json", ".bib", ".ris", ".nbib", ".enw")


def _docx(path):
    with zipfile.ZipFile(str(path)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    xml = PARA_RE.sub("\u0000", xml)
    text = TAG_RE.sub("", xml).replace("\u0000", "\n\n")
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
        text = text.replace(a, b)
    return MULTI_NL.sub("\n\n", text).strip()


def read_any(path):
    p = Path(path)
    if not p.exists() or not p.is_file():
        return "", "missing"
    try:
        if p.suffix.lower() == ".docx":
            return _docx(p), "docx"
        return p.read_text(encoding="utf-8-sig"), p.suffix.lstrip(".")
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
        return "", "error:%s" % exc


def find_side_file(case_path, names):
    directory = Path(case_path).parent
    if not directory.is_dir():
        return None
    candidates = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES]
    candidates = [p for p in candidates if p.name.lower() not in
                  ("case.json", "task.json", "config.json", "manifest.json")]
    named = [p for p in candidates if any(n in p.name.lower() for n in names)]
    pool = named or candidates
    pool.sort(key=lambda p: (-p.stat().st_size, p.name))
    return pool[0] if pool else None
