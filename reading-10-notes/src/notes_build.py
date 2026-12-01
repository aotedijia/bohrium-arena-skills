"""Build structured reading notes from a parsed paper.

Every note keeps the sentence it came from, the block id and the page, so the
note can be checked against the PDF. Nothing here paraphrases: the extractor
selects sentences, the agent may rewrite them, and ``notes_check`` refuses a
rewrite that no longer matches its anchor.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9(\[\u4e00-\u9fff])")
CUE_CLAIM = ("we propose", "we introduce", "we present", "we show", "we find", "we demonstrate",
             "our results", "in this work", "we aim", "we develop", "here we", "本文", "我们")
CUE_LIMIT = ("limitation", "limited", "future work", "cannot", "fail to", "do not", "remains",
             "局限", "不足", "未来工作")
CUE_DATA = ("dataset", "datasets", "corpus", "benchmark", "we train", "trained on", "data set", "数据集")
CUE_METRIC = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|B|M|K|GB|TB|ms|s|h|×|x)\b")
DEF_PAT = re.compile(r"^(?:[A-Z][\w\- ]{2,60})\s+(?:is|are|refers to|denotes)\s+(?:a|an|the)\s+", re.I)
ABBR_PAT = re.compile(r"\b([A-Z][A-Za-z]*(?:\s+[A-Z][A-Za-z]*){1,4})\s*\(([A-Z]{2,6})\)")
# 图/表题注、参考文献条目不能被当成正文论断
SKIP_PAT = re.compile(r"^(?:figure|fig\.?|table|algorithm|listing|图|表|算法)\s*[0-9S]", re.I)

SECTION_ROLES = (
    ("references", ("reference", "参考文献", "bibliography")),
    ("abstract", ("abstract", "摘要")),
    ("intro", ("introduction", "引言", "前言")),
    ("limitation", ("limitation", "局限")),
    ("discussion", ("discussion", "讨论")),
    ("conclusion", ("conclusion", "结论", "总结")),
    ("data", ("dataset", "data engine", "data set", "corpus", "数据集", "数据")),
    ("method", ("method", "approach", "model", "architecture", "方法", "模型", "实现", "设计")),
    ("experiment", ("experiment", "result", "evaluation", "benchmark", "analysis", "实验", "结果", "评估", "分析")),
)

# 字段 -> (线索及权重, 章节角色先验, 取几条, 扣分线索)
CARD_FIELDS = {
    "research_question": (
        (("in this work", 2.0), ("our goal", 2.0), ("we introduce", 2.0), ("we propose", 2.0),
         ("we aim", 2.0), ("we address", 2.0), ("we present", 1.5), ("we study", 1.5),
         ("this paper", 1.0), ("introduce", 0.8), ("problem", 0.8), ("task", 0.5),
         ("本文", 2.0), ("研究问题", 2.0), ("提出", 1.5)),
        {"abstract": 1.0, "intro": 0.8, "conclusion": 0.2},
        2,
        (("limitation", 3.0), ("future work", 3.0)),
    ),
    "data": (
        (("we collect", 2.0), ("dataset", 2.0), ("data engine", 3.0), ("corpus", 1.5),
         ("annotat", 1.5), ("billion", 1.0), ("images", 1.0), ("we train", 1.0),
         ("benchmark", 1.0), ("split", 0.8), ("数据集", 2.0), ("标注", 1.5)),
        {"abstract": 0.9, "data": 1.2, "method": 0.9, "experiment": 0.7, "intro": 0.3},
        2,
        (("limitation", 3.0), ("future work", 3.0), ("provide details", 1.5), ("details about", 1.5)),
    ),
    "method": (
        (("architecture", 1.5), ("encoder", 1.5), ("decoder", 1.5), ("we design", 1.5),
         ("we train", 1.5), ("components", 1.2), ("we use", 1.0), ("approach", 1.0),
         ("prompt", 1.0), ("model", 0.8), ("方法", 1.5), ("模型", 1.0), ("训练", 1.0)),
        {"method": 1.2, "abstract": 0.5, "experiment": 0.3},
        2,
        (("limitation", 3.0), ("future work", 3.0)),
    ),
    "findings": (
        (("results show", 2.0), ("find that", 2.0), ("we find", 2.0), ("outperform", 2.0),
         ("we observ", 1.8), ("our model", 1.2), ("our method", 1.2), ("our approach", 1.2),
         ("achiev", 1.5), ("improv", 1.5), ("superior", 1.5), ("competitive", 1.2),
         ("demonstrat", 1.2), ("evaluat", 0.8), ("iou", 1.5), ("accuracy", 1.2), ("strong", 0.6),
         ("结果", 1.5), ("表明", 1.5), ("提升", 1.2)),
        {"abstract": 1.4, "experiment": 1.0, "conclusion": 0.9, "intro": 0.2},
        3,
        (("limitation", 3.0), ("future work", 3.0), ("we do not find", 2.0),
         ("no significant", 1.5), ("baseline", 0.8), ("we proceed as detailed", 2.0),
         ("human-assisted", 1.5), ("we have attempted", 1.5), ("acknowledge", 2.0)),
    ),
    "limitations": (
        (("limitation", 3.0), ("not designed", 2.5), ("room for improvement", 2.5),
         ("future work", 2.0), ("struggl", 1.8), ("we cannot", 1.5), ("fail", 1.5),
         ("remains", 1.2), ("cannot", 1.2), ("restrict", 1.0), ("only", 0.5),
         ("局限", 3.0), ("不足", 2.0), ("未来工作", 2.0), ("难以", 1.5)),
        {"limitation": 2.5, "discussion": 1.0, "conclusion": 0.6},
        3,
        (("outperform", 2.0), ("we achieve", 2.0), ("state-of-the-art", 2.0),
         ("of using", 2.0), ("given these", 2.0), ("there has been", 1.5), ("of our analysis", 1.5),
         ("previous methods", 1.5), ("prior work", 1.5), ("existing methods", 1.5)),
    ),
}


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    raw = [s.strip() for s in SENT_SPLIT.split(text) if s.strip()]
    # 题注 "Figure 4: ..." 常被切成 "…Figure" + "4: ..."，重新拼回去
    out: list[str] = []
    for s in raw:
        if out and re.match(r"^\d{1,2}[:：]", s):
            out[-1] = f"{out[-1]} {s}"
        else:
            out.append(s)
    return [s for s in out if len(s) > 20]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def section_role(title: str) -> str:
    low = (title or "").lower().strip()
    for role, keys in SECTION_ROLES:
        if any(k in low for k in keys):
            return role
    return "other"


class NoteBuilder:
    def __init__(self, parsed: dict):
        self.parsed = parsed
        self.blocks = {}
        for pg in parsed["pages"]:
            for b in pg["blocks"]:
                if b.get("id"):
                    self.blocks[b["id"]] = b
        self.sections = parsed.get("sections") or []

    # -- helpers ---------------------------------------------------------
    def _note(self, block_id: int, sent: str, kind: str, section: str, extra: dict | None = None) -> dict:
        b = self.blocks.get(block_id, {})
        note = {
            "kind": kind,
            "text": sent.strip(),
            "quote": sent.strip(),
            "block_id": block_id,
            "page": b.get("page"),
            "section": section,
            "bbox": b.get("bbox"),
        }
        if extra:
            note.update(extra)
        return note

    def _walk(self, nodes, parent=""):
        for n in nodes:
            title = n["title"]
            path = f"{parent} / {title}" if parent else title
            yield n, path
            yield from self._walk(n.get("children", []), path)

    def _text_of(self, node, include_children=False) -> list[tuple[int, str]]:
        ids = list(node.get("blocks") or [])
        if include_children:
            for ch in node.get("children", []):
                ids.extend(ch.get("blocks") or [])
        return [(i, self.blocks[i]["text"]) for i in ids if i in self.blocks]

    # -- sections --------------------------------------------------------
    def section_notes(self, max_points: int = 3) -> list[dict]:
        out = []
        for node, path in self._walk(self.sections):
            pairs = self._text_of(node)
            if not pairs:
                continue
            sents = [(bid, s) for bid, text in pairs for s in sentences(text)]
            if not sents:
                continue
            body = [(bid, s) for bid, s in sents if not SKIP_PAT.match(s.strip())] or sents
            bid0, sent0 = body[0]
            # 目的句之后按"论断线索 > 数值 > 信息量"排序，取前 max_points 条后恢复阅读顺序。
            scored = []
            for idx, (bid, s) in enumerate(body[1:], start=1):
                low = s.lower()
                cue = sum(1 for c in CUE_CLAIM if c in low)
                met = 1 if CUE_METRIC.search(s) else 0
                info = min(len(s) / 140.0, 1.5)
                scored.append((cue * 3 + met * 2 + info, idx, bid, s))
            scored.sort(key=lambda t: -t[0])
            picked = sorted(scored[:max_points], key=lambda t: t[1])
            points = [self._note(bid, s, "key_point", path) for _sc, _i, bid, s in picked]
            out.append(
                {
                    "section": path,
                    "level": node["level"],
                    "page": node["page"],
                    "purpose": self._note(bid0, sent0, "purpose", path),
                    "key_points": points,
                    "numbers": [m.group(0) for _, s in sents for m in CUE_METRIC.finditer(s)][:8],
                    "blocks": len(pairs),
                }
            )
        return out

    # -- paper card ------------------------------------------------------
    def _candidates(self) -> list[tuple[int, str, str]]:
        """(block_id, sentence, section_role), 按章节顺序，供字段抽取打分。"""
        if getattr(self, "_cand", None) is not None:
            return self._cand
        out: list[tuple[int, str, str]] = []
        for node, path in self._walk(self.sections):
            role = section_role(node["title"])
            if role == "references":
                continue  # 参考文献不参与字段抽取
            if "appendix" in path.lower() or "附录" in path:
                role = "appendix"
            for bid, text in self._text_of(node):
                for s in sentences(text):
                    out.append((bid, s, role))
        self._cand = out
        return out

    def card(self) -> dict:
        cands = self._candidates()
        used: set[str] = set()
        card: dict = {"title": self.parsed.get("title")}
        for field, (cues, prior, limit, bad) in CARD_FIELDS.items():
            scored = []
            for bid, s, role in cands:
                if SKIP_PAT.match(s.strip()):
                    continue
                low = s.lower()
                sc = prior.get(role, 0.0)
                if role == "appendix":
                    sc -= 1.5
                for cue, w in cues:
                    if cue in low:
                        sc += w
                if sc <= 0.5:
                    continue
                if CUE_METRIC.search(s):
                    sc += 0.6
                if len(s) > 320:
                    sc -= 1.5
                elif len(s) < 45:
                    sc -= 1.0
                for cue, pen in bad:
                    if cue in low:
                        sc -= pen
                scored.append((sc, bid, s))
            scored.sort(key=lambda t: -t[0])
            picked: list[dict] = []
            local: set[str] = set()
            for _sc, bid, s in scored:
                key = norm(s)[:90]
                if key in used or key in local:
                    continue
                local.add(key)
                picked.append(self._note(bid, s, field, "card"))
                if len(picked) >= limit:
                    break
            used |= local
            card[field] = picked
        return card

    # -- knowledge -------------------------------------------------------
    def knowledge(self, limit: int = 40) -> list[dict]:
        defs, abbrs = [], {}
        for bid, b in self.blocks.items():
            text = b.get("text") or ""
            for s in sentences(text):
                if DEF_PAT.match(s) and len(s) < 300:
                    defs.append(self._note(bid, s, "definition", ""))
                for m in ABBR_PAT.finditer(s):
                    abbrs.setdefault(m.group(2), {"long": m.group(1), "quote": s, "block_id": bid, "page": b.get("page")})
        out = defs[: limit // 2]
        for abbr, rec in list(abbrs.items())[: limit // 2]:
            out.append(
                {
                    "kind": "abbreviation",
                    "text": f"{abbr} = {rec['long']}",
                    "quote": rec["quote"],
                    "block_id": rec["block_id"],
                    "page": rec["page"],
                    "section": "",
                }
            )
        return out

    # -- assemble --------------------------------------------------------
    def build(self) -> dict:
        card = self.card()
        sections = self.section_notes()
        knowledge = self.knowledge()
        notes = [n for s in sections for n in ([s["purpose"]] + s["key_points"])]
        notes += [n for k in ("research_question", "data", "method", "findings", "limitations") for n in card.get(k, [])]
        notes += knowledge
        return {
            "title": self.parsed.get("title"),
            "source": self.parsed["source"],
            "card": card,
            "sections": sections,
            "knowledge": knowledge,
            "notes": notes,
            "stats": {
                "notes": len(notes),
                "sections": len(sections),
                "with_anchor": sum(1 for n in notes if n.get("block_id")),
                "pages": self.parsed["source"]["pages"],
            },
        }


CARD_LABELS = {"research_question": "研究问题", "data": "数据", "method": "方法",
               "findings": "主要发现", "limitations": "局限"}


def collect_uncertainties(data: dict, parsed: dict, chk: dict | None = None) -> list[dict]:
    """把"未报告""取不到""需人工确认"逐条记下来，避免静默留空。"""
    items: list[dict] = []
    for p in parsed.get("scanned_pages") or []:
        items.append({"item": f"p.{p}", "kind": "scanned_page",
                      "issue": "该页无文字层（扫描页或整页图片），未纳入笔记", "action": "需人工 OCR 后补录"})
    for field, label in CARD_LABELS.items():
        if not data["card"].get(field):
            items.append({"item": label, "kind": "field_empty",
                          "issue": f"原文未见可判定为「{label}」的句子，字段留空而不是补造",
                          "action": "人工阅读确认原文是否报告"})
    empty_sec = [s for s in data["sections"] if not s["key_points"]]
    if empty_sec:
        items.append({"item": "；".join(s["section"][:40] for s in empty_sec[:5]),
                      "kind": "section_no_keypoint",
                      "issue": f"{len(empty_sec)} 个章节只抽到目的句，未命中论断线索",
                      "action": "人工补读该章节"})
    no_anchor = [n for n in data["notes"] if not n.get("block_id")]
    if no_anchor:
        items.append({"item": f"{len(no_anchor)} 条笔记", "kind": "missing_anchor",
                      "issue": "笔记缺少 block id，无法回到原文块", "action": "人工定位"})
    if chk and chk.get("problem_count"):
        items.append({"item": f"{chk['problem_count']} 条笔记", "kind": "quote_mismatch",
                      "issue": "引文或数值与原文不一致，明细见 notes_check 输出", "action": "人工复核"})
    cov = (parsed.get("checks") or {}).get("coverage")
    if isinstance(cov, (int, float)) and cov < 0.95:
        items.append({"item": "全文覆盖率", "kind": "coverage",
                      "issue": f"仅 {cov:.1%} 的文本块进入阅读顺序，可能有漏段", "action": "核对 parsed.json"})
    return items


def write_notes(out_dir: Path, data: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "notes.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "card.json").write_text(json.dumps(data["card"], ensure_ascii=False, indent=1), encoding="utf-8")

    import csv

    with (out_dir / "anchors.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["note_id", "kind", "section", "page", "block_id", "chars", "text_head"])
        for i, n in enumerate(data["notes"], 1):
            w.writerow([i, n["kind"], n.get("section", ""), n.get("page"), n.get("block_id"),
                        len(n["text"]), n["text"][:80]])

    lines = [f"# {data.get('title') or 'Reading notes'}", ""]
    card = data["card"]
    lines.append("## 论文卡片")
    for key, label in (
        ("research_question", "研究问题"),
        ("data", "数据"),
        ("method", "方法"),
        ("findings", "主要发现"),
        ("limitations", "局限"),
    ):
        items = card.get(key) or []
        lines.append(f"- **{label}**")
        if not items:
            lines.append("  - （原文未明确报告）")
        for n in items:
            lines.append(f"  - {n['text']}  \n    <sub>p.{n['page']} · block {n['block_id']}</sub>")
    lines.append("")
    lines.append("## 章节笔记")
    for sec in data["sections"]:
        lines.append(f"### {sec['section']}  (p.{sec['page']})")
        lines.append(f"- 目的：{sec['purpose']['text']} <sub>p.{sec['purpose']['page']}</sub>")
        for n in sec["key_points"]:
            lines.append(f"- 要点：{n['text']} <sub>p.{n['page']} · block {n['block_id']}</sub>")
        if sec["numbers"]:
            lines.append(f"- 数值：{', '.join(sec['numbers'])}")
        lines.append("")
    lines.append("## 知识点")
    for k in data["knowledge"]:
        lines.append(f"- [{k['kind']}] {k['text']} <sub>p.{k['page']} · block {k['block_id']}</sub>")
    (out_dir / "notes.md").write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
