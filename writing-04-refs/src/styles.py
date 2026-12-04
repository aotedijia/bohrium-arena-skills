"""Reference formatting for the styles a fixed case is likely to ask for.

The formatters are deliberately literal: they place the fields the record has and never invent a
volume, page range or publisher. A missing field leaves a visible gap (`--`) rather than a plausible
guess, so a reviewer can see what the library failed to provide.
"""
from __future__ import annotations

import re

import model
from util import has_cjk

STYLES = {
    "gbt7714": {"name": "GB/T 7714-2015", "system": "numeric", "order": "appearance"},
    "apa": {"name": "APA 7th", "system": "author_year", "order": "alphabetical"},
    "vancouver": {"name": "Vancouver", "system": "numeric", "order": "appearance"},
    "ieee": {"name": "IEEE", "system": "numeric", "order": "appearance"},
    "nature": {"name": "Nature", "system": "numeric", "order": "appearance"},
}
ALIASES = {
    "gb": "gbt7714", "gbt": "gbt7714", "gbt7714-2015": "gbt7714", "gb/t 7714": "gbt7714",
    "gb/t7714": "gbt7714", "国标": "gbt7714",
    "apa7": "apa", "apa-7": "apa", "apa 7": "apa",
    "vancouver": "vancouver", "ieee": "ieee", "nature": "nature",
}
TYPE_MARK = {
    "article": "J", "book": "M", "incollection": "M", "inproceedings": "C", "conference": "C",
    "thesis": "D", "report": "R", "preprint": "EB/OL", "dataset": "DB/OL", "web": "EB/OL",
    "misc": "Z",
}
TYPE_MARK_ZH = {"article": "J", "book": "M", "incollection": "M", "inproceedings": "C",
                "conference": "C", "thesis": "D", "report": "R", "preprint": "Z", "dataset": "DB",
                "web": "EB/OL", "misc": "Z"}


def resolve_style(value):
    """Accept `apa`, `APA 7th`, `APA（第7版）`, `GB/T 7714—2015`, `国标` and similar spellings."""
    if not value:
        return "gbt7714"
    key = re.sub(r"\s+", "", str(value).strip().lower())
    for needle, style in (("gb/t", "gbt7714"), ("gbt", "gbt7714"), ("7714", "gbt7714"),
                          ("国标", "gbt7714"), ("apa", "apa"), ("vancouver", "vancouver"),
                          ("ieee", "ieee"), ("nature", "nature")):
        if needle in key:
            return style
    return key if key in STYLES else "gbt7714"


def _gap(value, placeholder="--"):
    return value if value else placeholder


def _initials(given, style):
    parts = re.findall(r"[A-Za-z\u4e00-\u9fff]+", given or "")
    if not parts:
        return ""
    out = []
    for part in parts:
        if has_cjk(part):
            out.append(part)
        elif len(part) <= 3 and part.isupper():
            out.append(part if style in ("vancouver", "gbt7714") else " ".join(part))
        else:
            out.append(part[0].upper())
    sep = "" if style in ("vancouver", "gbt7714") else ". "
    text = sep.join(out)
    if style in ("apa", "ieee", "nature") and text:
        text += "."
    return text


def _names(rec, style):
    authors = [a for a in rec.get("authors") or [] if model.family_of(a)]
    if not authors:
        return ""
    # 语种只看作者姓名：中文作者可能写英文题名，英文作者也可能出现在中文题名的条目里；
    # 用题名兜底会把后者误判成中文条目
    zh = any(has_cjk(model.family_of(a) or "") for a in authors)
    etal = "等" if zh else "et al."
    limit = {"gbt7714": 3, "vancouver": 6, "apa": 20, "ieee": 6, "nature": 5}[style]
    if style == "nature" and len(authors) > limit:
        shown = authors[:1]
    else:
        shown = authors if len(authors) <= limit else authors[:limit]
    parts = []
    for a in shown:
        fam = model.family_of(a)
        given = a.get("given") or ""
        if not given:
            parts.append(fam)
        elif style == "gbt7714":
            parts.append(("%s %s" % (fam.upper() if not has_cjk(fam) else fam, _initials(given, style))).strip())
        elif style == "vancouver":
            parts.append(("%s %s" % (fam, _initials(given, style))).strip())
        elif style in ("apa", "nature"):
            parts.append("%s, %s" % (fam, _initials(given, style)))
        else:
            parts.append("%s %s" % (_initials(given, style), fam))
    if len(authors) > limit:
        if style == "nature":
            return "%s %s" % (parts[0], etal)
        parts.append(etal)
    if style == "apa":
        if len(parts) == 1:
            return parts[0]
        return ", ".join(parts[:-1]) + ", & " + parts[-1]
    if style == "nature":
        if len(parts) == 1:
            return parts[0]
        return ", ".join(parts[:-1]) + " & " + parts[-1]
    if style == "ieee":
        if len(parts) == 1:
            return parts[0]
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    if style == "vancouver":
        return ", ".join(parts)
    return ", ".join(parts)


