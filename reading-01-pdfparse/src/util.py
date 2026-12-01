"""Small shared helpers: text normalisation, hashing, JSON writing."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_XESC = re.compile(r"_x[0-9A-Fa-f]{4}_")
_LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}


def norm_text(s: str) -> str:
    """Strip PDF control artefacts and expand ligatures, preserving characters."""
    if not s:
        return ""
    s = _XESC.sub("", s)
    s = _CTRL.sub("", s)
    for k, v in _LIGATURES.items():
        s = s.replace(k, v)
    s = s.replace("\u00ad", "")          # soft hyphen
    s = s.replace("\u00a0", " ")         # nbsp
    return unicodedata.normalize("NFC", s)


def sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:16]


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def md_escape(cell: str) -> str:
    c = norm_text(cell).replace("\n", " ").replace("|", "\\|").strip()
    return re.sub(r"\s{2,}", " ", c)
