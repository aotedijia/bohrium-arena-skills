"""Graph assembly with identifiers that survive an incremental rebuild.

Node ids are allocated once, on first sight of a surface form, and then recorded in
`registry.json` (kept in the output directory). Adding a paper later reuses those ids, so an
existing node never changes identity because a new alias arrived. Edges are never merged
across papers: their id includes the source, and that is what keeps two papers' claims from
collapsing into one.
"""
from __future__ import annotations

from pathlib import Path

from align import SOURCE_SCOPED
from util import digest, key, norm, read_json, write_json


class Registry:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.aliases: dict[str, str] = {}
        self.nodes: dict[str, dict] = {}
        if path and path.exists():
            try:
                data = read_json(path)
                self.aliases = data.get("aliases", {})
                self.nodes = data.get("nodes", {})
            except Exception:  # noqa: BLE001 - a corrupt registry must not stop a rebuild
                self.aliases, self.nodes = {}, {}

    def _akey(self, ntype: str, subtype: str, surface: str) -> str:
        return f"{ntype}|{subtype}|{key(surface)}"

    def lookup(self, ntype: str, subtype: str, surface: str) -> str | None:
        return self.aliases.get(self._akey(ntype, subtype, surface))

    def register(self, node_id: str, ntype: str, subtype: str, surface: str, label: str) -> None:
        self.aliases[self._akey(ntype, subtype, surface)] = node_id
        self.nodes.setdefault(node_id, {"type": ntype, "subtype": subtype, "label": label})

    def save(self) -> None:
        if self.path:
            write_json(self.path, {"aliases": self.aliases, "nodes": self.nodes})


def _pick_label(members: list[dict]) -> str:
    counts: dict[str, int] = {}
    first: dict[str, int] = {}
    for i, m in enumerate(members):
        s = m["surface"]
        counts[s] = counts.get(s, 0) + 1
        first.setdefault(s, i)
    return sorted(counts, key=lambda s: (-counts[s], first[s]))[0]


def assign_nodes(clusters: list[dict], registry: Registry, docs) -> tuple[list[dict], list[dict]]:
    """Cluster mentions into nodes; report any registry id that was absorbed by another."""
    by_id: dict[str, dict] = {}
    collapses: list[dict] = []
    for cluster in clusters:
        stype, subtype = cluster["type"], cluster["subtype"]
        scope = cluster["scope"]
        if scope == "source":
            # Source-scoped nodes are never looked up in the registry: a cohort or a value
            # in paper B must not inherit paper A's node just because the label matches.
            seed = min(key(m["surface"]) for m in cluster["members"])
            node_id = "n-" + digest(stype, subtype, seed, cluster["members"][0]["source_id"])
        else:
            ids = []
            for m in cluster["members"]:
                found = registry.lookup(stype, subtype, m["surface"])
                if found:
                    ids.append(found)
            if ids:
                node_id = max(set(ids), key=ids.count)
                for other in sorted(set(ids) - {node_id}):
                    collapses.append({
                        "kept": node_id, "absorbed": other, "type": stype,
                        "surfaces": sorted({m["surface"] for m in cluster["members"]}),
                        "reason": "新论文提供了别名依据，两个既有节点合并为一个",
                    })
            else:
                node_id = "n-" + digest(stype, subtype, key(cluster["label"]))

        node = by_id.setdefault(node_id, {
            "node_id": node_id,
            "type": stype,
            "subtype": subtype,
            "label": _pick_label(cluster["members"]),
            "scope": scope,
            "aliases": [],
            "sources": [],
            "mentions": [],
            "merge_basis": [],
            "merge_log": [],
            "implicit": False,
        })
        node["merge_basis"] = sorted(set(node["merge_basis"]) | set(cluster.get("merge_basis") or []))
        node["merge_log"].extend(cluster.get("merge_log") or [])
        attrs = node.setdefault("attributes", {})
        for m in cluster["members"]:
            for k, v in (m.get("attributes") or {}).items():
                if v not in (None, "") and k not in attrs:
                    attrs[k] = v
            node["mentions"].append({
                "source_id": m["source_id"],
                "paragraph_id": m["paragraph_id"],
                "quote": m["quote"],
                "surface": m["surface"],
                "strength": m.get("strength", "direct"),
                "implicit": bool(m.get("implicit")),
            })
            if scope != "source":
                registry.register(node_id, stype, subtype, m["surface"], node["label"])

    for node in by_id.values():
        node["mentions"].sort(key=lambda m: (m["source_id"], m["paragraph_id"], m["surface"]))
        node["sources"] = sorted({m["source_id"] for m in node["mentions"]})
        seen, aliases = set(), []
        for m in node["mentions"]:
            if m["surface"] != node["label"] and m["surface"] not in seen:
                seen.add(m["surface"])
                aliases.append(m["surface"])
        node["aliases"] = aliases
        node["confidence"] = _confidence(node)
    registry.save()
    return sorted(by_id.values(), key=lambda n: (n["type"], n["label"].lower())), collapses


