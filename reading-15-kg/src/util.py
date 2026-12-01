"""Small shared helpers: JSON IO, text normalisation, stable hashing, substring checks."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

SPACE_RE = re.compile(r"\s+")
PUNCT_RE = re.compile(r"[\u2018\u2019\u201c\u201d\u2013\u2014\uff0c\u3002\uff1b\uff1a\uff08\uff09]")


def read_json(path: str | Path) -> dict | list:
    """Read JSON tolerating a UTF-8 BOM (Windows editors add one)."""
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path: str | Path, obj) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def read_jsonl(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    rows = []
    for i, line in enumerate(p.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            rows.append({"__parse_error__": f"line {i}: {exc}", "__raw__": line[:200]})
    return rows


def norm(text: str) -> str:
    """Collapse whitespace and normalise punctuation widths, for substring comparison."""
    if text is None:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    t = PUNCT_RE.sub(lambda m: m.group(0), t)
    return SPACE_RE.sub(" ", t).strip()


def contains(haystack: str, needle: str) -> bool:
    return norm(needle).lower() in norm(haystack).lower()


def key(text: str) -> str:
    """Identity key for a surface form: case, hyphen, whitespace and plural insensitive."""
    t = norm(text).lower()
    t = re.sub(r"[\u2010-\u2015\-_/]", " ", t)
    t = re.sub(r"[^\w\u4e00-\u9fff ]+", "", t)
    t = SPACE_RE.sub(" ", t).strip()
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def digest(*parts: str, n: int = 10) -> str:
    h = hashlib.sha1("\x1f".join(p or "" for p in parts).encode("utf-8")).hexdigest()
    return h[:n]


def slug(text: str, fallback: str = "x") -> str:
    t = re.sub(r"[^a-z0-9]+", "-", norm(text).lower()).strip("-")
    return t[:40] or fallback


def truncate(text: str, limit: int) -> str:
    text = norm(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def pct(part: int, whole: int) -> str:
    return f"{(100.0 * part / whole):.0f}%" if whole else "0%"
