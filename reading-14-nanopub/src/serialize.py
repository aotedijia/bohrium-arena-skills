"""Serialize claims as nanopublications in TriG.

Each claim becomes one nanopublication with the four standard graphs: head,
assertion, provenance, publication info. The assertion graph carries both the
n-ary claim node (subject / relation / object / qualifiers) and the plain
subject-predicate-object triple, so a downstream tool can take whichever shape it
needs without re-parsing the paper.
"""
from __future__ import annotations

import assertion

import re
from datetime import datetime, timezone

PREFIXES = """@prefix np: <http://www.nanopub.org/nschema#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix bohr: <https://w3id.org/bohrium/ns#> .
"""
BASE = "https://w3id.org/bohrium/arc/"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
SKILL = "nanopub-claim-extraction"


def slug(text: str, fallback: str = "case") -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", (text or "").strip()).strip("-").lower()
    return s[:40] or fallback


def lit(value: str) -> str:
    s = (value or "").replace("\\", "\\\\").replace('"', '\\"')
    s = re.sub(r"[\r\n\t]+", " ", s).strip()
    return f'"{s}"'


def local(cid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "_", cid)


def nanopub(case_slug: str, claim: dict, meta: dict, stamp: str) -> str:
    cid = local(claim["id"])
    base = f"{BASE}{case_slug}/np/{cid}/"
    subj_uri = f"<{base}subject>"
    obj_uri = f"<{base}object>"
    rel = claim["relation"]
    rel_uri = f"bohr:{rel}"
    aid = claim.get("assertion_id") or assertion.assertion_id(claim)
    conf = assertion.confidence(claim)
    ev = claim.get("evidence") or {}
    lines = [
        f"# --- {claim['id']} ---",
        f"<{base}Head> {{",
        f"  <{base}> a np:Nanopublication ;",
        f"      np:hasAssertion <{base}assertion> ;",
        f"      np:hasProvenance <{base}provenance> ;",
        f"      np:hasPublicationInfo <{base}pubinfo> .",
        "}",
        "",
        f"<{base}assertion> {{",
        f"  <{base}claim> a bohr:Claim ;",
        f"      rdfs:label {lit(claim['text'])} ;",
        f"      bohr:assertionId {lit(aid)} ;",
        f"      bohr:confidence {lit(conf['level'])} ;",
        f"      bohr:subject {subj_uri} ;",
        f"      bohr:relation {rel_uri} ;",
        f"      bohr:object {obj_uri} .",
        f"  {subj_uri} {rel_uri} {obj_uri} .",
        f"  {subj_uri} a bohr:{claim['subject']['type'].title()} ;",
        f"      rdfs:label {lit(claim['subject']['label'])} .",
        f"  {obj_uri} a bohr:{claim['object']['type'].title()} ;",
        f"      rdfs:label {lit(claim['object']['label'])} .",
    ]
    q = claim.get("qualifiers") or {}
    if q.get("condition"):
        lines.append(f"  <{base}claim> bohr:condition {lit(q['condition'])} .")
    if q.get("scope"):
        lines.append(f"  <{base}claim> bohr:scope {lit(q['scope'])} .")
    lines += [
        "}",
        "",
        f"<{base}provenance> {{",
        f"  <{base}assertion> prov:wasDerivedFrom <{base}source> ;",
        f"      prov:wasGeneratedBy <{BASE}agent/{SKILL}> .",
        f"  <{base}source> a bohr:SourceBlock ;",
        f"      bohr:page {int(ev.get('page') or 1)} ;",
    ]
    if ev.get("block_id") is not None:
        lines.append(f"      bohr:blockId {int(ev['block_id'])} ;")
    if ev.get("table_id"):
        lines.append(f"      bohr:tableId {lit(str(ev['table_id']))} ;")
    if ev.get("figure_id"):
        lines.append(f"      bohr:figureId {lit(str(ev['figure_id']))} ;")
    lines += [
        f"      bohr:section {lit(ev.get('section', ''))} ;",
        f"      bohr:evidenceType {lit(ev.get('type', 'direct'))} ;",
        f"      bohr:quote {lit(ev.get('quote', ''))} ;",
        f"      bohr:paper <{base}paper> .",
        f"  <{base}paper> a bohr:Paper ;",
        f"      dct:title {lit(meta.get('title') or '')} ;",
    ]
    if meta.get("authors"):
        for a in meta["authors"]:
            lines.append(f"      dct:creator {lit(a)} ;")
    if meta.get("year"):
        lines.append(f'      dct:issued "{meta["year"]}"^^xsd:gYear ;')
    if meta.get("version"):
        lines.append(f"      bohr:version {lit(str(meta['version']))} ;")
    if meta.get("doi"):
        lines.append(f"      bohr:doi {lit(meta['doi'])} ;")
    if meta.get("arxiv_id"):
        lines.append(f"      bohr:arxivId {lit(meta['arxiv_id'])} ;")
    if meta.get("sha256_16"):
        lines.append(f"      bohr:sourceHash {lit(meta['sha256_16'])} ;")
    lines += [
        f"      bohr:file {lit(meta.get('file') or '')} .",
        "}",
        "",
        f"<{base}pubinfo> {{",
        f"  <{base}> prov:wasAttributedTo <{BASE}agent/{SKILL}> ;",
        f'      prov:generatedAtTime "{stamp}"^^xsd:dateTime ;',
        f"      dct:license <{LICENSE}> ;",
        f"      bohr:confidenceBasis {lit(conf['basis'])} .",
        "}",
        "",
    ]
    return "\n".join(lines)


def serialize(case_id: str, claims: list[dict], meta: dict, timestamp: str | None = None) -> str:
    case_slug = slug(case_id)
    stamp = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = [PREFIXES]
    for claim in claims:
        body.append(nanopub(case_slug, claim, meta, stamp))
    return "\n".join(body)


def shape_report(trig: str, claims: list[dict]) -> dict:
    """Cheap structural check that does not need an RDF parser."""
    heads = trig.count("np:Nanopublication")
    asserts = trig.count("np:hasAssertion")
    provs = trig.count("np:hasProvenance")
    infos = trig.count("np:hasPublicationInfo")
    return {
        "claims": len(claims),
        "heads": heads,
        "assertion_links": asserts,
        "provenance_links": provs,
        "pubinfo_links": infos,
        "balanced_braces": trig.count("{") == trig.count("}"),
        "graphs": trig.count(" {"),
        "ok": heads == len(claims) == asserts == provs == infos and trig.count("{") == trig.count("}"),
    }
