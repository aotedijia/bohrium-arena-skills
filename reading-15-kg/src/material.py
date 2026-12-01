"""Turn whatever the case ships into one normalised corpus.

The case package is not fully specified: it may provide `material.json` (aggregate index),
`primary-material.json` / `secondary-material.json` (one paper each) and a publisher JATS
XML per paper. Paragraph keys, nesting and identifier fields vary. This module therefore
detects shapes instead of assuming one, records what it found in `notes`, and derives
paragraph ids only when the package does not supply them.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from util import digest, norm, read_json

PARA_TEXT_KEYS = ("text", "content", "body", "paragraph", "value", "sentence")
PARA_ID_KEYS = ("paragraph_id", "paragraphId", "para_id", "pid", "id", "n", "index")
SEC_KEYS = ("section", "section_title", "sectionTitle", "sec", "heading", "title")
PAPER_LIST_KEYS = ("papers", "documents", "sources", "materials", "corpus", "items", "records")
PAPER_ID_KEYS = ("source_id", "sourceId", "paper_id", "doi", "id", "name")


class Doc:
    def __init__(self, source_id: str, label: str = "") -> None:
        self.source_id = source_id
        self.label = label
        self.doi = ""
        self.title = ""
        self.authors: list[str] = []
        self.year = ""
        self.license = ""
        self.sha256 = ""
        self.paths: list[str] = []
        self.paragraphs: list[dict] = []
        self.id_source = ""
        self.notes: list[str] = []

    def as_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "label": self.label,
            "doi": self.doi,
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "license": self.license,
            "sha256": self.sha256,
            "paths": self.paths,
            "paragraphs": len(self.paragraphs),
            "id_source": self.id_source,
            "notes": self.notes,
        }


def _first(d: dict, keys) -> str:
    for k in keys:
        if k in d and isinstance(d[k], (str, int)) and str(d[k]).strip():
            return str(d[k]).strip()
    return ""


def _paragraphs_from(node, section: str = "") -> list[dict]:
    """Walk an arbitrary JSON node and collect paragraph-like leaves with their section path."""
    out: list[dict] = []

    if isinstance(node, str):
        if len(node.split()) >= 4:
            out.append({"section": section, "text": node})
        return out

    if isinstance(node, list):
        for item in node:
            out.extend(_paragraphs_from(item, section))
        return out

    if not isinstance(node, dict):
        return out

    text = _first(node, PARA_TEXT_KEYS)
    if text and not isinstance(node.get("paragraphs"), list) and not isinstance(node.get("sections"), list):
        out.append({
            "pid": _first(node, PARA_ID_KEYS),
            "section": _first(node, SEC_KEYS) or section,
            "text": text,
        })
        return out

    here = _first(node, SEC_KEYS) or section
    for k in ("paragraphs", "body", "content", "sections", "sec", "children", "blocks"):
        if k in node:
            out.extend(_paragraphs_from(node[k], here))
    if not out:
        # dict keyed by paragraph id: {"p1": "text", "p2": "text"}
        for k, v in node.items():
            if isinstance(v, str) and len(v.split()) >= 4:
                out.append({"pid": str(k), "section": here, "text": v})
            elif isinstance(v, (dict, list)):
                out.extend(_paragraphs_from(v, here))
    return out


def _paper_meta(node: dict) -> dict:
    meta = {
        "doi": _first(node, ("doi", "DOI")),
        "title": _first(node, ("title", "article_title", "articleTitle")),
        "year": _first(node, ("year", "pub_year", "publication_date", "date")),
        "license": _first(node, ("license", "licence")),
        "sha256": _first(node, ("sha256", "hash", "source_hash", "checksum")),
    }
    authors = node.get("authors") or node.get("contributors") or node.get("author")
    rows: list[str] = []
    if isinstance(authors, str):
        rows = [a.strip() for a in re.split(r"[;,]", authors) if a.strip()]
    elif isinstance(authors, list):
        for a in authors:
            if isinstance(a, str):
                rows.append(a.strip())
            elif isinstance(a, dict):
                name = _first(a, ("name", "full_name", "surname", "family"))
                given = _first(a, ("given", "given_names", "first"))
                rows.append((name + (" " + given if given and given not in name else "")).strip())
    meta["authors"] = [r for r in rows if r]
    return meta


def _looks_like_paragraph(row: dict) -> bool:
    return any(k in row for k in PARA_TEXT_KEYS) and not any(
        k in row for k in ("paragraphs", "sections", "body", "content"))


def _group_flat(rows: list[dict], notes: list[str]) -> list[dict] | None:
    """A flat paragraph list carrying source ids is two papers, not N one-paragraph papers."""
    if len(rows) < 2 or not all(isinstance(r, dict) and _looks_like_paragraph(r) for r in rows):
        return None
    groups: dict[str, list[dict]] = {}
    for r in rows:
        sid = _first(r, ("source_id", "sourceId", "paper_id", "document_id", "doc_id"))
        if not sid:
            return None
        groups.setdefault(sid, []).append(r)
    if len(groups) < 2:
        return None
    notes.append(f"顶层为扁平的段落数组，按 source_id 归并为 {len(groups)} 篇")
    return [{"source_id": sid, "paragraphs": items} for sid, items in groups.items()]


def load_json_corpus(path: Path) -> tuple[list[dict], list[str]]:
    """Return (papers, notes) from one JSON file, whatever container it uses."""
    notes: list[str] = []
    try:
        data = read_json(path)
    except Exception as exc:  # noqa: BLE001 - report, do not crash the run
        return [], [f"{path.name}: 读取失败 {type(exc).__name__}: {exc}"]

    papers: list[dict] = []
    if isinstance(data, list):
        grouped = _group_flat(data, notes)
        if grouped is not None:
            papers = grouped
        else:
            papers = [p for p in data if isinstance(p, dict)]
            notes.append(f"{path.name}: 顶层为数组，{len(papers)} 个条目")
    elif isinstance(data, dict):
        container = None
        for k in PAPER_LIST_KEYS:
            if isinstance(data.get(k), list):
                container = data[k]
                notes.append(f"{path.name}: 顶层键 {k!r} 含 {len(container)} 个条目")
                break
        if container is not None:
            grouped = _group_flat([p for p in container if isinstance(p, dict)], notes)
            if grouped is not None:
                papers = grouped
            else:
                papers = [p for p in container if isinstance(p, dict)] or [{"paragraphs": container}]
        elif any(k in data for k in ("paragraphs", "sections", "body", "content")):
            papers = [data]
            notes.append(f"{path.name}: 单篇结构，含段落字段")
        else:
            papers = [data]
            notes.append(f"{path.name}: 未识别的容器，按单篇处理")
    return papers, notes


def load_jats(path: Path, source_id: str) -> Doc:
    doc = Doc(source_id, label=path.name)
    doc.paths.append(str(path))
    try:
        tree = ET.parse(path)
    except ET.ParseError as exc:
        doc.notes.append(f"XML 解析失败：{exc}")
        return doc
    root = tree.getroot()
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.rsplit("}", 1)[1]

    am = root.find("front/article-meta")
    if am is not None:
        doc.title = norm("".join(am.find("article-title").itertext())) if am.find("article-title") is not None else ""
        doi = am.find("article-id[@pub-id-type='doi']")
        doc.doi = norm(doi.text) if doi is not None and doi.text else ""
        lic = am.find(".//license")
        if lic is not None:
            doc.license = norm("".join(lic.itertext()))[:200]
        for d in am.findall("pub-date"):
            y = d.findtext("year")
            if y and not doc.year:
                doc.year = y.strip()
        for c in am.findall(".//contrib[@contrib-type='author']"):
            sn, gn = c.findtext(".//surname") or "", c.findtext(".//given-names") or ""
            if sn:
                doc.authors.append(f"{sn} {gn}".strip())

    body = root.find("body")
    if body is None:
        doc.notes.append("XML 无 body")
        return doc

    counter = {"sec": 0, "p": 0}
    doc.paragraphs = _walk_jats(body, [], counter, doc)
    doc.id_source = "jats"
    return doc


def _walk_jats(node, path: list[str], counter: dict, doc: Doc) -> list[dict]:
    out: list[dict] = []
    for child in node:
        if child.tag == "sec":
            counter["sec"] += 1
            counter["p"] = 0
            title = child.find("title")
            label = norm("".join(title.itertext())) if title is not None else f"sec{counter['sec']}"
            out.extend(_walk_jats(child, path + [label], counter, doc))
        elif child.tag == "p":
            counter["p"] += 1
            text = norm("".join(child.itertext()))
            if len(text.split()) < 4:
                continue
            pid = child.get("id") or f"sec{counter['sec']}-p{counter['p']}"
            if child.get("id"):
                doc.id_source = "jats-provided"
            out.append({"pid": pid, "section": " > ".join(path), "text": text})
        elif child.tag in ("table-wrap", "fig"):
            continue
        else:
            out.extend(_walk_jats(child, path, counter, doc))
    return out


def _assign_ids(paragraphs: list[dict], prefix: str) -> str:
    """Fill missing paragraph ids. Returns how ids were obtained."""
    if paragraphs and all(p.get("pid") for p in paragraphs):
        return "provided"
    per_sec: dict[str, int] = {}
    for i, p in enumerate(paragraphs, 1):
        if p.get("pid"):
            continue
        sec = p.get("section") or "body"
        per_sec[sec] = per_sec.get(sec, 0) + 1
        base = re.sub(r"[^a-z0-9]+", "-", sec.lower()).strip("-")[:18] or "body"
        p["pid"] = f"{prefix}-{base}-{per_sec[sec]}"
    return "derived"


def _attach_xml_ids(doc: Doc, xml_doc: Doc) -> int:
    """Map JSON paragraphs to JATS paragraph ids by normalised text equality."""
    by_text = {norm(p["text"]): p["pid"] for p in xml_doc.paragraphs}
    hits = 0
    for p in doc.paragraphs:
        pid = by_text.get(norm(p["text"]))
        if pid:
            p["pid"] = pid
            hits += 1
            if not p.get("section"):
                p["section"] = next((q["section"] for q in xml_doc.paragraphs if q["pid"] == pid), "")
    return hits


def load_corpus(case_path: Path, input_dir: Path) -> dict:
    """Build the corpus: sources with paragraphs, ids, and provenance metadata."""
    notes: list[str] = []
    files = {p.name: p for p in input_dir.rglob("*") if p.is_file()} if input_dir.exists() else {}

    def pick(*names: str) -> Path | None:
        for n in names:
            if n in files:
                return files[n]
        low = {k.lower(): v for k, v in files.items()}
        for n in names:
            if n.lower() in low:
                return low[n.lower()]
        return None

    manifest_path = pick("corpus-manifest.json", "manifest.json")
    material_path = pick("material.json")
    primary_path = pick("primary-material.json")
    secondary_path = pick("secondary-material.json")
    xmls = [p for p in files.values() if p.suffix.lower() in (".xml", ".nxml")]

    manifest = {}
    if manifest_path:
        try:
            manifest = read_json(manifest_path)
            notes.append(f"读取 corpus-manifest.json（{type(manifest).__name__}）")
        except Exception as exc:  # noqa: BLE001
            notes.append(f"corpus-manifest.json 读取失败：{exc}")
    else:
        notes.append("未提供 corpus-manifest.json，来源元数据可能不全")

    raw_papers: list[dict] = []
    for path, tag in ((primary_path, "primary"), (secondary_path, "secondary"), (material_path, "material")):
        if not path:
            continue
        papers, n = load_json_corpus(path)
        notes.extend(n)
        for p in papers:
            p.setdefault("__file__", path.name)
            p.setdefault("__role__", tag)
        raw_papers.extend(papers)

    # Aggregate index files may repeat the per-paper files; merge by DOI when possible.
    docs: dict[str, Doc] = {}
    order: list[str] = []
    for i, paper in enumerate(raw_papers, 1):
        meta = _paper_meta(paper)
        paras = _paragraphs_from(paper)
        role = paper.get("__role__", "")
        sid = _first(paper, ("source_id", "sourceId", "paper_id", "id"))
        if not sid or sid.lower() in ("paper", "document", "material"):
            sid = f"S{i}"
        sid = re.sub(r"[^A-Za-z0-9_-]+", "-", sid)[:24] or f"S{i}"
        if sid not in docs:
            docs[sid] = Doc(sid, label=role or paper.get("__file__", ""))
            docs[sid].label = role or sid
            order.append(sid)
        doc = docs[sid]
        if paper.get("__file__"):
            doc.paths.append(paper["__file__"])
        for attr in ("doi", "title", "year", "license", "sha256"):
            if meta[attr] and not getattr(doc, attr):
                setattr(doc, attr, meta[attr])
        if meta["authors"] and not doc.authors:
            doc.authors = meta["authors"]
        # Paragraphs that carry identifiers win over bare text from another file.
        if paras:
            have_ids = any(p.get("pid") for p in doc.paragraphs)
            new_ids = any(p.get("pid") for p in paras)
            if not doc.paragraphs or (new_ids and not have_ids):
                doc.paragraphs = paras

    # JATS XML carries the publisher paragraph ids: prefer it when available.
    for xml in xmls:
        name = xml.name.lower()
        target = None
        for sid in order:
            role = docs[sid].label
            if role and role in name:
                target = docs[sid]
                break
        probe = load_jats(xml, target.source_id if target else f"X{len(xmls)}")
        if target is None and order:
            target = docs[order[0]] if "primary" in name else docs[order[-1]]
        if target is None:
            target = Doc(probe.source_id, label=xml.stem)
            docs[target.source_id] = target
            order.append(target.source_id)
        probe.source_id = target.source_id
        target.paths.append(str(xml))
        if probe.paragraphs:
            if target.paragraphs:
                hits = _attach_xml_ids(target, probe)
                if hits:
                    target.id_source = "jats-provided"
                    target.notes.append(f"按正文匹配从 {xml.name} 取回 {hits}/{len(target.paragraphs)} 个段落 ID")
                else:
                    target.notes.append(f"{xml.name} 与 JSON 段落未匹配上，保留派生 ID")
            else:
                target.paragraphs = probe.paragraphs
                target.id_source = probe.id_source
            for attr in ("doi", "title", "year", "license"):
                if getattr(probe, attr) and not getattr(target, attr):
                    setattr(target, attr, getattr(probe, attr))
            if probe.authors and not target.authors:
                target.authors = probe.authors

    # Root DOI/title/authors belong to the first paper only. Bind by DOI, never by position
    # when the DOI is present: a mismatch means the metadata is not ours to use.
    root = {}
    if case_path.exists():
        try:
            root = read_json(case_path)
        except Exception as exc:  # noqa: BLE001
            notes.append(f"case.json 读取失败：{exc}")
    root_doi = str(root.get("doi") or root.get("DOI") or "") if isinstance(root, dict) else ""
    if root_doi and order:
        match = [s for s in order if docs[s].doi.lower() == root_doi.lower()]
        host = docs[match[0]] if match else None
        if host:
            host.title = host.title or str(root.get("title") or "")
            if not host.authors and root.get("authors"):
                host.authors = _paper_meta({"authors": root["authors"]})["authors"]
            notes.append(f"根 DOI 与 {host.source_id} 匹配，题名/作者只绑定到该篇")
        else:
            notes.append(f"根 DOI {root_doi} 与任何来源都不匹配，未套用根题名/作者")
    elif order and isinstance(root, dict) and (root.get("title") or root.get("authors")):
        notes.append("根元数据无 DOI，未擅自套用到第二篇")

    # Manifest enrichment: keyed by source_id, DOI or filename.
    entries = []
    if isinstance(manifest, dict):
        for k in PAPER_LIST_KEYS + ("files", "articles"):
            if isinstance(manifest.get(k), list):
                entries = manifest[k]
                break
        if not entries and (manifest.get("doi") or manifest.get("papers") is None):
            entries = [manifest]
    elif isinstance(manifest, list):
        entries = manifest
    for e in entries:
        if not isinstance(e, dict):
            continue
        meta = _paper_meta(e)
        sid = _first(e, ("source_id", "sourceId", "id", "file", "filename", "path"))
        hit = None
        if sid and sid in docs:
            hit = docs[sid]
        if hit is None and meta["doi"]:
            hit = next((d for d in docs.values() if d.doi and d.doi.lower() == meta["doi"].lower()), None)
        if hit is None and sid:
            hit = next((d for d in docs.values() if any(Path(p).name == sid for p in d.paths)), None)
        if hit is None:
            continue
        for attr in ("doi", "license", "sha256"):
            if meta[attr] and not getattr(hit, attr):
                setattr(hit, attr, meta[attr])
        if meta["authors"] and not hit.authors:
            hit.authors = meta["authors"]

    # The same paper may arrive twice (per-paper file + aggregate index): merge by DOI.
    if len(docs) > 1:
        by_doi: dict[str, str] = {}
        for sid in list(order):
            doi = docs[sid].doi.lower()
            if not doi:
                continue
            if doi in by_doi:
                keep, drop = by_doi[doi], sid
                if len(docs[drop].paragraphs) > len(docs[keep].paragraphs):
                    docs[keep].paragraphs = docs[drop].paragraphs
                docs[keep].paths.extend(docs[drop].paths)
                for attr in ("title", "year", "license", "sha256"):
                    if getattr(docs[drop], attr) and not getattr(docs[keep], attr):
                        setattr(docs[keep], attr, getattr(docs[drop], attr))
                if docs[drop].authors and not docs[keep].authors:
                    docs[keep].authors = docs[drop].authors
                docs.pop(drop)
                order.remove(drop)
                notes.append(f"{drop} 与 {keep} DOI 相同，已合并为一篇")
            else:
                by_doi[doi] = sid

    docs_list = [docs[s] for s in order if docs[s].paragraphs]
    for doc in docs_list:
        used = _assign_ids(doc.paragraphs, doc.source_id.lower())
        if used == "derived" and not doc.id_source:
            doc.id_source = "derived"
    order_map = {d.source_id: i for i, d in enumerate(docs_list)}
    for doc in docs_list:
        for i, p in enumerate(doc.paragraphs):
            p["order"] = i
            p["source_id"] = doc.source_id
            p["paragraph_id"] = p.pop("pid")
            p["pid"] = p["paragraph_id"]
    docs_list.sort(key=lambda d: order_map[d.source_id])

    return {
        "docs": docs_list,
        "root": root if isinstance(root, dict) else {},
        "notes": notes,
        "missing": _missing_report(files, docs_list),
    }


def _missing_report(files: dict, docs: list[Doc]) -> list[str]:
    out = []
    if not files:
        out.append("输入目录为空")
    for d in docs:
        if not d.paragraphs:
            out.append(f"{d.source_id} 无可用正文段落")
        if not d.doi:
            out.append(f"{d.source_id} 缺少 DOI（corpus-manifest 未提供）")
        if not d.authors:
            out.append(f"{d.source_id} 缺少作者信息")
    return out


def corpus_digest(docs: list[Doc]) -> str:
    return digest(*[f"{d.source_id}:{len(d.paragraphs)}:{d.doi}" for d in docs])
