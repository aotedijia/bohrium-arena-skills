"""Citation markers in prose: `[@ref]`, resolved to numbers or author-year, ordered by appearance.

Markers are the only place a citation can enter the rendered text, so placement is exact: a marker
sits where the author put it, inside the sentence that needs it, not at the end of a paragraph.
"""
from __future__ import annotations

import re

import model
from util import norm

MARK = re.compile(r"\[@([^\],]+(?:,[^\]]*)?)\]")
SENT_END = re.compile(r"[.!?\u3002\uff01\uff1f]")


def split_keys(body):
    return [norm(k).lstrip("@").strip() for k in re.split(r"[,;\uff0c]", body) if k.strip()]


def markers(text):
    """Return [(start, end, [keys])] in order."""
    out = []
    for m in MARK.finditer(text or ""):
        out.append((m.start(), m.end(), split_keys(m.group(1))))
    return out


def scan(text, index):
    """Replace markers with resolved record ids. Returns (pairs, missing)."""
    pairs, missing = [], []
    for start, end, keys in markers(text):
        ids = []
        for key in keys:
            rid = index.get(key.lower())
            if rid:
                ids.append(rid)
            else:
                missing.append(key)
        pairs.append((start, end, ids))
    return pairs, missing


def order(doc, index):
    """Record ids in document order: markers first, then refs typed as author-year prose.

    A manuscript that cites `(Zhang et al., 2021)` in its text carries no `[@id]` marker, but the
    reference is still part of the document — its id is declared in the item's `refs`. Without this
    fallback the bibliography would come out empty for every author-year draft.
    """
    out = []
    items = (doc["background"] + [w for g in doc["groups"] for w in g["works"]]
             + [doc["gap"]] + doc["contributions"])
    for item in items:
        for _s, _e, keys in markers(item["text"]):
            for key in keys:
                rid = index.get(key.lower())
                if rid and rid not in out:
                    out.append(rid)
        for rid in item.get("refs") or []:
            if rid not in out:
                out.append(rid)
    return out


def numbers_from_order(ids):
    return {rid: i + 1 for i, rid in enumerate(ids)}


def citation_text(ids, library, style, numbers, language="en"):
    """Render one marker's replacement."""
    by_id = {r["id"]: r for r in library}
    if style in ("gbt7714", "vancouver", "ieee", "nature"):
        nums = sorted(numbers.get(rid, 0) for rid in ids if numbers.get(rid))
        return _numeric(nums)
    parts = []
    for rid in ids:
        rec = by_id.get(rid)
        if rec:
            parts.append(_author_year(rec, language))
    body = ("；" if language == "zh" else "; ").join(parts)
    return "（%s）" % body if language == "zh" else "(%s)" % body


def _numeric(nums):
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
            parts.append("%d-%d" % (a, b))
        elif b - a == 1:
            parts.extend([str(a), str(b)])
        else:
            parts.append(str(a))
    return "[%s]" % ",".join(parts)


def _author_year(rec, language):
    families = [model.family_of(a) for a in rec.get("authors") or [] if model.family_of(a)]
    year = model.year_of(rec) or "n.d."
    if language == "zh":
        if not families:
            return "%s，%s" % (rec.get("title", "")[:8], year)
        if len(families) <= 3:
            return "%s，%s" % ("、".join(families), year)
        return "%s等，%s" % (families[0], year)
    if not families:
        return "Anon., %s" % year
    if len(families) == 1:
        return "%s, %s" % (families[0], year)
    if len(families) == 2:
        return "%s & %s, %s" % (families[0], families[1], year)
    return "%s et al., %s" % (families[0], year)


def render(text, index, library, style, numbers, language="en"):
    """Replace markers; unresolved keys stay visible as `[@key]` and are reported separately."""
    pairs, missing = scan(text, index)
    if not pairs:
        return text, missing
    out, cursor = [], 0
    for start, end, ids in pairs:
        out.append(text[cursor:start])
        out.append(citation_text(ids, library, style, numbers, language) if ids else text[start:end])
        cursor = end
    out.append(text[cursor:])
    return "".join(out), missing


def placement_problems(text):
    """A marker must sit inside a sentence, not after the sentence-final punctuation."""
    problems = []
    for start, end, keys in markers(text):
        before = text[:start].rstrip()
        if not before:
            problems.append({"key": keys[0] if keys else "", "issue": "标记在段首，未附着于论断"})
            continue
        if SENT_END.match(before[-1]):
            problems.append({"key": keys[0] if keys else "", "issue": "标记在句末标点之后，未附着于论断"})
    return problems