def _confidence(node: dict) -> str:
    """Coarse, rule-based: how well the node is anchored, not how true the claim is."""
    if node["implicit"]:
        return "low"
    direct = [m for m in node["mentions"] if m["strength"] == "direct"]
    if len(direct) >= 2 or (direct and len(node["sources"]) >= 2 and "abbrev_defined" in node["merge_basis"]):
        return "high"
    if direct:
        return "medium"
    return "low"


def _index(nodes: list[dict]) -> dict[tuple, list[dict]]:
    idx: dict[tuple, list[dict]] = {}
    for n in nodes:
        for m in n["mentions"]:
            idx.setdefault((m["source_id"], key(m["surface"])), []).append(n)
        if n["type"] == "STUDY" and n["sources"]:
            idx[(n["sources"][0], "__study__")] = [n]
        if n["type"] == "PAPER" and n["sources"]:
            idx[(n["sources"][0], "__paper__")] = [n]
    return idx


def build_edges(relations: list[dict], nodes: list[dict], docs) -> tuple[list[dict], list[dict]]:
    idx = _index(nodes)
    edges, rejects = [], []
    seen = set()
    for r in relations:
        sid = r["source_id"]
        subj = _resolve(idx, sid, r.get("subject_surface", ""), r.get("subject_label"))
        obj = _resolve(idx, sid, r.get("object_surface", ""), r.get("object_label"))
        if not subj or not obj:
            rejects.append({**r, "reject": "unresolved_endpoint",
                            "detail": f"主语={bool(subj)} 宾语={bool(obj)}，且该来源中无同名实体"})
            continue
        if subj["node_id"] == obj["node_id"]:
            rejects.append({**r, "reject": "self_loop", "detail": "主语与宾语归一后为同一节点"})
            continue
        dedupe = (r["type"], subj["node_id"], obj["node_id"], sid, r.get("paragraph_id"))
        if dedupe in seen:
            continue
        seen.add(dedupe)
        edge_id = "e-" + digest(r["type"], subj["node_id"], obj["node_id"], sid, r.get("paragraph_id") or "")
        edges.append({
            "edge_id": edge_id,
            "type": r["type"],
            "subject": subj["node_id"],
            "subject_label": subj["label"],
            "subject_type": subj["type"],
            "object": obj["node_id"],
            "object_label": obj["label"],
            "object_type": obj["type"],
            "source_id": sid,
            "paragraph_id": r.get("paragraph_id"),
            "quote": r.get("quote", ""),
            "strength": r.get("strength", "direct"),
            "polarity": r.get("polarity", "asserted"),
            "qualifiers": r.get("qualifiers") or {},
        })
    edges.sort(key=lambda e: (e["source_id"], e["paragraph_id"] or "", e["type"]))
    return edges, rejects


STUDY_ALIASES = {"study", "this study", "the present study", "本研究"}
PAPER_ALIASES = {"paper", "this paper", "本文", "article"}


def _resolve(idx: dict, sid: str, surface: str, label: str | None) -> dict | None:
    """Resolve a surface to a node of the same source.

    'study' / 'paper' are reserved placeholders: they point at the structural STUDY/PAPER
    node of that source, so a relation can be written without inventing an entity row.
    """
    for cand in (surface, label):
        if not cand:
            continue
        low = cand.strip().lower()
        if low in STUDY_ALIASES:
            hit = idx.get((sid, "__study__"))
            if hit:
                return hit[0]
        if low in PAPER_ALIASES:
            hit = idx.get((sid, "__paper__"))
            if hit:
                return hit[0]
        hits = idx.get((sid, key(cand)))
        if hits:
            exact = [h for h in hits if h["label"] == cand or cand in h["aliases"]]
            return (exact or hits)[0]
    return None


