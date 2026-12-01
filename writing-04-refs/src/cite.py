"""Find in-text citations, attach each to a library record, and keep the sentence it sits in.

Three systems are recognised: LaTeX `\\cite{...}`, numeric brackets `[1,3-5]`, and author-year
`(Smith et al., 2020)`. Each occurrence keeps its character span so a renumbering pass can rewrite
the token in place and a reviewer can jump to the exact position.
"""
from __future__ import annotations

import re

import model
from util import norm

LATEX = re.compile(r"\\(?:[a-zA-Z]*cite[a-zA-Z]*)\*?(?:\[[^\]]*\]){0,2}\{([^{}]*)\}")
NUMERIC = re.compile(r"\[\s*(\d+(?:\s*[,\u2013-]\s*\d+)*)\s*\]")
SUP = re.compile(r"\^\{?(\d+(?:\s*[,\u2013-]\s*\d+)*)\}?\^")
AUTHOR_YEAR = re.compile(
    r"\((?P<body>[^()]{2,160}?(?:19|20)\d{2}[a-z]?(?:\s*[;,]\s*[^()]{0,120}?(?:19|20)\d{2}[a-z]?)*)\)")
NARRATIVE = re.compile(
    r"(?P<name>[A-Z][\w\-']+(?:\s+(?:et\s+al\.?|and\s+[A-Z][\w\-']+))?)\s*\((?P<year>(?:19|20)\d{2}[a-z]?)\)")
ZH_AUTHOR_YEAR = re.compile(r"（(?P<body>[^（）]{2,80}?(?:19|20)\d{2}[a-z]?)）")
SENT_END = re.compile(r"(?<=[.!?\u3002\uff01\uff1f])\s+")
CAPTION = re.compile(r"^\s*(?:Figure|Fig\.?|Table|图|表)\s*\d+", re.I)
SPLIT_NUM = re.compile(r"\s*[,\uff0c]\s*")


def split_units(text):
    """Paragraph and sentence segmentation with stable ids (p03s02) and absolute offsets."""
    units = []
    blocks = re.split(r"(\n[ \t]*\n+)", text)
    base, cursor = 0, 0
    for chunk in blocks:
        if re.fullmatch(r"\n[ \t]*\n+", chunk or ""):
            base += len(chunk)
            continue
        block = chunk
        if not block.strip():
            base += len(block)
            continue
        pid = "p%02d" % (len({u["pid"] for u in units}) + 1)
        section = "caption" if CAPTION.match(block) else "body"
        parts = [block]
        if section == "body":
            parts, cursor = [], 0
            for m in SENT_END.finditer(block):
                parts.append(block[cursor:m.start()])
                cursor = m.end()
            parts.append(block[cursor:])
        offset = 0
        for si, raw in enumerate(parts):
            body = raw.strip()
            if not body:
                continue
            start = block.find(body, offset)
            if start < 0:
                start = offset
            offset = start + len(body)
            units.append({"unit_id": "%ss%02d" % (pid, si + 1), "pid": pid,
                          "section": section, "text": body,
                          "start": base + start, "end": base + offset})
        base += len(block)
    return units


