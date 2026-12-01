"""Cross-paper entity alignment.

Merging is a decision with a written justification, not a similarity score. A pair is merged
only when one of `schema.MERGE_BASES` is attested in the text; everything else stays separate
and is logged, either as a blocking conflict or as an open review item.

Two invariants:
  * source-scoped types (STUDY, DATASET, VALUE) never merge across papers — the same cohort
    name in two papers is not evidence of the same cohort;
  * a merge never changes the type or subtype of a node.
"""
from __future__ import annotations

import re

from schema import MERGE_BASES, NON_MERGE
from util import key, norm

SOURCE_SCOPED = {"STUDY", "DATASET", "VALUE"}

DEF_RE = re.compile(r"([A-Za-z][A-Za-z0-9 \-]{3,60}?)\s*\(([A-Z][A-Z0-9]{1,9})\)")
SAME_AS_RE = re.compile(r"([A-Za-z0-9\-]{2,50})\s*\((?:also known as|formerly|previously called|now called)\s+([A-Za-z0-9\- ]{2,50})\)", re.I)
EXTERNAL_RE = re.compile(r"(10\.\d{4,9}/[^\s,;]+|GSE\d+|PRJ[EDN][A-Z]\d+|NCT\d{8}|E-[A-Z]{4}-\d+|SAM[A-Z]\d+)")


class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def find(self, i: int) -> int:
        self.parent.setdefault(i, i)
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        self.parent[rb] = ra
        return True


def _definitions(docs) -> dict[str, list[dict]]:
    """abbr(lower) -> [{expansion, source_id, paragraph_id, quote}] found as 'expansion (ABBR)'."""
    out: dict[str, list[dict]] = {}
    for doc in docs:
        for p in doc.paragraphs:
            for m in DEF_RE.finditer(p["text"]):
                expansion, abbr = m.group(1).strip(), m.group(2).strip()
                expansion = re.sub(r"^(?:the|a|an)\s+", "", expansion, flags=re.I)
                if len(expansion.split()) > 8:
                    continue
                out.setdefault(abbr.lower(), []).append({
                    "expansion": expansion, "source_id": doc.source_id,
                    "paragraph_id": p["paragraph_id"], "quote": norm(m.group(0)),
                })
    return out


def _same_as(docs) -> list[dict]:
    out = []
    for doc in docs:
        for p in doc.paragraphs:
            for m in SAME_AS_RE.finditer(p["text"]):
                out.append({"a": m.group(1), "b": m.group(2), "source_id": doc.source_id,
                            "paragraph_id": p["paragraph_id"], "quote": norm(m.group(0))})
    return out


