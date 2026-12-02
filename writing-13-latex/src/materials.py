"""Read a LaTeX project: main file, included files, bibliography, class files, logs and figures."""
from __future__ import annotations

import re
from pathlib import Path

TEXT_SUFFIXES = (".tex", ".bib", ".cls", ".sty", ".bst", ".txt", ".md", ".json", ".yaml", ".yml",
                 ".cfg", ".toml", ".csv", ".docx")
BINARY_SUFFIXES = (".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg")
ALL_SUFFIXES = TEXT_SUFFIXES + BINARY_SUFFIXES


def read_text(path):
    p = Path(path)
    try:
        if p.suffix.lower() == ".docx":
            import zipfile

            with zipfile.ZipFile(str(p)) as zf:
                xml = zf.read("word/document.xml").decode("utf-8", "replace")
            xml = re.sub(r"</w:p>", "\n\n", xml)
            text = re.sub(r"<[^>]+>", "", xml)
            for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"')):
                text = text.replace(a, b)
            return re.sub(r"\n{3,}", "\n\n", text).strip(), "ok"
        return p.read_text(encoding="utf-8-sig", errors="replace"), "ok"
    except OSError as exc:
        return "", "error:%s" % exc


def guess_kind(name, text):
    suffix = Path(str(name)).suffix.lower()
    if suffix == ".tex":
        return "tex"
    if suffix == ".bib":
        return "bib"
    if suffix in (".cls", ".sty", ".bst"):
        return "class"
    if suffix in (".log",):
        return "log"
    if suffix in BINARY_SUFFIXES:
        return "binary"
    head = (text or "")[:3000]
    if re.search(r"(?m)^\s*\\documentclass", head):
        return "tex"
    if re.search(r"(?m)^\s*@\w+\{", head):
        return "bib"
    if re.search(r"(?m)^(?:This is |LaTeX Warning:|! )", head):
        return "log"
    return "text"


def read_source(path, base_dir=None):
    p = Path(path)
    if not p.is_absolute() and base_dir:
        p = Path(base_dir) / p
    if p.suffix.lower() in BINARY_SUFFIXES and p.is_file():
        return {"name": str(path), "path": str(p), "text": "", "kind": "binary",
                "status": "ok", "lines": [], "size": p.stat().st_size}
    text, status = read_text(p)
    return {"name": str(path), "path": str(p), "text": text, "kind": guess_kind(path, text),
            "status": status, "lines": text.splitlines()}
