"""Read source text from a side file when the case ships a path instead of inline text.

Text cases normally carry the draft inside case.json. Some harnesses instead point at a file
This module handles the plain formats plus .docx (word/document.xml), which needs only zipfile
and a tag stripper, and .pdf via pdftotext / pypdf / PyMuPDF (fitz) when available.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

SUFFIXES = (".md", ".txt", ".tex", ".markdown", ".docx", ".pdf", ".json")
EXCLUDED_NAMES = {
    "case.json", "task.json", "config.json", "manifest.json",
    "task.md", "task.txt", "readme.md",
}
NAME_HINTS = ("draft", "manuscript", "paper", "abstract", "text", "chapter", "section",
              "\u7a3f", "\u8349\u7a3f", "\u6b63\u6587", "\u7ae0\u8282")
TAG_RE = re.compile(r"<[^>]+>")
PARA_RE = re.compile(r"</w:p>")
MULTI_NL = re.compile(r"\n{3,}")


def _docx(path):
    """Extract paragraph text from word/document.xml, one paragraph per blank-line block."""
    with zipfile.ZipFile(str(path)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    xml = PARA_RE.sub("\u0000", xml)
    text = TAG_RE.sub("", xml).replace("\u0000", "\n\n")
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
        text = text.replace(a, b)
    return MULTI_NL.sub("\n\n", text).strip()


def _pdf(path):
    """Extract text from a PDF using pdftotext, pypdf/PyPDF2, or PyMuPDF (fitz)."""
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", str(path), "-"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                text = proc.stdout.replace("\r\n", "\n").replace("\r", "\n")
                return MULTI_NL.sub("\n\n", text).strip()
        except (OSError, subprocess.SubprocessError):
            pass

    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
            text = "\n\n".join(p for p in pages if p)
            if text.strip():
                return MULTI_NL.sub("\n\n", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
        except Exception:
            pass

    try:
        import fitz  # PyMuPDF
        with fitz.open(str(path)) as doc:
            pages = [(page.get_text("text") or "").strip() for page in doc]
        text = "\n\n".join(p for p in pages if p)
        if text.strip():
            return MULTI_NL.sub("\n\n", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    except Exception:
        pass

    return ""


def read_any(path):
    """Return (text, kind) for a supported file, or ('', reason)."""
    p = Path(path)
    if not p.exists() or not p.is_file():
        return "", "missing"
    suffix = p.suffix.lower()
    try:
        if suffix == ".docx":
            return _docx(p), "docx"
        if suffix == ".pdf":
            text = _pdf(p)
            return (text, "pdf") if text else ("", "pdf_unavailable")
        if suffix == ".json":
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            return _json_text(data), "json"
        return p.read_text(encoding="utf-8-sig"), suffix.lstrip(".")
    except (OSError, zipfile.BadZipFile, json.JSONDecodeError, KeyError, RuntimeError) as exc:
        return "", "error:%s" % exc


def _json_text(data):
    if isinstance(data, str):
        return data
    if isinstance(data, dict):
        for key in ("text", "draft", "content", "body", "manuscript"):
            if isinstance(data.get(key), str):
                return data[key]
        parts = []
        for k, v in data.items():
            if isinstance(v, str) and len(v) > 40:
                parts.append("%s\n\n%s" % (k, v))
        return "\n\n".join(parts)
    if isinstance(data, list):
        return "\n\n".join(x for x in data if isinstance(x, str))
    return ""


def _iter_files(root, max_depth=2):
    """Yield files under root up to max_depth subdirectories (0 = root only)."""
    def _walk_dir(d, depth):
        try:
            entries = sorted(d.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for p in entries:
            if p.is_file():
                yield p
            elif p.is_dir() and depth < max_depth and not p.name.startswith(".") and p.name != "__pycache__":
                yield from _walk_dir(p, depth + 1)

    yield from _walk_dir(root, 0)


def find_side_file(case_path):
    """Look for a plausible draft next to case.json (or up to 2 subdirs deep); prefer draft-like names."""
    case_p = Path(case_path)
    directory = case_p.parent
    if not directory.is_dir():
        return None
    case_resolved = case_p.resolve()
    candidates = [
        p for p in _iter_files(directory, max_depth=2)
        if p.suffix.lower() in SUFFIXES
        and p.name.lower() not in EXCLUDED_NAMES
        and p.resolve() != case_resolved
    ]
    if not candidates:
        return None
    named = [p for p in candidates if any(h in p.name.lower() for h in NAME_HINTS)]
    pool = named or candidates
    pool.sort(key=lambda p: (-p.stat().st_size, p.name))
    return pool[0] if pool else None