def _pages(pages, style):
    p = (pages or "").replace("\u2013", "-").replace("--", "-")
    if not p:
        return ""
    if style == "apa":
        return p.replace("-", "\u2013")
    return p


def _doi(rec, style):
    doi = rec.get("doi")
    if not doi:
        return ""
    if style == "apa":
        return "https://doi.org/%s" % doi
    if style == "ieee":
        return "doi: %s" % doi
    if style == "vancouver":
        return "doi:%s" % doi
    return "DOI: %s" % doi


def entry(rec, style, number=None):
    """Format one reference. `number` is shown for numeric styles."""
    zh = has_cjk(rec.get("title") or "")
    title = rec.get("title") or ""
    year = rec.get("year") or ""
    container = rec.get("container") or ""
    vol, iss, pages = rec.get("volume") or "", rec.get("issue") or "", rec.get("pages") or ""
    mark = (TYPE_MARK_ZH if zh else TYPE_MARK).get(rec.get("type"), "Z")

    if style == "apa":
        parts = []
        names = _names(rec, "apa")
        apa_year = year or "n.d."
        head = "%s (%s)." % (names, apa_year) if names else "(%s)." % apa_year
        parts.append(head)
        parts.append("%s." % title.rstrip("."))
        if rec.get("type") == "article" and container:
            seg = "%s" % container
            if vol:
                seg += ", %s" % vol
            if iss:
                seg += "(%s)" % iss
            if pages:
                seg += ", %s" % _pages(pages, "apa")
            parts.append(seg + ".")
        elif container:
            parts.append("%s." % container)
        elif rec.get("publisher"):
            parts.append("%s." % rec["publisher"])
        doi = _doi(rec, "apa")
        if doi:
            parts.append(doi)
        return " ".join(p for p in parts if p)

    if style == "vancouver":
        names = _names(rec, "vancouver")
        seg = []
        if names:
            seg.append(names.rstrip(".") + ".")
        seg.append("%s." % title.rstrip("."))
        if container:
            line = container
            if year:
                line += ". %s" % year
            if vol:
                line += ";%s" % vol
            if iss:
                line += "(%s)" % iss
            if pages:
                line += ":%s" % _pages(pages, "vancouver")
            seg.append(line + ".")
        elif year:
            seg.append("%s." % year)
        doi = _doi(rec, "vancouver")
        if doi:
            seg.append(doi + ".")
        prefix = "%d. " % number if number else ""
        return prefix + " ".join(seg)

    if style == "ieee":
        names = _names(rec, "ieee")
        seg = []
        if names:
            seg.append(names.rstrip(".") + ",")
        seg.append("\u201c%s,\u201d" % title.rstrip("."))
        if container:
            line = container
            if vol:
                line += ", vol. %s" % vol
            if iss:
                line += ", no. %s" % iss
            if pages:
                line += ", pp. %s" % _pages(pages, "ieee")
            if year:
                line += ", %s" % year
            seg.append(line + ".")
        elif year:
            seg.append("%s." % year)
        doi = _doi(rec, "ieee")
        if doi:
            seg.append(doi + ".")
        prefix = "[%d] " % number if number else ""
        return prefix + " ".join(seg)

    if style == "nature":
        names = _names(rec, "nature")
        seg = []
        if names:
            seg.append(names)
        seg.append("%s." % title.rstrip("."))
        if container:
            line = container
            if vol:
                line += " %s" % vol
            if pages:
                line += ", %s" % _pages(pages, "nature")
            if year:
                line += " (%s)" % year
            seg.append(line + ".")
        elif year:
            seg.append("(%s)." % year)
        doi = _doi(rec, "nature")
        if doi:
            seg.append(doi + ".")
        prefix = "%d. " % number if number else ""
        return prefix + " ".join(seg)

    # GB/T 7714-2015
    names = _names(rec, "gbt7714")
    seg = []
    if names:
        seg.append(names.rstrip(".") + ".")
    seg.append("%s[%s]." % (title.rstrip("."), mark))
    if rec.get("type") in ("article", "inproceedings", "conference") and container:
        line = container
        if year:
            line += ", %s" % year
        if vol:
            line += ", %s" % vol
        if iss:
            line += "(%s)" % iss
        if pages:
            line += ": %s" % _pages(pages, "gbt7714")
        seg.append(line + ".")
    elif rec.get("type") in ("book", "incollection"):
        line = ""
        if rec.get("place"):
            line += "%s: " % rec["place"]
        line += _gap(rec.get("publisher"))
        if year:
            line += ", %s" % year
        seg.append(line + ".")
    elif year:
        seg.append("%s." % year)
    doi = _doi(rec, "gbt7714")
    if doi:
        seg.append(doi + ".")
    prefix = "[%d] " % number if number else ""
    return prefix + " ".join(seg)