def _expand_numbers(body):
    nums = []
    for part in SPLIT_NUM.split(body.strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*[\u2013-]\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 0 < b - a <= 60:
                nums.extend(range(a, b + 1))
            else:
                nums.extend([a, b])
        elif part.isdigit():
            nums.append(int(part))
    return nums


def _parse_ay_body(body):
    """One author-year group may name several authors of the same work: match the first author."""
    out = []
    for chunk in re.split(r"[;\uff1b]", body):
        m = re.search(r"(?:19|20)\d{2}[a-z]?", chunk)
        if not m:
            continue
        head = chunk[:m.start()].strip(" ,\uff0c")
        head = re.sub(r"(?:et\s+al\.?|\u7b49)$", "", head).strip()
        name = re.split(r"\s*(?:,|\uff0c|&|\band\b)\s*", head)[0].strip()
        if not name:
            continue
        out.append({"surname": name, "year": m.group(0)})
    return out


def scan(text):
    """Return citation occurrences in document order."""
    units = split_units(text)
    occurrences = []
    for unit in units:
        body = unit["text"]
        found = []

        for m in LATEX.finditer(body):
            keys = [k.strip() for k in m.group(1).split(",") if k.strip()]
            found.append({"start": m.start(), "end": m.end(), "raw": m.group(0), "form": "latex",
                          "keys": keys, "numbers": [], "names": []})
        for m in NUMERIC.finditer(body):
            found.append({"start": m.start(), "end": m.end(), "raw": m.group(0), "form": "numeric",
                          "keys": [], "numbers": _expand_numbers(m.group(1)), "names": []})
        for m in SUP.finditer(body):
            found.append({"start": m.start(), "end": m.end(), "raw": m.group(0), "form": "numeric",
                          "keys": [], "numbers": _expand_numbers(m.group(1)), "names": []})
        for m in AUTHOR_YEAR.finditer(body):
            names = _parse_ay_body(m.group("body"))
            if names:
                found.append({"start": m.start(), "end": m.end(), "raw": m.group(0),
                              "form": "author_year", "keys": [], "numbers": [], "names": names})
        for m in NARRATIVE.finditer(body):
            found.append({"start": m.start(), "end": m.end(), "raw": m.group(0),
                          "form": "author_year", "keys": [],
                          "numbers": [], "names": [{"surname": m.group("name").split()[0],
                                                    "year": m.group("year")}]})
        for m in ZH_AUTHOR_YEAR.finditer(body):
            names = _parse_ay_body(m.group("body"))
            if names:
                found.append({"start": m.start(), "end": m.end(), "raw": m.group(0),
                              "form": "author_year", "keys": [], "numbers": [], "names": names})

        found.sort(key=lambda c: c["start"])
        kept = []
        for cand in found:
            if any(not (cand["end"] <= k["start"] or cand["start"] >= k["end"]) for k in kept):
                continue
            kept.append(cand)
        for cand in kept:
            occurrence = dict(cand)
            occurrence.update({"unit_id": unit["unit_id"], "pid": unit["pid"],
                               "section": unit["section"], "sentence": body,
                               "offset": unit["start"] + cand["start"]})
            occurrences.append(occurrence)
    return units, occurrences


def _by_key(library):
    index = {}
    for rec in library:
        for key in rec.get("cite_keys") or []:
            index[key.lower()] = rec["id"]
    return index


def _by_number(library):
    index = {}
    for rec in library:
        if rec.get("number"):
            index[int(rec["number"])] = rec["id"]
    if index:
        return index
    return {i + 1: rec["id"] for i, rec in enumerate(library)}


def _by_name_year(library):
    index = {}
    for rec in library:
        fam = model.surname(rec).lower()
        year = model.year_of(rec)
        if fam and year:
            index.setdefault((fam, year), []).append(rec["id"])
    return index


def resolve(occurrences, library):
    """Attach record ids. Unmatched or ambiguous citations are marked, never guessed."""
    keys, numbers, names = _by_key(library), _by_number(library), _by_name_year(library)
    for occ in occurrences:
        resolved, unresolved, ambiguous = [], [], []
        if occ["form"] == "latex":
            for key in occ["keys"]:
                rid = keys.get(key.lower())
                (resolved.append(rid) if rid else unresolved.append(key))
        elif occ["form"] == "numeric":
            for num in occ["numbers"]:
                rid = numbers.get(num)
                (resolved.append(rid) if rid else unresolved.append(str(num)))
        else:
            for name in occ["names"]:
                hits = names.get((name["surname"].lower(), name["year"]), [])
                if len(hits) == 1:
                    resolved.append(hits[0])
                elif len(hits) > 1:
                    ambiguous.append("%s %s" % (name["surname"], name["year"]))
                else:
                    unresolved.append("%s %s" % (name["surname"], name["year"]))
        occ["resolved"] = sorted(set(resolved), key=resolved.index) if resolved else []
        occ["unresolved"] = unresolved
        occ["ambiguous"] = ambiguous
        occ["status"] = "ok" if resolved and not unresolved and not ambiguous else (
            "ambiguous" if ambiguous else ("missing" if unresolved else "empty"))
    return occurrences


def summary(occurrences):
    total = len(occurrences)
    refs = sum(len(o["resolved"]) for o in occurrences)
    return {
        "occurrences": total,
        "references": refs,
        "ok": sum(1 for o in occurrences if o["status"] == "ok"),
        "missing": sum(1 for o in occurrences if o["status"] == "missing"),
        "ambiguous": sum(1 for o in occurrences if o["status"] == "ambiguous"),
        "by_form": {f: sum(1 for o in occurrences if o["form"] == f)
                    for f in ("latex", "numeric", "author_year")},
        "in_captions": sum(1 for o in occurrences if o["section"] == "caption"),
    }
