"""Merge duplicate references with an explicit, printable basis for every decision.

Rules are deliberately conservative: a merge needs either an identical DOI, an identical
normalised title, or a near-identical title with the same first author and adjacent years. Anything
weaker becomes a review item instead of a silent merge, because a wrong merge loses a citation.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

import model
from util import has_cjk, norm

PREPRINT_HOSTS = re.compile(r"arxiv|biorxiv|medrxiv|ssrn|research square|preprints?\.org|chemrxiv", re.I)
FIELD_COMPARE = ("title", "year", "container", "volume", "issue", "pages", "publisher", "doi")


class UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _is_preprint(rec):
    return rec.get("type") == "preprint" or bool(PREPRINT_HOSTS.search(rec.get("container") or ""))


def _filled(rec):
    return sum(1 for k in ("title", "year", "container", "volume", "issue", "pages", "doi", "publisher")
               if rec.get(k))


def _sim(a, b):
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _norm_pages(val):
    return re.sub(r"\s+", "", (val or "").replace("\u2013", "-").replace("\u2014", "-").replace("--", "-"))


def compare(a, b):
    """Return (basis, confidence) when the pair should merge or be reviewed, else (None, score)."""
    ta, tb = model.norm_title(a.get("title")), model.norm_title(b.get("title"))
    ya, yb = a.get("year") or "", b.get("year") or ""
    fa = model.surname(a).lower()
    fb = model.surname(b).lower()
    da, db = a.get("doi") or "", b.get("doi") or ""

    if da and db and da == db:
        return "same_doi", 1.0
    if ta and ta == tb:
        if ya == yb or not ya or not yb:
            return "same_title_year", 0.98
        if abs(int(ya) - int(yb)) <= 1 and (_is_preprint(a) or _is_preprint(b)):
            return "preprint_version", 0.96
        return "same_title_diff_year", 0.80

    # Bilingual / translated-title duplicate candidate: same year + same pages + same venue or vol/issue
    pa, pb = _norm_pages(a.get("pages")), _norm_pages(b.get("pages"))
    ca, cb = model.norm_title(a.get("container")), model.norm_title(b.get("container"))
    va, vb = norm(a.get("volume")), norm(b.get("volume"))
    ia, ib = norm(a.get("issue")), norm(b.get("issue"))
    if ya and yb and ya == yb and pa and pb and pa == pb:
        same_venue = bool(ca and cb and ca == cb)
        same_vol_cross = bool(va and vb and va == vb and (
            (ta and tb and has_cjk(ta) != has_cjk(tb)) or (ia and ib and ia == ib)
        ))
        if same_venue or same_vol_cross:
            return "same_venue_pages", 0.78

    if not (fa and fa == fb):
        return None, 0.0
    if not (ya and yb):
        return None, 0.0
    try:
        if abs(int(ya) - int(yb)) > 1:
            return None, 0.0
    except ValueError:
        return None, 0.0
    sim = _sim(ta, tb)
    if sim >= 0.90:
        return "near_duplicate", round(0.85 + 0.1 * sim, 2)
    return None, round(sim, 2)


def _conflicts_for(group):
    conflicts = []
    for field in FIELD_COMPARE:
        values = set()
        for r in group:
            value = r.get(field)
            if not value:
                continue
            values.add(model.norm_title(value) if field == "title" else norm(value))
        if len(values) > 1:
            conflicts.append({"field": field, "values": sorted(values)})
    return conflicts


def cluster(records):
    """Group records into merge clusters. Returns (clusters, review, pairs)."""
    uf = UnionFind(len(records))
    basis = {}
    pairs = []
    review_candidates = []
    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            name, score = compare(records[i], records[j])
            pairs.append({"a": records[i]["id"], "b": records[j]["id"], "basis": name,
                          "score": score, "title_a": records[i].get("title", "")[:80],
                          "title_b": records[j].get("title", "")[:80]})
            if name in ("same_doi", "same_title_year", "preprint_version"):
                uf.union(i, j)
                basis.setdefault(uf.find(i), []).append(name)
            elif name == "near_duplicate":
                uf.union(i, j)
                basis.setdefault(uf.find(i), []).append(name)
            elif name in ("same_title_diff_year", "same_venue_pages"):
                review_candidates.append((i, j, name, score))

    groups = {}
    for i, rec in enumerate(records):
        groups.setdefault(uf.find(i), []).append(i)

    clusters, review = [], []
    for members in groups.values():
        if len(members) == 1:
            clusters.append({"cluster_id": "c%02d" % (len(clusters) + 1),
                             "record_ids": [records[members[0]]["id"]], "keep": records[members[0]]["id"],
                             "merged_from": [], "basis": [], "confidence": 1.0,
                             "conflicts": [], "review": False})
            continue
        group = [records[i] for i in members]
        keep = max(group, key=lambda r: (_filled(r) - (3 if _is_preprint(r) else 0),
                                         len(r.get("authors") or []), -int(re.sub(r"\D", "", r["id"]) or 0)))
        pair_results = [compare(group[a], group[b]) for a in range(len(group))
                        for b in range(a + 1, len(group))]
        names = sorted({n for n, _s in pair_results if n})
        matched_scores = [s for n, s in pair_results if n]
        conf = min(matched_scores) if matched_scores else 0.0
        conflicts = _conflicts_for(group)
        entry = {
            "cluster_id": "c%02d" % (len(clusters) + 1),
            "record_ids": [r["id"] for r in group],
            "keep": keep["id"],
            "merged_from": [r["id"] for r in group if r["id"] != keep["id"]],
            "basis": names,
            "confidence": conf,
            "conflicts": conflicts,
            "review": "near_duplicate" in names or conf < 0.85,
        }
        clusters.append(entry)
        if entry["review"]:
            review.append(entry)

    seen_review_pairs = set()
    for i, j, name, score in review_candidates:
        if uf.find(i) == uf.find(j):
            continue
        pair_key = (min(uf.find(i), uf.find(j)), max(uf.find(i), uf.find(j)))
        if pair_key in seen_review_pairs:
            continue
        seen_review_pairs.add(pair_key)
        pair_group = [records[i], records[j]]
        review.append({
            "cluster_id": "rev%02d" % (len(review) + 1),
            "record_ids": [records[i]["id"], records[j]["id"]],
            "keep": records[i]["id"],
            "merged_from": [],
            "basis": [name],
            "confidence": score,
            "conflicts": _conflicts_for(pair_group),
            "review": True,
        })
    return clusters, review, pairs


def apply_clusters(records, clusters, decisions=None):
    """Build the merged library. `decisions` maps cluster_id -> 'merge'|'split'."""
    by_id = {r["id"]: r for r in records}
    decisions = decisions or {}
    merged, mapping = [], {}
    for entry in clusters:
        action = decisions.get(entry["cluster_id"], "merge")
        ids = entry["record_ids"]
        if len(ids) == 1 or action == "split":
            for rid in ids:
                merged.append(dict(by_id[rid]))
                mapping[rid] = rid
            continue
        keep = dict(by_id[entry["keep"]])
        sources, keys = [], list(keep.get("cite_keys") or [])
        for rid in ids:
            src = by_id[rid]
            sources.append({"id": rid, "source": src.get("source"), "raw": (src.get("raw") or "")[:400]})
            keys.extend(src.get("cite_keys") or [])
            for field in ("volume", "issue", "pages", "publisher", "place", "url", "isbn", "issn",
                          "abstract", "note", "container"):
                if not keep.get(field) and src.get(field):
                    keep[field] = src[field]
            if len(src.get("authors") or []) > len(keep.get("authors") or []):
                keep["authors"] = src["authors"]
            if _is_preprint(keep) and not _is_preprint(src):
                for field in ("container", "type", "volume", "issue", "pages"):
                    if src.get(field):
                        keep[field] = src[field]
        keep["cite_keys"] = sorted(set(k for k in keys if k))
        keep["merged_from"] = entry["merged_from"]
        keep["merge_basis"] = entry["basis"]
        keep["merge_confidence"] = entry["confidence"]
        keep["sources"] = sources
        keep["warnings"] = sorted(set(keep.get("warnings") or []))
        merged.append(keep)
        for rid in ids:
            mapping[rid] = keep["id"]
    return merged, mapping


def stats(clusters, review, pairs):
    return {
        "pairs_compared": len(pairs),
        "clusters": len(clusters),
        "merged_clusters": sum(1 for c in clusters if len(c["record_ids"]) > 1),
        "redundant_records": sum(len(c["record_ids"]) - 1 for c in clusters),
        "review": len(review),
        "by_basis": {b: sum(1 for c in clusters if b in c["basis"]) for b in
                     ("same_doi", "same_title_year", "preprint_version", "near_duplicate")},
    }
