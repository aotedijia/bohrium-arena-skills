"""Read material files the case points at: configs, logs, code, data notes, drafts.

Unlike a manuscript reader this must keep line numbers, because every extracted value has to be
traceable to the line it came from. `read_source` returns the text plus a line map so that a value
found by a parser can be reported as `file:line`.
"""
from __future__ import annotations

import re
import subprocess
import zipfile
from pathlib import Path

TAG_RE = re.compile(r"<[^>]+>")
PARA_RE = re.compile(r"</w:p>")
MULTI_NL = re.compile(r"\n{3,}")

CONFIG_SUFFIXES = (".yaml", ".yml", ".json", ".toml", ".ini", ".cfg", ".conf", ".env")
LOG_SUFFIXES = (".log", ".out", ".err", ".jsonl", ".txt~")
CODE_SUFFIXES = (".py", ".sh", ".bash", ".ipynb", ".yaml~")
DATA_SUFFIXES = (".csv", ".tsv", ".json~")
TEXT_SUFFIXES = (".md", ".txt", ".tex", ".markdown", ".docx", ".rst", ".pdf")

SUFFIX_KIND = {}
for _s in CONFIG_SUFFIXES:
    SUFFIX_KIND[_s] = "config"
for _s in LOG_SUFFIXES:
    SUFFIX_KIND[_s] = "log"
for _s in CODE_SUFFIXES:
    SUFFIX_KIND[_s] = "code"
for _s in DATA_SUFFIXES:
    SUFFIX_KIND[_s] = "data"
for _s in TEXT_SUFFIXES:
    SUFFIX_KIND[_s] = "text"

ALL_SUFFIXES = tuple(sorted(SUFFIX_KIND))


def _docx(path):
    with zipfile.ZipFile(str(path)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    xml = PARA_RE.sub("\u0000", xml)
    text = TAG_RE.sub("", xml).replace("\u0000", "\n\n")
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
        text = text.replace(a, b)
    return MULTI_NL.sub("\n\n", text).strip()


def _pdf(path):
    """Extract text from PDF via pdftotext -> pypdf/PyPDF2 -> fitz fallback."""
    try:
        proc = subprocess.run(
            ["pdftotext", str(path), "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout
    except (OSError, subprocess.SubprocessError):
        pass
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            pages = [(page.extract_text() or "") for page in reader.pages]
            text = "\n".join(pages).strip()
            if text:
                return text
        except Exception:
            pass
    try:
        import fitz  # type: ignore
        doc = fitz.open(str(path))
        try:
            pages = [page.get_text("text") or "" for page in doc]
        finally:
            doc.close()
        text = "\n".join(pages).strip()
        if text:
            return text
    except Exception:
        pass
    raise RuntimeError("pdf_extract_failed")


def read_text(path):
    p = Path(path)
    try:
        suf = p.suffix.lower()
        if suf == ".docx":
            return _docx(p), "ok"
        if suf == ".pdf":
            return _pdf(p), "ok"
        return p.read_text(encoding="utf-8-sig"), "ok"
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError, RuntimeError) as exc:
        return "", "error:%s" % exc


def guess_kind(name, text):
    """Suffix first, content second: a .txt may be a training log rather than a draft."""
    suffix = Path(str(name)).suffix.lower()
    kind = SUFFIX_KIND.get(suffix)
    head = (text or "")[:4000]
    if kind in ("log", "text", None):
        if re.search(r"(?m)^\s*\[?(epoch|step|iter)\s*[=: ]\s*\d", head, re.I) or \
           re.search(r"(?m)^\s*\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", head):
            return "log"
    if kind in ("text", None):
        if re.search(r"(?m)^\s*[A-Za-z_][\w.\-]*\s*[:=]\s*\S+\s*$", head) and \
           len(re.findall(r"(?m)^\s*[A-Za-z_][\w.\-]*\s*[:=]", head)) >= 4:
            return "config"
        if re.search(r"(?m)^\s*(def |class |import |from \w+ import)", head):
            return "code"
    return kind or "text"


def read_source(path, base_dir=None):
    p = Path(path)
    if not p.is_absolute() and base_dir:
        p = Path(base_dir) / p
    text, status = read_text(p)
    return {"name": str(path), "path": str(p), "text": text, "status": status,
            "kind": guess_kind(path, text), "lines": text.splitlines()}