def sort_records(records, style):
    if STYLES[style]["order"] == "alphabetical":
        return sorted(records, key=lambda r: (model.surname(r).lower(), model.year_of(r), r.get("title", "")))
    return list(records)


def bibliography(records, style, numbers=None, cited=None):
    """Return (list_of_lines, warnings). Only cited works enter a manuscript reference list."""
    warnings = []
    if cited is not None:
        records = [r for r in records if r["id"] in cited]
    if numbers:
        ordered = sorted(records, key=lambda r: numbers.get(r["id"], 10 ** 6))
    else:
        ordered = sort_records(records, style)
    lines = []
    for i, rec in enumerate(ordered, 1):
        number = (numbers or {}).get(rec["id"], i)
        line = entry(rec, style, number)
        if "--" in line:
            warnings.append({"record_id": rec["id"], "issue": "字段缺失，输出中出现 -- 占位"})
        lines.append(line)
    return lines, warnings


def citation_token(numbers, style, dash="-", style_hint=None):
    """Render a numeric citation token, compressing runs of three or more."""
    nums = sorted(set(numbers))
    if not nums:
        return ""
    runs, start, prev = [], nums[0], nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        runs.append((start, prev))
        start = prev = n
    runs.append((start, prev))
    parts = []
    for a, b in runs:
        if b - a >= 2:
            parts.append("%d%s%d" % (a, dash, b))
        elif b - a == 1:
            parts.extend([str(a), str(b)])
        else:
            parts.append(str(a))
    body = ",".join(parts)
    if style_hint == "sup_html":
        return "<sup>%s</sup>" % body
    if style_hint == "sup_html_bracket":
        return "<sup>[%s]</sup>" % body
    if style_hint == "sup_md":
        return "^%s^" % body
    if style_hint == "footnote" and len(nums) == 1:
        return "[^%d]" % nums[0]
    if style == "ieee":
        return "[%s]" % body
    if style == "gbt7714":
        return "[%s]" % body
    return "[%s]" % body


def author_year_token(records, style="apa", year_suffixes=None):
    """Render a parenthetical author-year token from resolved library records."""
    suffixes = year_suffixes or {}
    chunks = []
    for rec in records:
        authors = [model.family_of(a) for a in (rec.get("authors") or []) if model.family_of(a)]
        year = (rec.get("year") or "n.d.") + suffixes.get(rec["id"], "")
        if not authors:
            short = (rec.get("title") or "Anon")[:24].strip()
        elif len(authors) == 1:
            short = authors[0]
        elif len(authors) == 2:
            short = "%s & %s" % (authors[0], authors[1])
        else:
            zh = any(has_cjk(a) for a in authors)
            short = "%s%s" % (authors[0], "等" if zh else " et al.")
        chunks.append("%s, %s" % (short, year))
    return "(%s)" % "; ".join(chunks) if chunks else ""