def structural_nodes(docs, nodes: list[dict]) -> list[dict]:
    """One PAPER and one STUDY node per source, plus authored_by edges, all id-stable."""
    out = []
    for doc in docs:
        family = (doc.authors[0].split()[0] if doc.authors else doc.source_id)
        paper = {
            "node_id": "p-" + digest("PAPER", doc.source_id),
            "type": "PAPER", "subtype": "", "label": doc.title or doc.source_id,
            "scope": "source", "aliases": [], "sources": [doc.source_id], "mentions": [],
            "merge_basis": [], "merge_log": [], "implicit": False, "confidence": "high",
            "attributes": {"doi": doc.doi, "year": doc.year, "license": doc.license,
                           "authors": doc.authors},
        }
        study = {
            "node_id": "s-" + digest("STUDY", doc.source_id),
            "type": "STUDY", "subtype": "", "label": f"{family} {doc.year or ''} 研究".strip(),
            "scope": "source", "aliases": [], "sources": [doc.source_id], "mentions": [],
            "merge_basis": [], "merge_log": [], "implicit": False, "confidence": "high",
            "attributes": {"source_id": doc.source_id},
        }
        out.extend([paper, study])
    return nodes + out


def structural_edges(docs, nodes: list[dict]) -> list[dict]:
    by_source_paper = {n["sources"][0]: n for n in nodes if n["type"] == "PAPER"}
    by_source_study = {n["sources"][0]: n for n in nodes if n["type"] == "STUDY"}
    edges = []
    for doc in docs:
        paper = by_source_paper.get(doc.source_id)
        study = by_source_study.get(doc.source_id)
        if paper and study:
            edges.append({
                "edge_id": "e-" + digest("part_of", study["node_id"], paper["node_id"]),
                "type": "part_of", "subject": study["node_id"], "subject_label": study["label"],
                "subject_type": "STUDY", "object": paper["node_id"], "object_label": paper["label"],
                "object_type": "PAPER", "source_id": doc.source_id, "paragraph_id": None,
                "quote": "", "strength": "direct", "polarity": "asserted",
                "qualifiers": {"note": "结构性关系：研究属于论文"},
            })
    return edges


def graph_stats(nodes: list[dict], edges: list[dict], docs) -> dict:
    by_type: dict[str, int] = {}
    for n in nodes:
        by_type[n["type"]] = by_type.get(n["type"], 0) + 1
    by_rel: dict[str, int] = {}
    for e in edges:
        by_rel[e["type"]] = by_rel.get(e["type"], 0) + 1
    cited: dict[str, set] = {}
    words: dict[str, int] = {}
    for doc in docs:
        words[doc.source_id] = sum(len(p["text"].split()) for p in doc.paragraphs)
    for n in nodes:
        for m in n["mentions"]:
            cited.setdefault(m["source_id"], set()).add(m["paragraph_id"])
    for e in edges:
        if e["paragraph_id"]:
            cited.setdefault(e["source_id"], set()).add(e["paragraph_id"])
    coverage = {}
    for doc in docs:
        total = len(doc.paragraphs)
        have = len(cited.get(doc.source_id, set()))
        coverage[doc.source_id] = {
            "paragraphs": total, "paragraphs_cited": have,
            "ratio": round(have / total, 3) if total else 0.0,
            "words": words[doc.source_id],
            "entities_per_1k_words": round(
                sum(1 for n in nodes if doc.source_id in n["sources"]) * 1000 / words[doc.source_id], 1
            ) if words[doc.source_id] else 0.0,
        }
    return {
        "nodes": len(nodes),
        "edges": len(edges),
        "by_type": dict(sorted(by_type.items())),
        "by_relation": dict(sorted(by_rel.items())),
        "coverage": coverage,
        "cross_source_nodes": sum(1 for n in nodes if len(n["sources"]) > 1),
    }


def edge_signature_ok(edges: list[dict], schema_mod) -> list[dict]:
    bad = []
    for e in edges:
        ok, why = schema_mod.check_relation(e["type"], e["subject_type"], e["object_type"])
        if not ok:
            bad.append({"edge_id": e["edge_id"], "reason": why})
    return bad
