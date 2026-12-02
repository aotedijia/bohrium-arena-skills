"""Entry point: two papers -> entities/relations with evidence -> queried, exported graph.

    prepare   case + materials -> work sheets (entities/relations) + corpus.json
    apply     work/*.jsonl     -> extraction.json (validated against the source text)
    finish    extraction.json  -> graph.json + graph.trig + queries.json + checks.json + result.json

`prepare` never invents graph content: it only indexes the corpus and points at candidate
spans. Between `apply` and `finish` the extraction model fills the work sheets.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import align as align_mod  # noqa: E402
import extract_io  # noqa: E402
import graph as graph_mod  # noqa: E402
import query as query_mod  # noqa: E402
import review as review_mod  # noqa: E402
import schema  # noqa: E402
import serialize  # noqa: E402
from candidates import paragraph_candidates, select_relation_paragraphs, sentence_split  # noqa: E402
from emit import load_contract, map_field  # noqa: E402
from material import Doc, load_corpus  # noqa: E402
from util import contains, norm, read_json, write_json  # noqa: E402

SKIP_SECTIONS = ("supporting information", "acknowledg", "reference", "funding",
                 "competing interest", "author contribution", "figure legend", "table legend",
                 "supporting", "abbreviation")
PRIORITY_SECTIONS = ("result", "method", "discussion", "结果", "方法", "讨论", "materials and methods")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="两篇论文 -> 带证据的知识图谱 + 可执行查询")
    ap.add_argument("phase", nargs="?", default="auto", choices=["auto", "prepare", "apply", "finish"])
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--max-paragraphs", type=int, default=30, help="每篇用于实体抽取的段落上限")
    ap.add_argument("--max-relations", type=int, default=12, help="每篇用于关系抽取的段落上限")
    ap.add_argument("--sources", default=None, help="只构建这些来源，逗号分隔（用于增量对比）")
    args = ap.parse_args(argv)

    out_dir = Path(args.out)
    work_dir = Path(args.work)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case)

    phase = args.phase
    if phase == "auto":
        phase = "finish" if (out_dir / "extraction.json").exists() else "prepare"
    if phase == "prepare":
        return _prepare(args, case_path, work_dir, out_dir)
    if phase == "apply":
        return _apply(args, work_dir, out_dir)
    return _finish(args, case_path, work_dir, out_dir)


# --------------------------------------------------------------------------- prepare
def _prepare(args, case_path: Path, work_dir: Path, out_dir: Path) -> int:
    corpus = _corpus(case_path, Path(args.input))
    docs: list[Doc] = corpus["docs"]
    if not docs:
        _write_result(out_dir, {
            "case_id": _case_id(case_path), "status": "failed",
            "error": "no usable paragraphs",
            "limits": ["输入缺失：未在输入目录中找到可解析的正文段落"] + corpus["notes"],
            "stats": {"nodes": 0, "edges": 0},
        }, case_path, out_dir)
        print("failed: no paragraphs")
        return 2

    selected: dict[str, list[dict]] = {}
    rel_selected: dict[str, list[dict]] = {}
    for doc in docs:
        picked = _select(doc, args.max_paragraphs)
        selected[doc.source_id] = picked
        rp = select_relation_paragraphs(picked, args.max_relations)
        for p in rp:
            p["_sentences"] = sentence_split(p["text"])[:4]
        rel_selected[doc.source_id] = rp

    cands: dict[str, dict] = {}
    for doc in docs:
        cands[doc.source_id] = {p["paragraph_id"]: paragraph_candidates(p["text"]) for p in doc.paragraphs}

    (work_dir / "00_corpus.md").write_text(_corpus_md(docs, corpus, selected, rel_selected), encoding="utf-8")
    for doc in docs:
        text = extract_io.skeleton(doc, selected[doc.source_id], cands[doc.source_id],
                                   rel_selected[doc.source_id])
        (work_dir / f"10_extract_{doc.source_id}.md").write_text(text, encoding="utf-8")
        for name, body in (
            (f"entities_{doc.source_id}.jsonl", _jsonl_stub(doc, "entities")),
            (f"relations_{doc.source_id}.jsonl", _jsonl_stub(doc, "relations")),
        ):
            path = work_dir / name
            if not path.exists():
                path.write_text(body, encoding="utf-8")

    write_json(out_dir / "corpus.json", {
        "case_id": _case_id(case_path),
        "notes": corpus["notes"], "missing": corpus["missing"],
        "docs": [dict(d.as_dict(), paragraphs=d.paragraphs) for d in docs],
    })

    plan = {sid: {"entity_paragraphs": len(selected[sid]), "relation_paragraphs": len(rel_selected[sid])}
            for sid in selected}
    result = {
        "case_id": _case_id(case_path),
        "status": "partial",
        "stats": {"sources": len(docs), "paragraphs": sum(len(d.paragraphs) for d in docs), "nodes": 0, "edges": 0},
        "sources": [d.as_dict() for d in docs],
        "plan": plan,
        "notes": corpus["notes"],
        "limits": ["尚未抽取：当前只有段落索引与候选表述，图谱为空"] + corpus["missing"],
        "corpus": "corpus.json",
        "work_sheets": [f"10_extract_{d.source_id}.md" for d in docs],
        "next_step": "按 work/10_extract_*.md 的规则写 entities_*.jsonl 与 relations_*.jsonl，"
                     "再运行 python src/cli.py apply && python src/cli.py finish",
    }
    result.update(_contract(case_path, out_dir, result))
    _write_result(out_dir, result, case_path, out_dir)
    print(f"prepared sources={len(docs)} paragraphs={result['stats']['paragraphs']} -> {work_dir}")
    return 0


def _select(doc: Doc, limit: int) -> list[dict]:
    """Prefer paragraphs that carry methods/results and concrete numbers, then reading order.

    Taking the first N paragraphs of a paper wastes the budget on the introduction: the
    sentences that name methods, cohorts and metrics sit in Methods and Results.
    """
    def score(p: dict) -> int:
        sec = (p.get("section") or "").lower()
        if any(s in sec for s in SKIP_SECTIONS):
            return -10
        s = 2 if any(k in sec for k in PRIORITY_SECTIONS) else 1
        text = p["text"].lower()
        if any(w in text for w in ("sensitivity", "specificity", "auc", "p =", "p<", "confidence interval")):
            s += 2
        if re.search(r"\d+(?:\.\d+)?\s*%", text) or re.search(r"\bn\s*=\s*\d+", text):
            s += 1
        if any(w in text for w in ("we used", "was performed", "were analysed", "were analyzed",
                                   "we determined", "using the")):
            s += 1
        return s

    ranked = sorted(doc.paragraphs, key=lambda p: (-score(p), p["order"]))
    keep = [p for p in ranked if score(p) > 0][:limit]
    return sorted(keep, key=lambda p: p["order"])


def _jsonl_stub(doc: Doc, kind: str) -> str:
    sid = doc.source_id
    if kind == "entities":
        sample = {"source_id": sid, "paragraph_id": "<段ID>", "type": "METHOD", "subtype": "assay",
                  "surface": "<原文表述>", "quote": "<原文短引>", "strength": "direct"}
    else:
        sample = {"source_id": sid, "paragraph_id": "<段ID>", "type": "uses_method",
                  "subject_surface": "<原文表述>", "subject_type": "STUDY",
                  "object_surface": "<原文表述>", "object_type": "METHOD",
                  "quote": "<覆盖两端的原文短引>", "qualifiers": {}}
    return ("// 每行一个 JSON 对象；以 // 开头的行会被忽略。示例行保持注释状态。\n"
            f"// {json.dumps(sample, ensure_ascii=False)}\n")


def _corpus_md(docs, corpus, selected, rel_selected) -> str:
    lines = ["# 语料索引", "", "| source | DOI | 年份 | 段落 | 实体抽取段 | 关系抽取段 | 段落 ID 来源 |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for d in docs:
        lines.append(f"| {d.source_id} | {d.doi or '未提供'} | {d.year or '-'} | {len(d.paragraphs)} | "
                     f"{len(selected[d.source_id])} | {len(rel_selected[d.source_id])} | {d.id_source} |")
    lines += ["", "题名：", ""]
    for d in docs:
        lines.append(f"- **{d.source_id}**：{d.title or '（未提供）'}")
        if d.authors:
            lines.append(f"  - 作者：{', '.join(d.authors[:6])}{' 等' if len(d.authors) > 6 else ''}")
    if corpus["notes"]:
        lines += ["", "输入识别记录：", ""] + [f"- {n}" for n in corpus["notes"]]
    if corpus["missing"]:
        lines += ["", "缺失与风险：", ""] + [f"- {m}" for m in corpus["missing"]]
    lines += ["", "## 段落清单", ""]
    for d in docs:
        lines += [f"### {d.source_id}", "", "| 段落 ID | 章节 | 词数 | 抽取 |", "| --- | --- | --- | --- |"]
        picked = {p["paragraph_id"] for p in selected[d.source_id]}
        rel = {p["paragraph_id"] for p in rel_selected[d.source_id]}
        for p in d.paragraphs:
            mark = ("实体+关系" if p["paragraph_id"] in rel else "实体") if p["paragraph_id"] in picked else "-"
            lines.append(f"| {p['paragraph_id']} | {(p.get('section') or '')[:40]} | "
                         f"{len(p['text'].split())} | {mark} |")
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- apply
def _apply(args, work_dir: Path, out_dir: Path) -> int:
    corpus_path = out_dir / "corpus.json"
    if not corpus_path.exists():
        print("failed: 先运行 prepare")
        return 2
    docs = _docs_from_json(read_json(corpus_path)["docs"])
    report = extract_io.apply_rows(work_dir, docs)
    write_json(out_dir / "extraction.json", report)
    print(f"applied entities={len(report['entities'])}/{report['entity_rows']} "
          f"relations={len(report['relations'])}/{report['relation_rows']} "
          f"rejected={len(report['rejected_entities']) + len(report['rejected_relations'])}")
    if report["by_reason"]:
        print("reject reasons:", report["by_reason"])
    return 0 if (report["entities"] or report["relations"]) else 1


# --------------------------------------------------------------------------- finish
def _finish(args, case_path: Path, work_dir: Path, out_dir: Path) -> int:
    corpus_path = out_dir / "corpus.json"
    ext_path = out_dir / "extraction.json"
    if not corpus_path.exists():
        print("failed: 缺少 corpus.json，先运行 prepare")
        _write_result(out_dir, {"case_id": _case_id(case_path), "status": "failed",
                                "limits": ["缺少 corpus.json"], "stats": {"nodes": 0, "edges": 0}},
                      case_path, out_dir)
        return 2
    corpus = read_json(corpus_path)
    docs = _docs_from_json(corpus["docs"])
    if args.sources:
        wanted = {s.strip() for s in args.sources.split(",") if s.strip()}
        docs = [d for d in docs if d.source_id in wanted]
    if not docs:
        print("failed: 没有可用来源")
        return 2

    ext = read_json(ext_path) if ext_path.exists() else {"entities": [], "relations": []}
    sid_ok = {d.source_id for d in docs}
    entities = [e for e in ext.get("entities", []) if e["source_id"] in sid_ok]
    relations = [r for r in ext.get("relations", []) if r["source_id"] in sid_ok]

    registry = graph_mod.Registry(out_dir / "registry.json")
    before = _previous_nodes(out_dir)

    alignment = align_mod.cluster(entities, docs) if entities else {
        "clusters": [], "merges": [], "conflicts": [], "review": [], "bases": {}}
    if alignment["clusters"]:
        nodes, collapses = graph_mod.assign_nodes(alignment["clusters"], registry, docs)
    else:
        nodes, collapses = [], []
    alignment["node_collapses"] = collapses
    nodes = graph_mod.structural_nodes(docs, nodes)
    edges, edge_rejects = graph_mod.build_edges(relations, nodes, docs)
    edges += graph_mod.structural_edges(docs, nodes)
    stats = graph_mod.graph_stats(nodes, edges, docs)

    queries = query_mod.run_all(nodes, edges, docs, alignment, stats)
    write_json(out_dir / "queries.json", queries)
    (out_dir / "queries.md").write_text(query_mod.render_markdown(queries, docs), encoding="utf-8")
    write_json(out_dir / "alignment.json", {
        "bases": alignment.get("bases", {}),
        "merges": alignment.get("merges", []),
        "conflicts": alignment.get("conflicts", []),
        "review": alignment.get("review", []),
        "node_collapses": collapses,
        "note": "合并只认 schema 中的四种依据；无依据的相似一律不合并",
    })
    g = serialize.to_json(nodes, edges, docs, alignment, stats, _case_id(case_path))
    write_json(out_dir / "graph.json", g)
    (out_dir / "graph.trig").write_text(
        serialize.to_trig(nodes, edges, docs, alignment, _case_id(case_path)), encoding="utf-8")
    serialize.to_csv(nodes, edges, out_dir)
    try:  # reviewer-facing views only; never let them break the graph outputs
        review_counts = review_mod.write_all(out_dir, nodes, edges, queries, docs, alignment, stats)
    except Exception as exc:  # noqa: BLE001
        review_counts = {"error": "%s: %s" % (type(exc).__name__, exc)}

    checks = _checks(nodes, edges, docs, queries, out_dir, before, registry, collapses)
    write_json(out_dir / "checks.json", checks)

    rejected = ext.get("rejected_entities", []) + ext.get("rejected_relations", []) + edge_rejects
    limits = []
    if rejected:
        limits.append(f"{len(rejected)} 行抽取未通过核验（引文不匹配/类型或方向不合规），未进入图谱，明细见 extraction.json")
    if alignment.get("review"):
        limits.append(f"{len(alignment['review'])} 组跨篇表述字面相近但缺少合并依据，保留为待复核，未合并")
    if alignment.get("conflicts"):
        limits.append(f"{len(alignment['conflicts'])} 组同形/同名冲突被阻断，未合并（见 alignment.json）")
    for doc in docs:
        cov = stats["coverage"][doc.source_id]
        if cov["ratio"] < 1:
            limits.append(f"{doc.source_id} 仅 {cov['paragraphs_cited']}/{cov['paragraphs']} 段被引用，"
                          f"其余段落未进入图谱")
    if not checks["trig_balanced"]:
        limits.append("TriG 括号不平衡，导出文件可能不完整")
    if checks["rdf"]["parsed"] is None:
        limits.append("未安装 rdflib，跳过 RDF 语法解析（结构自检仍执行）")
    elif not checks["rdf"].get("ok"):
        limits.append(f"rdflib 解析失败：{checks['rdf'].get('error')}")
    limits.append("实体与关系的语义正确性由引文子串校验和类型/方向约束保证，仍需人工抽查")

    status = "failed" if not edges else ("success" if checks["ok"] else "partial")
    result = {
        "case_id": _case_id(case_path),
        "status": status,
        "stats": stats,
        "sources": [d.as_dict() for d in docs],
        "checks": checks,
        "limits": limits,
        "graph": "graph.json",
        "graph_trig": "graph.trig",
        "nodes": "nodes.csv",
        "edges": "edges.csv",
        "queries": "queries.json",
        "alignment": "alignment.json",
        "evidence": "edges.csv",
        "notes": corpus.get("notes", []),
    }
    result.update(_contract(case_path, out_dir, result))
    _write_result(out_dir, result, case_path, out_dir)
    print(f"finished nodes={stats['nodes']} edges={stats['edges']} queries={len(queries)} "
          f"status={status} -> {out_dir/'graph.json'}")
    return 0


def _checks(nodes, edges, docs, queries, out_dir: Path, before: dict, registry, collapses: list[dict]) -> dict:
    paras = {(d.source_id, p["paragraph_id"]): p["text"] for d in docs for p in d.paragraphs}
    bad_quotes = []
    for n in nodes:
        for m in n["mentions"]:
            text = paras.get((m["source_id"], m["paragraph_id"]))
            if text is None or not contains(text, m["quote"]):
                bad_quotes.append({"kind": "mention", "node": n["node_id"], "source": m["source_id"],
                                   "paragraph": m["paragraph_id"]})
    for e in edges:
        if not e.get("paragraph_id"):
            continue
        text = paras.get((e["source_id"], e["paragraph_id"]))
        if text is None or not contains(text, e["quote"]):
            bad_quotes.append({"kind": "edge", "edge": e["edge_id"], "source": e["source_id"],
                               "paragraph": e["paragraph_id"]})
    sig = graph_mod.edge_signature_ok(edges, schema)
    per_source = {d.source_id: sum(1 for e in edges if e["source_id"] == d.source_id) for d in docs}
    live = {n["node_id"] for n in nodes}
    absorbed = {c["absorbed"]: c["kept"] for c in collapses}
    preserved = sum(1 for nid in before if nid in live or nid in absorbed)
    lost = [nid for nid in before if nid not in live and nid not in absorbed]
    trig_path = out_dir / "graph.trig"
    trig_text = trig_path.read_text(encoding="utf-8") if trig_path.exists() else ""
    ok = (not bad_quotes and not sig and all(v > 0 for v in per_source.values())
          and len(queries) >= 3 and _balanced(trig_text))
    quote_edges = sum(1 for e in edges if (e.get("quote") or "").strip())
    quote_ratio = round(quote_edges / len(edges), 3) if edges else 0.0
    answered = sum(1 for q in queries if q.get("rows"))
    coverage = {
        "node_types": sorted({n["type"] for n in nodes}),
        "relation_types": sorted({e["type"] for e in edges}),
        "queries_total": len(queries),
        "queries_answered": answered,
        "queries_answer_ratio": round(answered / len(queries), 3) if queries else 0.0,
        "edges_with_quote": quote_edges,
        "edges_structural": len(edges) - quote_edges,
        "quote_ratio": quote_ratio,
        "paragraphs_cited": len({(m["source_id"], m["paragraph_id"]) for n in nodes for m in n["mentions"]}),
        "paragraphs_total": sum(len(d.paragraphs) for d in docs),
        "thresholds": {"quote_ratio": 0.8, "queries_answer_ratio": 0.6},
        "ok": quote_ratio >= 0.8 and (not queries or answered / len(queries) >= 0.6),
    }
    return {
        "ok": ok and coverage["ok"],
        "quotes_ok": not bad_quotes,
        "bad_quotes": bad_quotes[:20],
        "signatures_ok": not sig,
        "bad_signatures": sig[:20],
        "edges_per_source": per_source,
        "queries": len(queries),
        "trig_balanced": _balanced(trig_text),
        "coverage": coverage,
        "rdf": _rdf_check(trig_path),
        "id_stability": {"previous_nodes": len(before), "preserved": preserved,
                         "absorbed": len(absorbed), "lost": lost[:10],
                         "preserved_ratio": round(preserved / len(before), 3) if before else None},
        "with_paragraph": sum(1 for e in edges if e.get("paragraph_id")),
        "without_paragraph": sum(1 for e in edges if not e.get("paragraph_id")),
    }


def _balanced(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _rdf_check(path: Path) -> dict:
    try:
        from rdflib import Dataset  # type: ignore
    except ImportError:
        return {"parsed": None, "ok": None, "error": None}
    try:
        ds = Dataset()
        ds.parse(str(path), format="trig")
        return {"parsed": True, "ok": True,
                "triples": sum(1 for _ in ds.quads((None, None, None, None))),
                "graphs": len(list(ds.graphs()))}
    except Exception as exc:  # noqa: BLE001 - depends on rdflib version
        return {"parsed": True, "ok": False, "error": f"{type(exc).__name__}: {exc}"}


# --------------------------------------------------------------------------- helpers
def _previous_nodes(out_dir: Path) -> dict:
    """Node ids from the previous build, read from graph.json (not from the alias registry).

    The registry only remembers concept nodes; a rebuild has to account for every node it
    produced last time, including source-scoped ones.
    """
    path = out_dir / "graph.json"
    if not path.exists():
        return {}
    try:
        data = read_json(path)
        return {n["node_id"]: {"label": n.get("label", ""), "type": n.get("type", "")}
                for n in data.get("nodes", [])}
    except Exception:  # noqa: BLE001 - a broken previous graph must not block a rebuild
        return {}


def _corpus(case_path: Path, input_dir: Path) -> dict:
    corpus = load_corpus(case_path, input_dir)
    if not corpus["docs"] and input_dir != case_path.parent:
        alt = load_corpus(case_path, case_path.parent)
        if alt["docs"]:
            alt["notes"].append(f"输入目录 {input_dir} 无结果，改从 case.json 所在目录读取")
            return alt
    return corpus


def _docs_from_json(rows: list[dict]) -> list[Doc]:
    docs = []
    for row in rows:
        d = Doc(row["source_id"], row.get("label", ""))
        for attr in ("doi", "title", "year", "license", "sha256", "id_source"):
            setattr(d, attr, row.get(attr, ""))
        d.authors = row.get("authors", [])
        d.paths = row.get("paths", [])
        d.notes = row.get("notes", [])
        d.paragraphs = [dict(p) for p in row.get("paragraphs", [])]
        for i, p in enumerate(d.paragraphs):
            p.setdefault("order", i)
            p.setdefault("source_id", row["source_id"])
            p.setdefault("paragraph_id", p.get("pid") or f"p{i+1}")
        docs.append(d)
    return docs


def _contract(case_path: Path, out_dir: Path, result: dict) -> dict:
    _case, contract = load_contract(case_path if case_path.exists() else None)
    out: dict = {}
    unmapped = []
    for name in contract:
        low = name.lower()
        if "status" in low:
            out[name] = result.get("status")
            continue
        if "case" in low and "id" in low:
            out[name] = result.get("case_id")
            continue
        ok, val = map_field(name, out_dir)
        if ok:
            out[name] = val
        else:
            unmapped.append(name)
            out[name] = None
    if unmapped:
        out["contract_fields_unmapped"] = unmapped
    return out


def _case_id(case_path: Path) -> str:
    try:
        case = read_json(case_path)
        return str(case.get("case_id") or case.get("id") or case_path.stem)
    except Exception:  # noqa: BLE001
        return case_path.stem or "case"


def _write_result(out_dir: Path, result: dict, case_path: Path, _out: Path) -> None:
    result.setdefault("case_id", _case_id(case_path))
    write_json(out_dir / "result.json", result)


if __name__ == "__main__":
    raise SystemExit(main())
