"""Parse a reference library from BibTeX, RIS, CSL-JSON, generic JSON or a plain text list.

Parsing never fills a field from a guess: an entry that cannot be read is returned as an error with
its raw text, and an entry with missing fields keeps them empty and carries a warning.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import materials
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
        m = re.match(r"^([A-Z][A-Z0-9])\s+-(?:\s+(.*))?$", line)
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
        year = str(parts[0]) if parts and parts[0] else str(issued.get("raw", ""))[:4]
        authors = item.get("author") or item.get("editor") or []
        rec = model.new_record(
            type=_csl_type(item.get("type")),
            title=item.get("title", ""),
            authors=model.parse_authors(authors if isinstance(authors, list) else []),
            year=year,
            container=item.get("container-title") or item.get("collection-title", ""),
            volume=item.get("volume", ""), issue=item.get("issue", ""),
            pages=item.get("page", ""), publisher=item.get("publisher", ""),
            place=item.get("publisher-place", ""),
            doi=item.get("DOI", ""), url=item.get("URL", ""),
            isbn=item.get("ISBN", ""), issn=item.get("ISSN", ""),
            edition=item.get("edition", ""), note=item.get("note", ""),
            abstract=item.get("abstract", ""),
            keywords=item.get("keyword", []).split(",") if isinstance(item.get("keyword"), str) else [],
            source=source, cite_keys=[item.get("id")] if item.get("id") else [],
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
    "期刊": "article", "期刊论文": "article", "学位论文": "thesis", "硕博论文": "thesis",
    "硕士论文": "thesis", "博士论文": "thesis", "会议": "inproceedings", "会议论文": "inproceedings",
    "专著": "book", "图书": "book", "书籍": "book", "报纸": "article", "标准": "report",
    "报告": "report", "科技报告": "report", "专利": "misc", "年鉴": "book",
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


GBT_MARK_TYPE = {
    "J": "article", "M": "book", "C": "inproceedings", "D": "thesis", "R": "report",
    "S": "report", "P": "misc", "N": "article", "EB": "web", "DB": "dataset", "Z": "misc",
}
GBT_MARK_RE = re.compile(r"\[(J|M|C|D|R|S|P|N|EB|DB|Z)(?:/[A-Z]{2})?\]")
DOI_STRIP_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi\s*[:：]\s*)?10\.\d{4,9}/\S+", re.I)


def parse_text_list(text):
    """Fallback for a plain numbered list; every record is marked as low-confidence."""
    records, errors = [], []
    blocks = re.split(r"\n(?=\s*(?:\[\d+\]|\d+[.)])\s*)", text.strip())
    for block in blocks:
        line = norm(block)
        if len(line) < 15:
            continue
        num = re.match(r"^\s*\[?(\d+)\]?[.)]?\s*", line)
        body = line[num.end():] if num else line
        doi = model.norm_doi(body)
        body_no_doi = DOI_STRIP_RE.sub("", body).strip(" .。;")

        rec_type = "misc"
        authors_part, title, tail = "", "", ""
        mark_m = GBT_MARK_RE.search(body_no_doi)
        if mark_m:
            rec_type = GBT_MARK_TYPE.get(mark_m.group(1), "misc")
            head = body_no_doi[:mark_m.start()].strip()
            tail = body_no_doi[mark_m.end():].strip(" .。;")
            split_m = re.search(r"[.\u3002]\s*", head)
            if split_m:
                authors_part = head[:split_m.start()].strip()
                title = head[split_m.end():].strip()
            else:
                title = head
        else:
            parts = re.split(r"\.\s+", body_no_doi, maxsplit=2)
            authors_part = parts[0] if len(parts) >= 1 else ""
            title = parts[1] if len(parts) >= 2 else ""
            tail = parts[2] if len(parts) >= 3 else ""

        title = GBT_MARK_RE.sub("", title).strip(" .。")
        year_m = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", tail or body_no_doi)
        year = year_m.group(1) if year_m else ""
        container, volume, issue, pages, publisher, place = "", "", "", "", "", ""

        if tail:
            # GB/T 7714: Container, 2021, 39(6): 801-815
            m_gbt = re.search(
                r"(.*?)[,，]\s*(?:1[5-9]\d{2}|20\d{2})\s*[,，]\s*(\d+)\s*(?:\(([^)]+)\))?\s*[:：]\s*([0-9A-Za-z\-–]+)",
                tail,
            )
            # Vancouver: Container. 2020;580(7801):123-128
            m_van = re.search(
                r"(.*?)[.。]?\s*(?:1[5-9]\d{2}|20\d{2})\s*;\s*(\d+)\s*(?:\(([^)]+)\))?\s*[:：]\s*([0-9A-Za-z\-–]+)",
                tail,
            )
            # APA-like: Container, 72(4), 711-723
            m_apa = re.search(
                r"(.*?)[,，]\s*(\d+)\s*(?:\(([^)]+)\))?\s*[,，]\s*(\d+[\-–]\d+)",
                tail,
            )
            if m_gbt:
                container = m_gbt.group(1).strip(" .。,，")
                volume, issue, pages = m_gbt.group(2), m_gbt.group(3) or "", m_gbt.group(4)
            elif m_van:
                container = m_van.group(1).strip(" .。,，")
                volume, issue, pages = m_van.group(2), m_van.group(3) or "", m_van.group(4)
            elif m_apa:
                container = m_apa.group(1).strip(" .。,，")
                volume, issue, pages = m_apa.group(2), m_apa.group(3) or "", m_apa.group(4)
            elif rec_type == "book":
                m_book = re.match(r"([^:：,，]+)[:：]\s*([^,，.。]+)", tail)
                if m_book:
                    place, publisher = m_book.group(1).strip(), m_book.group(2).strip()
            else:
                m_vp = re.search(r"(\d+)\s*\(([^)]+)\)\s*[:：]\s*([0-9A-Za-z\-–]+)", tail)
                if m_vp:
                    volume, issue, pages = m_vp.group(1), m_vp.group(2), m_vp.group(3)
                lead = re.split(r"[,，.。;]\s*(?:1[5-9]\d{2}|20\d{2})\b", tail, maxsplit=1)[0].strip(" .。,，")
                if lead and not re.fullmatch(r"[\d\W]+", lead):
                    container = lead

        if rec_type == "misc" and (volume or re.search(r"\d+\s*[(:]\s*\d+", body_no_doi)):
            rec_type = "article"

        authors_clean = re.sub(r"\s*(?:等|et\s+al\.?)\s*$", "", authors_part).strip()
        authors_clean = re.sub(r"[,，、]\s*", "; ", authors_clean) if (
            re.search(r"[\u4e00-\u9fff]", authors_clean) or authors_clean.count(",") >= 1
        ) else authors_clean

        rec = model.new_record(
            type=rec_type,
            title=title,
            authors=model.parse_authors(authors_clean),
            year=year, container=container, volume=volume, issue=issue, pages=pages,
            publisher=publisher, place=place, doi=doi, source="text",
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
    if re.search(r"(?m)^TY\s+-\s*\S", text):
        return "ris"
    if re.search(r"(?m)^%[0-9A-Z@]\s", text) or re.search(r"(?m)^(?:RT|A1|T1|JF|YR)\s{1,3}\S", text):
        return "tagged"
    s = text.lstrip()
    if s.startswith("{") or (s.startswith("[") and not re.match(r"^\[\d+\]\s*\S", s)):
        return "json"
    return "text"


def _resolve_file(value, base_dir):
    if not isinstance(value, str) or len(value) >= 400 or "\n" in value.strip():
        return None
    path = Path(value)
    candidates = ([Path(base_dir) / value] if base_dir else []) + [path]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _read_lib_file(path):
    if path.suffix.lower() in (".pdf", ".docx"):
        text, _kind = materials.read_any(path)
        return text or ""
    return path.read_text(encoding="utf-8-sig")


def _reindex(records):
    for i, rec in enumerate(records):
        rec["id"] = "r%03d" % (i + 1)
    return records


def parse_library(value, base_dir=None):
    """Dispatch on the value shape. Returns (records, errors, format)."""
    if value is None:
        return [], [{"format": "none", "error": "案例未提供文献库"}], "none"
    if isinstance(value, str):
        text = value
        resolved = _resolve_file(value, base_dir)
        if resolved is not None:
            text = _read_lib_file(resolved)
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
        for key in ("references", "items", "records", "entries", "library", "bibliography", "files"):
            if isinstance(value.get(key), list):
                return parse_library(value[key], base_dir)
        for key in ("path", "file", "filename"):
            if isinstance(value.get(key), str):
                return parse_library(value[key], base_dir)
        records, errors = parse_csl([value], "json")
        return records, errors, "json"
    if isinstance(value, list):
        if not value:
            return [], [{"format": "none", "error": "文献库列表为空"}], "none"
        if all(isinstance(v, str) for v in value):
            if any(_resolve_file(v, base_dir) is not None for v in value):
                all_recs, all_errs, fmts = [], [], []
                for item in value:
                    recs, errs, fmt = parse_library(item, base_dir)
                    all_recs.extend(recs)
                    all_errs.extend(errs)
                    if fmt and fmt != "none":
                        fmts.append(fmt)
                _reindex(all_recs)
                fmt_label = "+".join(dict.fromkeys(fmts)) or "multi"
                return all_recs, all_errs, fmt_label
            records, errors = parse_text_list("\n".join(value))
            return records, errors, "text"
        if all(isinstance(v, dict) and (set(v.keys()) & {"path", "file", "filename"}) and not (set(v.keys()) & {"title", "author"}) for v in value):
            all_recs, all_errs, fmts = [], [], []
            for item in value:
                recs, errs, fmt = parse_library(item, base_dir)
                all_recs.extend(recs)
                all_errs.extend(errs)
                if fmt and fmt != "none":
                    fmts.append(fmt)
            _reindex(all_recs)
            fmt_label = "+".join(dict.fromkeys(fmts)) or "multi"
            return all_recs, all_errs, fmt_label
        records, errors = parse_csl(value, "json")
        return records, errors, "json"
    return [], [{"format": "unknown", "error": "无法识别的文献库类型: %s" % type(value).__name__}], "unknown"
