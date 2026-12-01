"""Bibliographic record model: one shape for every input format.

Everything downstream (dedupe, citation resolution, formatting, checks) reads this shape, so a
BibTeX entry, a RIS record and a hand-written CSL item become comparable. Fields that the source
did not provide stay empty; nothing is guessed to fill a gap.
"""
from __future__ import annotations

import re
import unicodedata

from util import digest, has_cjk, norm

TYPES = {
    "article", "book", "incollection", "inproceedings", "conference", "thesis", "report",
    "preprint", "dataset", "web", "misc",
}
FIELD_DEFAULTS = {
    "id": "", "type": "misc", "title": "", "authors": [], "year": "", "container": "",
    "volume": "", "issue": "", "pages": "", "publisher": "", "place": "", "doi": "", "url": "",
    "isbn": "", "issn": "", "edition": "", "note": "", "abstract": "", "keywords": [],
    "language": "", "source": "", "cite_keys": [], "raw": "", "warnings": [], "number": None,
}

INITIALS = re.compile(r"^(?:[A-Z]\.?\s*){1,3}$")
CJK_NAME = re.compile(r"^[\u4e00-\u9fff\u00b7\s]+$")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.I)
YEAR_RE = re.compile(r"(1[5-9]\d{2}|20\d{2})")


def norm_doi(value):
    s = norm(value).lower()
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", s)
    m = DOI_RE.search(s)
    return m.group(0).rstrip(".,;)") if m else ""


def norm_title(value):
    """Comparison form: case, punctuation, braces and spacing removed."""
    t = norm(value)
    t = re.sub(r"[{}]", "", t)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower()
    t = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def title_tokens(value):
    return [t for t in norm_title(value).split() if len(t) > 1]


def split_name(raw):
    """Parse one personal name into family/given. Returns a dict; never raises."""
    s = norm(raw).strip(" ,;")
    s = re.sub(r"^\{|\}$", "", s)
    if not s:
        return {"family": "", "given": "", "literal": ""}
    if CJK_NAME.match(s):
        return {"family": "", "given": "", "literal": s}
    if "," in s:
        family, _, given = s.partition(",")
        return {"family": family.strip(), "given": given.strip(), "literal": ""}
    tokens = s.split()
    if len(tokens) == 1:
        return {"family": tokens[0], "given": "", "literal": ""}
    if INITIALS.match(tokens[-1]):
        return {"family": " ".join(tokens[:-1]), "given": tokens[-1], "literal": ""}
    return {"family": tokens[-1], "given": " ".join(tokens[:-1]), "literal": ""}


def parse_authors(value):
    """Accept 'A and B', 'A; B', 'A, B.' or a list of strings / CSL dicts."""
    if not value:
        return []
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, dict):
                out.append({
                    "family": norm(item.get("family") or item.get("last") or ""),
                    "given": norm(item.get("given") or item.get("first") or ""),
                    "literal": norm(item.get("literal") or item.get("name") or ""),
                })
            elif isinstance(item, str) and item.strip():
                out.append(split_name(item))
        return [a for a in out if a["family"] or a["literal"]]
    text = norm(value)
    if " and " in text:
        parts = re.split(r"\s+and\s+", text)
    elif ";" in text:
        parts = [p for p in text.split(";") if p.strip()]
    else:
        parts = [text]
    return [split_name(p) for p in parts if p.strip()]


def family_of(author):
    return author.get("family") or author.get("literal") or ""


def surname(record):
    for author in record.get("authors") or []:
        name = family_of(author)
        if name:
            return name
    return ""


def year_of(record):
    m = YEAR_RE.search(str(record.get("year") or ""))
    return m.group(1) if m else ""


def new_record(**kwargs):
    rec = dict(FIELD_DEFAULTS)
    rec["authors"] = []
    rec["keywords"] = []
    rec["cite_keys"] = []
    rec["warnings"] = []
    for key, value in kwargs.items():
        if key in rec:
            rec[key] = value
    return rec


def finalize(rec, index=0):
    """Normalise fields, derive a citation key, and record why a field is missing."""
    rec["title"] = norm(rec.get("title"))
    rec["container"] = norm(rec.get("container"))
    rec["doi"] = norm_doi(rec.get("doi"))
    rec["year"] = year_of(rec)
    rec["pages"] = norm(rec.get("pages")).replace("\u2013", "-").replace("\u2014", "-")
    rec["volume"] = norm(rec.get("volume"))
    rec["issue"] = norm(rec.get("issue"))
    if isinstance(rec.get("authors"), str):
        rec["authors"] = parse_authors(rec["authors"])
    rec["language"] = rec.get("language") or ("zh" if has_cjk(rec["title"]) else "en")
    rec["type"] = rec.get("type") if rec.get("type") in TYPES else "misc"
    if not rec.get("id"):
        rec["id"] = "r%03d" % (index + 1)
    if not rec.get("key"):
        rec["key"] = make_key(rec)

    warnings = list(rec.get("warnings") or [])
    for field, label in (("title", "缺题名"), ("authors", "缺作者"), ("year", "缺年份")):
        value = rec.get(field)
        if not value:
            warnings.append(label)
    if rec["type"] in ("article", "inproceedings") and not rec["container"]:
        warnings.append("缺刊名/会议名")
    if not rec["doi"]:
        warnings.append("缺 DOI")
    rec["warnings"] = sorted(set(warnings))
    return rec


def make_key(rec):
    fam = re.sub(r"[^A-Za-z]", "", family_of(rec["authors"][0]) if rec.get("authors") else "") or "anon"
    year = year_of(rec) or "nd"
    word = ""
    for token in re.findall(r"[A-Za-z]+", rec.get("title") or ""):
        if len(token) > 3 and token.lower() not in ("with", "from", "that", "this", "using"):
            word = token.lower()
            break
    return "%s%s%s" % (fam.lower(), year, word)


def fingerprint(rec):
    return digest(norm_title(rec.get("title")), rec.get("doi") or "", str(rec.get("year") or ""))


def authors_text(rec, limit=3, etal="et al."):
    names = [family_of(a) for a in rec.get("authors") or []]
    names = [n for n in names if n]
    if not names:
        return ""
    if len(names) <= limit:
        return ", ".join(names)
    return ", ".join(names[:limit]) + " " + etal