def _tokens(s: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", key(s)) if len(t) > 2}


def _jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _acronym_match(a: str, b: str, defs: dict[str, list[dict]]) -> dict | None:
    """True when one surface is an abbreviation whose expansion is the other surface."""
    for short, long in ((a, b), (b, a)):
        k = key(short)
        if not (2 <= len(k) <= 10 and k.isalnum() and short.upper() == short):
            continue
        for d in defs.get(k, []):
            if key(d["expansion"]) == key(long) or key(long).startswith(key(d["expansion"])):
                return d
    return None


def cluster(mentions: list[dict], docs) -> dict:
    defs = _definitions(docs)
    same_as = _same_as(docs)
    uf = UnionFind()
    merges: list[dict] = []
    conflicts: list[dict] = []
    review: list[dict] = []

    for i in range(len(mentions)):
        uf.find(i)

    # 1. identical surface key inside the same (type, subtype)
    buckets: dict[tuple, list[int]] = {}
    for i, m in enumerate(mentions):
        buckets.setdefault((m["type"], m.get("subtype") or ""), []).append(i)
    for (ntype, subtype), idxs in buckets.items():
        by_key: dict[str, list[int]] = {}
        for i in idxs:
            by_key.setdefault(key(mentions[i]["surface"]), []).append(i)
        for k, group in by_key.items():
            if len(group) < 2:
                continue
            first = group[0]
            for j in group[1:]:
                if mentions[j]["source_id"] == mentions[first]["source_id"]:
                    uf.union(first, j)
                    continue
                if ntype in SOURCE_SCOPED:
                    conflicts.append({
                        "kind": "source_scoped", "type": ntype,
                        "surfaces": [mentions[first]["surface"], mentions[j]["surface"]],
                        "sources": [mentions[first]["source_id"], mentions[j]["source_id"]],
                        "reason": NON_MERGE["source_scoped"]["desc"],
                    })
                    continue
                uf.union(first, j)
                merges.append({
                    "kind": "name_variant", "type": ntype,
                    "surfaces": [mentions[first]["surface"], mentions[j]["surface"]],
                    "sources": [mentions[first]["source_id"], mentions[j]["source_id"]],
                    "evidence": {"source_id": mentions[j]["source_id"],
                                 "paragraph_id": mentions[j]["paragraph_id"],
                                 "quote": mentions[j]["quote"]},
                })

    # 2. abbreviation expansion and explicit synonymy, across the same (type, subtype)
    for (ntype, subtype), idxs in buckets.items():
        if ntype in SOURCE_SCOPED:
            continue
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                i, j = idxs[a], idxs[b]
                if uf.find(i) == uf.find(j):
                    continue
                if mentions[i]["source_id"] == mentions[j]["source_id"]:
                    continue
                si, sj = mentions[i]["surface"], mentions[j]["surface"]
                hit = _acronym_match(si, sj, defs)
                if hit:
                    uf.union(i, j)
                    merges.append({
                        "kind": "abbrev_defined", "type": ntype, "surfaces": [si, sj],
                        "sources": [mentions[i]["source_id"], mentions[j]["source_id"]],
                        "evidence": hit,
                    })
                    continue
                for s in same_as:
                    pair = {key(s["a"]), key(s["b"])}
                    if pair == {key(si), key(sj)}:
                        uf.union(i, j)
                        merges.append({
                            "kind": "explicit_same_as", "type": ntype, "surfaces": [si, sj],
                            "sources": [mentions[i]["source_id"], mentions[j]["source_id"]],
                            "evidence": s,
                        })
                        break

    # 3. external identifiers shared by two surfaces
    for (ntype, subtype), idxs in sorted(buckets.items()):
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                i, j = idxs[a], idxs[b]
                if uf.find(i) == uf.find(j) or ntype in SOURCE_SCOPED:
                    continue
                ei = set(EXTERNAL_RE.findall(mentions[i]["quote"] + " " + mentions[i]["surface"]))
                ej = set(EXTERNAL_RE.findall(mentions[j]["quote"] + " " + mentions[j]["surface"]))
                shared = ei & ej
                if shared:
                    uf.union(i, j)
                    merges.append({
                        "kind": "external_id", "type": ntype,
                        "surfaces": [mentions[i]["surface"], mentions[j]["surface"]],
                        "sources": [mentions[i]["source_id"], mentions[j]["source_id"]],
                        "evidence": {"id": sorted(shared)[0]},
                    })

    # 4. same form, different type/subtype -> blocking conflict, never merged
    by_surface: dict[str, list[int]] = {}
    for i, m in enumerate(mentions):
        by_surface.setdefault(key(m["surface"]), []).append(i)
    for k, idxs in by_surface.items():
        groups = {(mentions[i]["type"], mentions[i].get("subtype") or "") for i in idxs}
        if len(groups) < 2:
            continue
        conflicts.append({
            "kind": "type_mismatch", "surfaces": sorted({mentions[i]["surface"] for i in idxs}),
            "types": [list(g) for g in sorted(groups)],
            "sources": sorted({mentions[i]["source_id"] for i in idxs}),
            "reason": NON_MERGE["type_mismatch"]["desc"],
        })
    for abbr, defs_ in defs.items():
        expansions = {key(d["expansion"]) for d in defs_}
        if len(expansions) > 1:
            conflicts.append({
                "kind": "acronym_collision", "abbr": abbr,
                "expansions": sorted({d["expansion"] for d in defs_}),
                "sources": sorted({d["source_id"] for d in defs_}),
                "reason": NON_MERGE["acronym_collision"]["desc"],
            })

    # 5. look-alikes with no attested basis -> review, kept separate
    seen_pairs = set()
    for (ntype, subtype), idxs in buckets.items():
        if ntype in SOURCE_SCOPED:
            continue
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                i, j = idxs[a], idxs[b]
                if uf.find(i) == uf.find(j) or mentions[i]["source_id"] == mentions[j]["source_id"]:
                    continue
                sim = _jaccard(mentions[i]["surface"], mentions[j]["surface"])
                if sim < 0.6:
                    continue
                pair = tuple(sorted((mentions[i]["surface"], mentions[j]["surface"])))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                review.append({
                    "kind": "no_basis", "type": ntype, "surfaces": list(pair),
                    "sources": [mentions[i]["source_id"], mentions[j]["source_id"]],
                    "similarity": round(sim, 2),
                    "reason": NON_MERGE["no_basis"]["desc"],
                })

    groups: dict[int, list[int]] = {}
    for i in range(len(mentions)):
        groups.setdefault(uf.find(i), []).append(i)

    clusters = []
    for root, idxs in groups.items():
        members = [mentions[i] for i in idxs]
        first = min(members, key=lambda m: (m["source_id"], m["paragraph_id"]))
        related_merges = [m for m in merges if set(m["surfaces"]) & {x["surface"] for x in members}]
        clusters.append({
            "type": first["type"],
            "subtype": first.get("subtype") or "",
            "label": first["surface"],
            "members": members,
            "merge_basis": sorted({m["kind"] for m in related_merges}),
            "merge_log": related_merges,
            "scope": "source" if first["type"] in SOURCE_SCOPED else "concept",
        })
    clusters.sort(key=lambda c: (c["type"], key(c["label"]), c["members"][0]["source_id"]))
    return {
        "clusters": clusters,
        "merges": merges,
        "conflicts": conflicts,
        "review": review[:40],
        "bases": MERGE_BASES,
    }
