"""Read source text from a side file when the case ships a path instead of inline text.

Text cases normally carry the draft inside case.json. Some harnesses instead point at a file
(`draft.docx`, `manuscript.md`, `section.tex`). This module handles the plain formats plus .docx
(word/document.xml), which needs only zipfile and a tag stripper.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

SUFFIXES = (".md", ".txt", ".tex", ".markdown", ".docx", ".json")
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


def read_any(path):
    """Return (text, kind) for a supported file, or ('', reason)."""
    p = Path(path)
    if not p.exists() or not p.is_file():
        return "", "missing"
    suffix = p.suffix.lower()
    try:
        if suffix == ".docx":
            return _docx(p), "docx"
        if suffix == ".json":
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            return _json_text(data), "json"
        return p.read_text(encoding="utf-8-sig"), suffix.lstrip(".")
    except (OSError, zipfile.BadZipFile, json.JSONDecodeError, KeyError) as exc:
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


def find_side_file(case_path):
    """Look for a plausible draft next to case.json; prefer names that say so."""
    directory = Path(case_path).parent
    if not directory.is_dir():
        return None
    candidates = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES]
    candidates = [p for p in candidates if p.name.lower() not in ("case.json", "task.json",
                                                                 "config.json", "manifest.json")]
    if not candidates:
        return None
    named = [p for p in candidates if any(h in p.name.lower() for h in NAME_HINTS)]
    pool = named or candidates
    pool.sort(key=lambda p: (-p.stat().st_size, p.name))
    return pool[0] if pool else None
