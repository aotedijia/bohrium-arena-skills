"""Parse a reference library from BibTeX, RIS, CSL-JSON, generic JSON or a plain text list.

Parsing never fills a field from a guess: an entry that cannot be read is returned as an error with
its raw text, and an entry with missing fields keeps them empty and carries a warning.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import model
from util import norm

BIB_TYPES = {
    "article": "article", "book": "book", "inbook": "incollection", "incollection": "incollection",
    "inproceedings": "inproceedings", "conference": "conference", "phdthesis": "thesis",
    "mastersthesis": "thesis", "techreport": "report", "misc": "misc", "online": "web",
    "unpublished": "preprint", "dataset": "dataset",
}
RIS_TYPES = {
    "JOUR": "article", "JFULL": "article", "MGZN": "article", "BOOK": "book", "CHAP": "incollection",
    "CONF": "inproceedings", "CPAPER": "inproceedings", "THES": "thesis", "RPRT": "report",
    "ELEC": "web", "GEN": "misc", "UNPB": "preprint", "DATA": "dataset",
}


def _bib_entries(text):
    """Yield (type, key, body) for each @entry, brace-balanced."""
    i, n = 0, len(text)
    while i < n:
        at = text.find("@", i)
        if at < 0:
            return
        m = re.match(r"@([A-Za-z]+)\s*[{(]", text[at:])
        if not m:
            i = at + 1
            continue
        kind = m.group(1).lower()
        j = at + m.end() - 1
        depth, quote = 0, False
        start = j + 1
        while j < n:
            ch = text[j]
            if ch == '"' and not quote and text[j - 1] != "\\":
                quote = not quote
            elif not quote:
                if ch in "{(":
                    depth += 1
                elif ch in "})":
                    depth -= 1
                    if depth == 0:
                        break
            j += 1
        body = text[start:j]
        i = j + 1
        if kind in ("comment", "string", "preamble"):
            continue
        key, _, rest = body.partition(",")
        yield kind, key.strip(), rest


def _bib_fields(body):
    fields, i, n = {}, 0, len(body)
    while i < n:
        m = re.match(r"\s*,?\s*([A-Za-z][\w\-]*)\s*=\s*", body[i:])
        if not m:
            break
        name = m.group(1).lower()
        i += m.end()
        if i < n and body[i] == "{":
            depth, j = 0, i
            while j < n:
                if body[j] == "{":
                    depth += 1
                elif body[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            value = body[i + 1:j]
            i = j + 1
        elif i < n and body[i] == '"':
            j = i + 1
            while j < n and not (body[j] == '"' and body[j - 1] != "\\"):
                j += 1
            value = body[i + 1:j]
            i = j + 1
        else:
            m2 = re.match(r"([^,}]*)", body[i:])
            value = m2.group(1)
            i += m2.end()
        fields[name] = re.sub(r"\s+", " ", value.replace("\n", " ")).strip()
    return fields


def parse_bibtex(text):
    records, errors = [], []
    for kind, key, body in _bib_entries(text):
        try:
            fields = _bib_fields(body)
        except (IndexError, ValueError) as exc:
            errors.append({"format": "bibtex", "key": key, "error": str(exc)})
            continue
        rec = model.new_record(
            type=BIB_TYPES.get(kind, "misc"),
            title=fields.get("title", ""),
            authors=model.parse_authors(fields.get("author", "")),
            year=fields.get("year", "") or fields.get("date", ""),
            container=fields.get("journal") or fields.get("journaltitle") or fields.get("booktitle", ""),
            volume=fields.get("volume", ""), issue=fields.get("number", ""),
            pages=fields.get("pages", "").replace("--", "-"),
            publisher=fields.get("publisher", ""), place=fields.get("address", ""),
            doi=fields.get("doi", ""), url=fields.get("url", ""),
            isbn=fields.get("isbn", ""), issn=fields.get("issn", ""),
            edition=fields.get("edition", ""), note=fields.get("note", ""),
            abstract=fields.get("abstract", ""),
            keywords=[k.strip() for k in fields.get("keywords", "").split(",") if k.strip()],
            source="bibtex", cite_keys=[key] if key else [],
        )
        records.append(model.finalize(rec, len(records)))
    if not records and text.strip():
        errors.append({"format": "bibtex", "error": "no entry parsed"})
    return records, errors


def parse_ris(text):
    records, errors, current = [], [], {}
    for line in text.splitlines():
        line = line.rstrip()
        m = re.match(r"^([A-Z][A-Z0-9])  -(?:\s(.*))?$", line)
        if not m:
            continue
        tag, value = m.group(1), (m.group(2) or "").strip()
        if tag == "TY":
            current = {"TY": value, "AU": [], "KW": []}
        elif tag == "ER":
            if current:
                records.append(_ris_record(current, len(records)))
                current = {}
        elif current:
            if tag in ("AU", "A1"):
                current["AU"].append(value)
            elif tag == "KW":
                current["KW"].append(value)
            else:
                current.setdefault(tag, value)
    if current and current.get("TY"):
        records.append(_ris_record(current, len(records)))
    if not records and text.strip():
        errors.append({"format": "ris", "error": "no record parsed"})
    return records, errors


def _ris_record(fields, index):
    sp = norm(fields.get("SP", ""))
    ep = norm(fields.get("EP", ""))
    pages = "%s-%s" % (sp, ep) if sp and ep else (sp or "")
    rec = model.new_record(
        type=RIS_TYPES.get(fields.get("TY", "").upper(), "misc"),
        title=fields.get("TI") or fields.get("T1") or "",
        authors=model.parse_authors(fields.get("AU") or []),
        year=fields.get("PY") or fields.get("Y1") or "",
        container=fields.get("JO") or fields.get("JF") or fields.get("T2") or "",
        volume=fields.get("VL", ""), issue=fields.get("IS", ""), pages=pages,
        publisher=fields.get("PB", ""), place=fields.get("CY", ""),
        doi=fields.get("DO", ""), url=fields.get("UR", ""),
        isbn=fields.get("SN", ""), abstract=fields.get("AB", ""),
        keywords=fields.get("KW") or [], note=fields.get("N1", ""),
        source="ris", cite_keys=[fields.get("ID")] if fields.get("ID") else [],
    )
    return model.finalize(rec, index)


def parse_csl(items, source="csl"):
    records = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        issued = item.get("issued") or {}
        parts = (issued.get("date-parts") or [[None]])[0] if isinstance(issued, dict) else []
        year = (str(parts[0]) if parts and parts[0] else str(issued.get("raw", ""))[:4]) if isinstance(issued, dict) else ""
        if not year:
            year = str(item.get("year") or item.get("date") or "")
        authors = item.get("author") or item.get("authors") or item.get("editor") or []
        kw_raw = item.get("keyword") if item.get("keyword") is not None else item.get("keywords")
        if isinstance(kw_raw, str):
            keywords = [k.strip() for k in kw_raw.split(",") if k.strip()]
        elif isinstance(kw_raw, list):
            keywords = [str(k).strip() for k in kw_raw if str(k).strip()]
        else:
            keywords = []
        cite_keys = [str(k) for k in (item.get("id"), item.get("key"), item.get("cite_key")) if k]
        rec = model.new_record(
            type=_csl_type(item.get("type")),
            title=item.get("title", ""),
            authors=model.parse_authors(authors),
            year=year,
            container=(item.get("container-title") or item.get("collection-title")
                       or item.get("journal") or item.get("venue")
                       or item.get("container") or item.get("booktitle") or ""),
            volume=item.get("volume", ""), issue=item.get("issue") or item.get("number", ""),
            pages=item.get("page") or item.get("pages", ""), publisher=item.get("publisher", ""),
            place=item.get("publisher-place") or item.get("address", ""),
            doi=item.get("DOI") or item.get("doi", ""), url=item.get("URL") or item.get("url", ""),
            isbn=item.get("ISBN") or item.get("isbn", ""), issn=item.get("ISSN") or item.get("issn", ""),
            edition=item.get("edition", ""), note=item.get("note", ""),
            abstract=item.get("abstract", ""),
            keywords=keywords,
            source=source, cite_keys=cite_keys,
        )
        records.append(model.finalize(rec, len(records)))
    return records, []


def _csl_type(value):
    return {
        "article-journal": "article", "article": "article", "book": "book", "chapter": "incollection",
        "paper-conference": "inproceedings", "thesis": "thesis", "report": "report",
        "manuscript": "preprint", "dataset": "dataset", "webpage": "web",
    }.get(str(value or "").lower(), "misc")


ENW_TYPES = {
    "journal article": "article", "book": "book", "book section": "incollection",
    "conference paper": "inproceedings", "conference proceedings": "inproceedings",
    "thesis": "thesis", "report": "report", "web page": "web", "dataset": "dataset",
    "preprint": "preprint", "electronic article": "article",
}
ENW_FIELDS = {
    "A": "authors", "AU": "authors", "A1": "authors", "ED": "authors",
    "T": "title", "TI": "title", "T1": "title",
    "J": "container", "JO": "container", "JF": "container", "T2": "container", "B": "container",
    "D": "year", "PY": "year", "Y1": "year", "YR": "year",
    "V": "volume", "VL": "volume", "VO": "volume",
    "N": "issue", "IS": "issue", "M": "issue",
    "P": "pages", "SP": "pages", "OP": "pages_end", "EP": "pages_end",
    "R": "doi", "DO": "doi", "U": "url", "UR": "url",
    "I": "publisher", "PB": "publisher", "C": "place", "CY": "place",
    "@": "isbn", "SN": "isbn", "K": "keywords", "KW": "keywords", "K1": "keywords",
    "X": "abstract", "AB": "abstract", "Z": "note", "N1": "note",
}
MULTI = ("authors", "keywords")


def parse_tagged(text):
    """EndNote (%A ...) and RefWorks/CNKI (A1 ...) tagged exports."""
    records, errors = [], []
    current, last_key = {}, None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            if current:
                records.append(_tagged_record(current, len(records)))
                current, last_key = {}, None
            continue
        m = re.match(r"^(?:%([0-9A-Z@]))\s*(.*)$", line) or re.match(r"^([A-Z][A-Z0-9])\s{1,3}(.*)$", line)
        if not m:
            if last_key and current.get(last_key):
                current[last_key][-1] += " " + line.strip()
            continue
        tag, value = m.group(1), m.group(2).strip()
        if tag == "0" or tag == "RT":
            if current:
                records.append(_tagged_record(current, len(records)))
                current = {}
            current["type"] = value
            last_key = None
            continue
        key = ENW_FIELDS.get(tag)
        if not key:
            last_key = None
            continue
        if key in MULTI:
            current.setdefault(key, []).append(value)
        elif key == "pages_end":
            current["pages"] = (current.get("pages", "") + "-" + value).strip("-")
        else:
            current[key] = value
        last_key = key if key in MULTI else None
    if current:
        records.append(_tagged_record(current, len(records)))
    if not records and text.strip():
        errors.append({"format": "tagged", "error": "no record parsed"})
    return records, errors, "tagged"


def _tagged_record(fields, index):
    pages = norm(fields.get("pages", "")).replace("--", "-")
    rec = model.new_record(
        type=ENW_TYPES.get(norm(fields.get("type", "")).lower(), "misc"),
        title=fields.get("title", ""),
        authors=model.parse_authors(fields.get("authors") or []),
        year=fields.get("year", ""),
        container=fields.get("container", ""),
        volume=fields.get("volume", ""), issue=fields.get("issue", ""), pages=pages,
        publisher=fields.get("publisher", ""), place=fields.get("place", ""),
        doi=fields.get("doi", ""), url=fields.get("url", ""),
        isbn=fields.get("isbn", ""), abstract=fields.get("abstract", ""),
        keywords=fields.get("keywords") or [], note=fields.get("note", ""),
        source="endnote",
    )
    return model.finalize(rec, index)


def parse_text_list(text):
    """Fallback for a plain numbered list; every record is marked as low-confidence."""
    records, errors = [], []
    blocks = re.split(r"\n(?=\s*(?:\[\d+\]|\d+[.)])\s)", text.strip())
    for i, block in enumerate(blocks):
        line = norm(block)
        if len(line) < 20:
            continue
        num = re.match(r"^\s*\[?(\d+)\]?[.)]?\s*", line)
        body = line[num.end():] if num else line
        year = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", body)
        doi = model.norm_doi(body)
        authors_part, _, rest = body.partition(". ")
        rec = model.new_record(
            type="article" if re.search(r"\d+\s*[(:]\s*\d+", body) else "misc",
            title=rest.split(". ")[0] if rest else "",
            authors=model.parse_authors(authors_part.replace(",", ";")),
            year=year.group(1) if year else "", doi=doi, source="text",
            raw=line, note="从纯文本条目解析，字段可能不完整",
            number=int(num.group(1)) if num else None,
        )
        records.append(model.finalize(rec, len(records)))
    if not records:
        errors.append({"format": "text", "error": "no entry parsed"})
    return records, errors


def looks_like(text):
    if re.search(r"@\w+\s*[{(]", text):
        return "bibtex"
    if re.search(r"(?m)^TY  - ", text):
        return "ris"
    if re.search(r"(?m)^%[0-9A-Z@]\s", text) or re.search(r"(?m)^(?:RT|A1|T1|JF|YR)\s{1,3}\S", text):
        return "tagged"
    if text.lstrip().startswith(("[", "{")):
        return "json"
    return "text"


def parse_library(value, base_dir=None):
    """Dispatch on the value shape. Returns (records, errors, format)."""
    if value is None:
        return [], [{"format": "none", "error": "案例未提供文献库"}], "none"
    if isinstance(value, str):
        text = value
        path = Path(value)
        if len(value) < 400 and "\n" not in value.strip():
            candidate = Path(base_dir or ".") / value if base_dir else path
            if candidate.is_file():
                text = candidate.read_text(encoding="utf-8-sig")
            elif path.is_file():
                text = path.read_text(encoding="utf-8-sig")
        fmt = looks_like(text)
        if fmt == "bibtex":
            records, errors = parse_bibtex(text)
            return records, errors, "bibtex"
        if fmt == "ris":
            records, errors = parse_ris(text)
            return records, errors, "ris"
        if fmt == "tagged":
            return parse_tagged(text)
        if fmt == "json":
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                return [], [{"format": "json", "error": str(exc)}], "json"
            return parse_library(data, base_dir)
        records, errors = parse_text_list(text)
        return records, errors, "text"
    if isinstance(value, dict):
        for key in ("references", "items", "records", "entries", "library", "bibliography"):
            if isinstance(value.get(key), list):
                records, errors = parse_csl(value[key], "json")
                return records, errors, "json"
        records, errors = parse_csl([value], "json")
        return records, errors, "json"
    if isinstance(value, list):
        if value and isinstance(value[0], str):
            records, errors = parse_text_list("\n".join(value))
            return records, errors, "text"
        records, errors = parse_csl(value, "json")
        return records, errors, "json"
    return [], [{"format": "unknown", "error": "无法识别的文献库类型: %s" % type(value).__name__}], "unknown"
