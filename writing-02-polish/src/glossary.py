"""Terminology governance: definitions, abbreviation first use, and whole-document drift.

The glossary is built once from the case term list plus definitions found in the text, then
re-evaluated on the revised text. Every occurrence is classified against the preferred form:

    preferred     identical to the entry
    orthography   same words, different hyphen/space/case  ("single cell RNA-seq")
    alt           one of the declared alternatives         ("target therapy")
    abbrev        the short form                           ("scRNA-seq")

`term_variant` / `term_orthography` / `abbrev_*` violations are reported with unit ids so the
change log can point at the exact place, and the same function runs before and after polishing.
"""
from __future__ import annotations

import re
from collections import Counter

from util import key, norm

STOP = set("""a an the of in on at to for with by from and or but as is are was were be been being
this that these those we our it its their they than then which who whom whose not no can may might
using used use based between among during after before under into over such more most less least
than also both each other others same different however therefore thus moreover furthermore result
results study studies group groups patient patients method methods table figure fig supplementary
here there what when where why how all any some one two three four five""".split())

ABBR_DEF = re.compile(r"(?P<long>[A-Z][A-Za-z0-9\-\u2010-\u2015\s]{3,60}?)\s*\((?P<abbr>[A-Z][A-Za-z0-9\-]{1,9})s?\)")
ABBR_DEF_REV = re.compile(r"(?P<abbr>[A-Z][A-Za-z0-9\-]{1,9})\s*\((?P<long>[A-Za-z][A-Za-z0-9\-\u2010-\u2015\s]{3,60}?)\)")
LEAD_WORD = re.compile(r"^(?:in|the|of|and|with|for|on|at|by|to|from|as|that|this|these|those|our|its|"
                       r"their|a|an|was|were|is|are)\b\s*", re.I)


def _trim_long(form):
    prev = None
    while prev != form:
        prev = form
        form = LEAD_WORD.sub("", form).strip()
    return form


def _pattern(form):
    s = form.strip()
    parts = [re.escape(p) for p in re.split(r"[\s\-]+", s) if p]
    body = r"[\s\-]?".join(parts)
    prefix = r"(?<![A-Za-z0-9])" if s and s[0].isascii() and s[0].isalnum() else ""
    suffix = r"(?![A-Za-z0-9])" if s and s[-1].isascii() and s[-1].isalnum() else ""
    return re.compile(prefix + body + suffix, re.I)


def _occurrences(text, form):
    return [(m.start(), m.end(), m.group(0)) for m in _pattern(form).finditer(text)]


def _classify(surface, concept):
    preferred = concept.get("preferred") or ""
    abbrev = concept.get("abbrev") or ""
    if surface == preferred:
        return "preferred"
    if abbrev and surface.lower() == abbrev.lower():
        return "preferred" if surface == abbrev else "case"
    if norm(surface).lower() == norm(preferred).lower():
        return "case"
    if key(surface) == key(preferred):
        return "orthography"
    for alt in concept.get("alts") or []:
        if key(surface) == key(alt) or norm(surface).lower() == norm(alt).lower():
            return "alt"
    if abbrev and surface.lower() == abbrev.lower():
        return "abbrev"
    if key(surface).startswith(key(preferred)) or key(preferred).startswith(key(surface)):
        return "orthography"
    return "other"


def _definition_of(unit_text, concept):
    """Position of the full-form definition for a concept inside one unit, if present."""
    long_form = concept.get("preferred") or ""
    abbrev = concept.get("abbrev") or ""
    if not abbrev:
        return None
    for rx in (ABBR_DEF, ABBR_DEF_REV):
        for m in rx.finditer(unit_text):
            if norm(m.group("abbr")).lower() == abbrev.lower():
                return m.start(), m.end(), m.group(0)
            if long_form and key(m.group("long")) == key(long_form):
                return m.start(), m.end(), m.group(0)
    return None


def detect(units):
    """Abbreviations defined in the text, as {abbrev: (long_form, unit_id, span)}."""
    found = {}
    for u in units:
        for rx in (ABBR_DEF, ABBR_DEF_REV):
            for m in rx.finditer(u["text"]):
                abbr, long_form = m.group("abbr"), _trim_long(m.group("long").strip())
                if len(long_form.split()) < 1 or len(abbr) < 2:
                    continue
                entry = found.setdefault(abbr, {"long": long_form, "defs": []})
                if any(d["unit_id"] == u["unit_id"] and d["start"] == m.start() for d in entry["defs"]):
                    continue
                entry["defs"].append({"unit_id": u["unit_id"], "start": m.start(), "end": m.end(),
                                      "text": m.group(0)})
    return found


