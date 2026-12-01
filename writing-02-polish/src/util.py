"""Shared helpers: JSON/JSONL IO, text normalisation, hashing, language detection."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

SPACE_RE = re.compile(r"\s+")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
DASH_RE = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2015]")


def read_json(path):
    """Read JSON tolerating a UTF-8 BOM (Windows editors add one)."""
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=1))


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_text(path):
    return Path(path).read_text(encoding="utf-8-sig")


def read_jsonl(path):
    p = Path(path)
    if not p.exists():
        return []
    rows = []
    for i, line in enumerate(p.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("//") or line.startswith("#"):
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            rows.append({"__parse_error__": "line %d: %s" % (i, exc), "__raw__": line[:200]})
    return rows


def write_jsonl(path, rows):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def norm(text):
    """Collapse whitespace and normalise compatibility forms, for comparison only."""
    if text is None:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    t = DASH_RE.sub("-", t)
    return SPACE_RE.sub(" ", t).strip()


def key(text):
    """Identity key for a surface form: case, hyphen, whitespace and plural insensitive."""
    t = norm(text).lower()
    t = re.sub(r"[-_/]", " ", t)
    t = re.sub(r"[^\w\u4e00-\u9fff ]+", "", t)
    t = SPACE_RE.sub(" ", t).strip()
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def digest(*parts, n=10):
    h = hashlib.sha1("\x1f".join(p or "" for p in parts).encode("utf-8")).hexdigest()
    return h[:n]


def cjk_ratio(text):
    body = [c for c in text if not c.isspace()]
    if not body:
        return 0.0
    return len(CJK_RE.findall(text)) / float(len(body))


def words(text):
    """Word count that treats a CJK character as one word."""
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-\u2019]*", text)) + len(CJK_RE.findall(text))


def truncate(text, limit):
    """Shorten for display without normalising punctuation (full-width marks must survive)."""
    t = SPACE_RE.sub(" ", str(text or "")).strip()
    return t if len(t) <= limit else t[: limit - 1] + "\u2026"


def pct(part, whole):
    return "%.0f%%" % (100.0 * part / whole) if whole else "0%"
