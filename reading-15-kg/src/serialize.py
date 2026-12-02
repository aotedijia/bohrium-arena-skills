"""Export the graph: JSON for tools, TriG for RDF consumers, CSV for eyeballing.

Source scope is structural in the TriG export: each paper gets its own named graph, and each
edge also appears as a reified `bohr:Statement` carrying source, paragraph and quote. That way
a downstream SPARQL query cannot silently pool two papers' assertions.
"""
from __future__ import annotations

import csv
from pathlib import Path

from util import digest

PREFIXES = """@prefix bohr: <https://w3id.org/bohrium/kg#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix dcterms: <http://purl.org/dc/terms/> .
"""

TYPE_IRI = {
    "PAPER": "bohr:Paper", "PERSON": "bohr:Person", "STUDY": "bohr:Study",
    "MATERIAL": "bohr:Material", "METHOD": "bohr:Method", "TASK": "bohr:Task",
    "DATASET": "bohr:Dataset", "METRIC": "bohr:Metric", "VALUE": "bohr:Value",
    "FINDING": "bohr:Finding",
}


def lit(text: str) -> str:
    if text is None:
        return '""'
    s = str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")
    return f'"{s}"'


def node_iri(node_id: str) -> str:
    return f"<urn:bohr:node:{node_id}>"


def _graph_name(source_id: str) -> str:
    return f"<urn:bohr:graph:{source_id}>"


def to_trig(nodes: list[dict], edges: list[dict], docs, alignment: dict, case_id: str) -> str:
    out = [PREFIXES, ""]
    out.append(f"<urn:bohr:graph:alignment> {{\n  <urn:bohr:alignment:{case_id}> a bohr:Alignment ;\n")
    out.append(f"      bohr:merges {len(alignment.get('merges', []))} ;\n")
    out.append(f"      bohr:blocked {len(alignment.get('conflicts', []))} ;\n")
    out.append(f"      bohr:pendingReview {len(alignment.get('review', []))} .\n")
    for m in alignment.get("merges", [])[:200]:
        rid = f"<urn:bohr:merge:m-{digest(m['kind'], *m['surfaces'], n=12)}>"
        out.append(f"  {rid} a bohr:MergeDecision ;\n"
                   f"      bohr:basis {lit(m['kind'])} ;\n"
                   f"      bohr:surfaces {lit(' | '.join(m['surfaces']))} ;\n"
                   f"      bohr:inSources {lit(', '.join(m['sources']))} ;\n"
                   f"      bohr:evidenceQuote {lit((m.get('evidence') or {}).get('quote', ''))} .\n")
    for c in alignment.get("conflicts", [])[:200]:
        label = c.get("surfaces") or [c.get("abbr", "")]
        rid = f"<urn:bohr:conflict:c-{digest(c['kind'], *label, n=12)}>"
        out.append(f"  {rid} a bohr:BlockedMerge ;\n"
                   f"      bohr:basis {lit(c['kind'])} ;\n"
                   f"      bohr:surfaces {lit(' | '.join(c.get('surfaces') or [c.get('abbr', '')]))} ;\n"
                   f"      bohr:reason {lit(c.get('reason', ''))} .\n")
    out.append("}\n")

    for doc in docs:
        sid = doc.source_id
        out.append(f"{_graph_name(sid)} {{")
        out.append(f"  <urn:bohr:paper:{sid}> a bohr:Paper ;")
        out.append(f"      rdfs:label {lit(doc.title or sid)} ;")
        out.append(f"      dcterms:identifier {lit(doc.doi)} ;")
        out.append(f"      bohr:sourceId {lit(sid)} ;")
        out.append(f"      bohr:license {lit(doc.license)} .")
        for n in nodes:
            if sid not in n["sources"]:
                continue
            out.append(f"  {node_iri(n['node_id'])} a {TYPE_IRI.get(n['type'], 'bohr:Entity')} ;")
            out.append(f"      rdfs:label {lit(n['label'])} ;")
            if n.get("subtype"):
                out.append(f"      bohr:subtype {lit(n['subtype'])} ;")
            for a in n.get("aliases", []):
                out.append(f"      bohr:alias {lit(a)} ;")
            out.append(f"      bohr:confidence {lit(n.get('confidence', ''))} .")
        for e in edges:
            if e["source_id"] != sid:
                continue
            pred = f"bohr:{e['type']}"
            out.append(f"  {node_iri(e['subject'])} {pred} {node_iri(e['object'])} .")
            out.append(f"  <urn:bohr:stmt:{e['edge_id']}> a bohr:Statement ;")
            out.append(f"      bohr:subject {node_iri(e['subject'])} ;")
            out.append(f"      bohr:predicate {pred} ;")
            out.append(f"      bohr:object {node_iri(e['object'])} ;")
            out.append(f"      bohr:sourceId {lit(sid)} ;")
            out.append(f"      bohr:paragraphId {lit(e.get('paragraph_id') or '')} ;")
            out.append(f"      bohr:quote {lit(e.get('quote', ''))} ;")
            out.append(f"      bohr:strength {lit(e.get('strength', 'direct'))} .")
        out.append("}\n")
    return "\n".join(out)


def to_csv(nodes: list[dict], edges: list[dict], out_dir: Path) -> None:
    with (out_dir / "nodes.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["node_id", "type", "subtype", "label", "aliases", "sources", "mentions",
                    "confidence", "merge_basis"])
        for n in nodes:
            w.writerow([n["node_id"], n["type"], n["subtype"], n["label"], " | ".join(n["aliases"]),
                        ",".join(n["sources"]), len(n["mentions"]), n.get("confidence", ""),
                        ",".join(n.get("merge_basis", []))])
    with (out_dir / "edges.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["edge_id", "type", "subject_label", "subject_type", "object_label", "object_type",
                    "source_id", "paragraph_id", "strength", "evidence_kind", "quote"])
        for e in edges:
            # an edge either quotes the sentence it came from, or is structural (derived from a
            # paragraph belonging to a document); the two must not look alike to a reviewer
            kind = e.get("evidence_kind") or ("quote" if (e.get("quote") or "").strip() else "structural")
            w.writerow([e["edge_id"], e["type"], e["subject_label"], e["subject_type"],
                        e["object_label"], e["object_type"], e["source_id"], e.get("paragraph_id") or "",
                        e.get("strength", ""), kind, e.get("quote", "")[:200]])


def to_json(nodes: list[dict], edges: list[dict], docs, alignment: dict, stats: dict, case_id: str) -> dict:
    return {
        "case_id": case_id,
        "schema": {
            "node_types": sorted({n["type"] for n in nodes}),
            "relations": sorted({e["type"] for e in edges}),
            "invariants": [
                "节点按类型+归一表述分配稳定 ID，登记于 registry.json，增量加入新论文不重编号",
                "STUDY/DATASET/VALUE 按论文隔离，跨篇不合并",
                "每条边带 source_id、paragraph_id 与原文短引，边不跨篇合并",
            ],
        },
        "sources": [d.as_dict() for d in docs],
        "stats": stats,
        "nodes": nodes,
        "edges": edges,
        "alignment": {k: alignment.get(k, []) for k in ("merges", "conflicts", "review", "node_collapses")},
    }