def build(units, provided):
    concepts, used = [], set()
    for i, term in enumerate(provided or []):
        concepts.append({
            "concept_id": "c%02d" % (i + 1),
            "preferred": term.get("preferred", ""),
            "abbrev": term.get("abbrev", ""),
            "alts": list(term.get("alts") or []),
            "zh": term.get("zh", ""),
            "note": term.get("note", ""),
            "source": "provided",
            "status": "confirmed",
        })
        used.add(key(term.get("preferred", "")))
        if term.get("abbrev"):
            used.add(key(term["abbrev"]))

    detected = detect(units)
    for abbr, entry in sorted(detected.items(), key=lambda kv: kv[1]["defs"][0]["unit_id"]):
        if key(abbr) in used or key(entry["long"]) in used:
            # Fill the abbrev/definition of a provided concept instead of adding a duplicate.
            for c in concepts:
                if key(c["preferred"]) == key(entry["long"]) or key(c["abbrev"]) == key(abbr):
                    c.setdefault("abbrev", abbr)
                    c["definition"] = entry["defs"][0]
                    used.add(key(abbr))
            continue
        concepts.append({
            "concept_id": "c%02d" % (len(concepts) + 1),
            "preferred": entry["long"],
            "abbrev": abbr,
            "alts": [],
            "zh": "",
            "note": "",
            "source": "detected",
            "status": "auto",
            "definition": entry["defs"][0],
        })
        used.add(key(abbr))
        used.add(key(entry["long"]))

    for c in concepts:
        c["occurrences"] = _collect(units, c)
        if c.get("source") == "provided":
            own = _definition_for(units, c)
            defs = [d for d in (detected.get(c["abbrev"], {}) or {}).get("defs", [])]
            c["definition"] = own or (defs[0] if defs else None)

    return {"concepts": concepts, "candidates": _candidates(units, concepts)}


def _collect(units, concept):
    """Occurrences of a concept, with shorter forms masked out inside the preferred form."""
    occurrences = []
    for u in units:
        pref = _occurrences(u["text"], concept["preferred"])
        for start, end, surface in pref:
            role = _classify(surface, concept)
            if role == "case" and concept.get("preferred"):
                p0 = concept["preferred"]
                leading = u["text"][:start].strip(" \t\"'([“‘#*-")
                if not leading and p0[0].islower() and surface == p0[0].upper() + p0[1:]:
                    role = "preferred"
            occurrences.append({"unit_id": u["unit_id"], "start": start, "end": end,
                                "surface": surface, "role": role})
        abbrev_spans = []
        if concept.get("abbrev"):
            for start, end, surface in _occurrences(u["text"], concept["abbrev"]):
                if any(s <= start and end <= e for s, e, _ in pref):
                    continue
                abbrev_spans.append((start, end))
                occurrences.append({"unit_id": u["unit_id"], "start": start, "end": end,
                                    "surface": surface, "role": "abbrev"})
        for alt in concept.get("alts") or []:
            for start, end, surface in _occurrences(u["text"], alt):
                if any(s <= start and end <= e for s, e, _ in pref):
                    continue
                if any(s <= start and end <= e for s, e in abbrev_spans):
                    continue
                occurrences.append({"unit_id": u["unit_id"], "start": start, "end": end,
                                    "surface": surface, "role": "alt"})
    seen, uniq = set(), []
    for occ in sorted(occurrences, key=lambda o: (o["unit_id"], o["start"], o["end"])):
        sig = (occ["unit_id"], occ["start"], occ["end"], occ["surface"])
        if sig in seen:
            continue
        seen.add(sig)
        uniq.append(occ)
    return uniq


def _definitions_for(units, concept):
    """Every `<preferred> (<abbrev>)` expansion of a concept, in document order."""
    abbrev = concept.get("abbrev")
    if not abbrev:
        return []
    rx = re.compile(_pattern(concept["preferred"]).pattern + r"\s*\(\s*" + re.escape(abbrev) + r"\s*\)", re.I)
    out = []
    for u in units:
        for m in rx.finditer(u["text"]):
            out.append({"unit_id": u["unit_id"], "start": m.start(), "end": m.end(),
                        "text": m.group(0)})
    return out


def _definition_for(units, concept):
    found = _definitions_for(units, concept)
    return found[0] if found else None


def rebind(glossary, units):
    """Recompute occurrence positions against a new set of units (the revised text)."""
    defs = _definitions_in(units)
    for c in glossary.get("concepts") or []:
        c["occurrences"] = _collect(units, c)
        if c.get("abbrev"):
            own = _definition_for(units, c)
            match = [d for d in defs if d["abbrev"].lower() == c["abbrev"].lower()]
            c["definition"] = own or (match[0] if match else None)
    return glossary


def _candidates(units, concepts, limit=25):
    known = set()
    abbrevs = set()
    for c in concepts:
        for form in [c["preferred"]] + list(c["alts"]) + [c["abbrev"]]:
            if form:
                known.add(key(form))
        if c.get("abbrev"):
            abbrevs.add(c["abbrev"].lower())
    counts = Counter()
    for u in units:
        tokens = re.findall(r"[A-Za-z][A-Za-z\-]{1,}", u["text"])
        low = [t.lower() for t in tokens]
        for n in (2, 3, 4):
            for i in range(len(low) - n + 1):
                gram = low[i:i + n]
                if gram[0] in STOP or gram[-1] in STOP:
                    continue
                if any(t in STOP for t in gram):
                    continue
                counts[" ".join(gram)] += 1
    out = []
    for gram, count in counts.most_common(200):
        if count < 2:
            continue
        if any(t in abbrevs for t in gram.split()):
            continue
        if key(gram) in known or any(key(gram) in k or k in key(gram) for k in known if len(k) > 3):
            continue
        out.append({"phrase": gram, "count": count})
        if len(out) >= limit:
            break
    return out


def evaluate(units, glossary):
    """Violations of the glossary on a set of units (build-time or post-edit)."""
    concepts = glossary.get("concepts") or []
    by_id = {u["unit_id"]: u for u in units}
    order = {u["unit_id"]: i for i, u in enumerate(units)}
    violations = []

    for c in concepts:
        grouped = {}
        for occ in c.get("occurrences") or []:
            uid = occ["unit_id"]
            if uid not in by_id:
                continue
            role = occ["role"]
            if role in ("preferred", "abbrev"):
                continue
            is_abbrev_case = role == "case" and bool(c.get("abbrev")) and \
                occ["surface"].lower() == c["abbrev"].lower()
            bucket = grouped.setdefault((role, occ["surface"].lower()), {
                "code": "term_variant" if role == "alt" else
                        ("abbrev_case" if is_abbrev_case else
                         "term_orthography"),
                "found": occ["surface"],
                "expected": c["abbrev"] if is_abbrev_case else c["preferred"],
                "count": 0,
                "first_unit": uid,
                "occurrences": [],
            })
            bucket["count"] += 1
            if len(bucket["occurrences"]) < 5:
                bucket["occurrences"].append({"unit_id": uid, "start": occ["start"], "end": occ["end"]})
        for bucket in grouped.values():
            bucket["concept_id"] = c["concept_id"]
            bucket["severity"] = "soft"
            violations.append(bucket)

        if c.get("abbrev"):
            uses = [o for o in c.get("occurrences") or []
                    if o["role"] == "abbrev" or
                    (o["role"] == "case" and o["surface"].lower() == c["abbrev"].lower())]
            definition = c.get("definition")
            if uses and not definition:
                violations.append({
                    "code": "abbrev_undefined", "concept_id": c["concept_id"],
                    "found": c["abbrev"], "expected": "%s (%s)" % (c["preferred"], c["abbrev"]),
                    "count": len(uses), "first_unit": uses[0]["unit_id"],
                    "occurrences": [{"unit_id": o["unit_id"], "start": o["start"], "end": o["end"]}
                                    for o in uses[:5]],
                    "severity": "soft",
                })
            elif definition and uses:
                def_pos = order.get(definition["unit_id"], 0)
                early = [o for o in uses if order.get(o["unit_id"], 0) < def_pos]
                if early:
                    violations.append({
                        "code": "abbrev_before_definition", "concept_id": c["concept_id"],
                        "found": c["abbrev"], "expected": c["preferred"],
                        "count": len(early), "first_unit": early[0]["unit_id"],
                        "occurrences": [{"unit_id": o["unit_id"], "start": o["start"], "end": o["end"]}
                                        for o in early[:5]],
                        "severity": "hard",
                    })
                defs = [o for o in uses if o["unit_id"] == definition["unit_id"]
                        and o["start"] <= definition["end"] and o["end"] >= definition["start"]]
                # A second expansion of the same acronym later in the document is a drift signal.
                later_defs = _definitions_for(units, c)
                if len(later_defs) > 1:
                    violations.append({
                        "code": "abbrev_redefined", "concept_id": c["concept_id"],
                        "found": c["abbrev"], "expected": "定义一次，后文只用缩写",
                        "count": len(later_defs), "first_unit": later_defs[1]["unit_id"],
                        "occurrences": [{"unit_id": d["unit_id"], "start": d["start"], "end": d["end"]}
                                        for d in later_defs],
                        "severity": "soft",
                    })

    violations.sort(key=lambda v: (v["severity"], v["code"], v["first_unit"]))
    return violations


def _definitions_in(units):
    out, seen = [], set()
    for u in units:
        for rx in (ABBR_DEF, ABBR_DEF_REV):
            for m in rx.finditer(u["text"]):
                sig = (u["unit_id"], m.start())
                if sig in seen:
                    continue
                seen.add(sig)
                out.append({"abbrev": m.group("abbr"), "unit_id": u["unit_id"],
                            "start": m.start(), "end": m.end()})
    return out


def stats(glossary, violations):
    return {
        "concepts": len(glossary.get("concepts") or []),
        "provided": sum(1 for c in glossary.get("concepts") or [] if c.get("source") == "provided"),
        "detected": sum(1 for c in glossary.get("concepts") or [] if c.get("source") == "detected"),
        "violations": len(violations),
        "hard": sum(1 for v in violations if v.get("severity") == "hard"),
        "soft": sum(1 for v in violations if v.get("severity") == "soft"),
    }
