"""Build structured reading notes from a parsed paper.

Every note keeps the sentence it came from, the block id and the page, so the
note can be checked against the PDF. Nothing here paraphrases: the extractor
selects sentences, the agent may rewrite them, and ``notes_check`` refuses a
rewrite that no longer matches its anchor.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

HAS_CJK = re.compile(r"[\u4e00-\u9fff]")
SENT_SPLIT = re.compile(
    r"(?:(?<=[.!?])\s+(?=[A-Z0-9(\[\u4e00-\u9fff])"
    r"|(?<=[。！？])\s*(?=[^\s”’」』）\)])"
    r"|(?<=[。！？][”’」』])\s*(?=\S))"
)
CUE_CLAIM = ("we propose", "we introduce", "we present", "we show", "we find", "we demonstrate",
             "our results", "in this work", "we aim", "we develop", "here we", "we observe",
             "we report", "we establish", "our analysis", "本文", "我们", "本研究", "结果表明")
CUE_LIMIT = ("limitation", "limited", "future work", "cannot", "fail to", "do not", "remains",
             "caveat", "bias", "局限", "不足", "未来工作", "有待", "限制")
CUE_DATA = ("dataset", "datasets", "corpus", "benchmark", "we train", "trained on", "data set",
            "cohort", "patients", "samples", "clinical", "数据集", "样本", "队列", "语料")
CUE_METRIC = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|B|M|K|GB|TB|ms|s|h|×|x|nm|μm|mm|mg|mL|eV|K|Hz|MHz|GHz)\b")
DEF_PAT = re.compile(
    r"^(?:(?:[A-Z][\w\- ]{2,60})\s+(?:is|are|refers to|denotes|is defined as)\s+(?:a|an|the)\s+"
    r"|(?:所谓)?[\u4e00-\u9fffA-Za-z0-9\-·“”「」]{2,30}(?:是指|定义为|称为|指的是))",
    re.I,
)
ABBR_PAT = re.compile(
    r"(\b[A-Z][A-Za-z\-]*(?:\s+(?:of|for|in|and|to|the|[A-Z][A-Za-z\-]*)){1,5}|[\u4e00-\u9fff]{2,20})"
    r"\s*[\(（]([A-Z][A-Z0-9]{1,6})[\)）]"
)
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

CARD_FIELD_ORDER = (
    "research_question",
    "data",
    "method",
    "conditions",
    "findings",
    "conclusions",
    "limitations",
)

CARD_KIND = {
    "research_question": "research_question",
    "data": "data",
    "method": "method",
    "conditions": "condition",
    "findings": "finding",
    "conclusions": "conclusion",
    "limitations": "limitation",
}

# 字段 -> (线索及权重, 章节角色先验, 取几条, 扣分线索)
CARD_FIELDS = {
    "research_question": (
        (("in this work", 2.0), ("our goal", 2.0), ("we introduce", 2.0), ("we propose", 2.0),
         ("we aim", 2.0), ("we address", 2.0), ("we present", 1.5), ("we study", 1.5),
         ("we investigate", 2.0), ("we examine", 1.8), ("we explore", 1.5), ("hypothesis", 1.5),
         ("mechanism", 1.0), ("elucidate", 1.5), ("this paper", 1.0), ("introduce", 0.8),
         ("problem", 0.8), ("task", 0.5), ("本文", 2.0), ("本研究", 2.0), ("旨在", 2.0),
         ("研究问题", 2.0), ("探讨", 1.5), ("提出", 1.5)),
        {"abstract": 1.0, "intro": 0.8, "conclusion": 0.2},
        2,
        (("limitation", 3.0), ("future work", 3.0)),
    ),
    "data": (
        (("we collect", 2.0), ("dataset", 2.0), ("data engine", 2.5), ("corpus", 1.5),
         ("annotat", 1.5), ("cohort", 2.0), ("patients", 1.8), ("samples", 1.5),
         ("clinical", 1.2), ("trials", 1.2), ("sequences", 1.2), ("spectra", 1.2),
         ("molecules", 1.2), ("measurements", 1.2), ("recordings", 1.2), ("billion", 1.0),
         ("images", 1.0), ("we train", 1.0), ("benchmark", 1.0), ("split", 0.8),
         ("数据集", 2.0), ("标注", 1.5), ("样本", 1.8), ("队列", 1.8), ("临床", 1.5),
         ("语料", 1.5), ("实验数据", 1.8)),
        {"abstract": 0.9, "data": 1.2, "method": 0.9, "experiment": 0.7, "intro": 0.3},
        2,
        (("limitation", 3.0), ("future work", 3.0), ("provide details", 1.5), ("details about", 1.5)),
    ),
    "method": (
        (("architecture", 1.5), ("encoder", 1.5), ("decoder", 1.5), ("we design", 1.5),
         ("we train", 1.5), ("components", 1.2), ("we use", 1.0), ("approach", 1.0),
         ("protocol", 1.5), ("assay", 1.5), ("algorithm", 1.5), ("framework", 1.5),
         ("pipeline", 1.5), ("simulation", 1.5), ("synthesis", 1.5), ("spectroscopy", 1.5),
         ("sequencing", 1.5), ("regression", 1.2), ("classifier", 1.2), ("transformer", 1.2),
         ("prompt", 0.8), ("model", 0.8), ("方法", 1.5), ("算法", 1.5), ("框架", 1.5),
         ("流程", 1.2), ("模型", 1.0), ("训练", 1.0), ("合成", 1.5), ("测序", 1.5), ("仿真", 1.5)),
        {"method": 1.2, "abstract": 0.5, "experiment": 0.3},
        2,
        (("limitation", 3.0), ("future work", 3.0)),
    ),
    "conditions": (
        (("assuming", 2.0), ("assumption", 2.0), ("provided that", 2.0), ("under the condition", 2.0),
         ("prerequisite", 2.0), ("requires", 1.2), ("in vitro", 1.5), ("in vivo", 1.5),
         ("at temperature", 1.8), ("concentration", 1.5), ("control group", 1.5),
         ("hyperparameter", 1.5), ("experimental setting", 1.8), ("configuration", 1.2),
         ("when ", 0.8), ("if ", 0.6), ("前提", 2.0), ("条件", 1.8), ("假设", 1.8),
         ("实验条件", 2.0), ("参数设置", 1.8), ("对照组", 1.8), ("适用于", 1.8), ("需要", 1.0)),
        {"method": 1.3, "experiment": 1.1, "data": 0.9, "discussion": 0.6, "limitation": 0.5, "abstract": 0.4},
        2,
        (("future work", 2.0),),
    ),
    "findings": (
        (("results show", 2.0), ("find that", 2.0), ("we find", 2.0), ("outperform", 2.0),
         ("we observ", 1.8), ("significant", 1.5), ("p <", 2.0), ("correlat", 1.5),
         ("increas", 1.2), ("decreas", 1.2), ("reduc", 1.2), ("yield", 1.2),
         ("efficac", 1.5), ("sensitivit", 1.5), ("specificit", 1.5), ("auc", 1.5),
         ("f1", 1.2), ("bleu", 1.2), ("rmse", 1.2), ("our model", 1.2), ("our method", 1.2),
         ("our approach", 1.2), ("achiev", 1.5), ("improv", 1.5), ("superior", 1.5),
         ("competitive", 1.2), ("demonstrat", 1.2), ("evaluat", 0.8), ("iou", 1.2),
         ("accuracy", 1.2), ("strong", 0.6), ("结果", 1.5), ("表明", 1.5), ("显著", 1.8),
         ("发现", 1.5), ("提升", 1.2), ("优于", 1.8), ("降低", 1.2), ("提高", 1.2)),
        {"abstract": 1.4, "experiment": 1.0, "conclusion": 0.9, "intro": 0.2},
        3,
        (("limitation", 3.0), ("future work", 3.0), ("we do not find", 2.0),
         ("no significant", 1.5), ("baseline", 0.8), ("we proceed as detailed", 2.0),
         ("human-assisted", 1.5), ("we have attempted", 1.5), ("acknowledge", 2.0)),
    ),
    "conclusions": (
        (("in conclusion", 2.5), ("we conclude", 2.5), ("conclude that", 2.5),
         ("these findings suggest", 2.0), ("our findings indicate", 2.0), ("taken together", 2.0),
         ("in summary", 2.0), ("overall,", 1.5), ("confirm that", 1.5), ("implications", 1.2),
         ("demonstrate that", 1.2), ("总之", 2.5), ("综上所述", 2.5), ("研究表明", 2.0),
         ("结论", 2.0), ("由此可见", 2.0), ("证实", 1.8)),
        {"conclusion": 2.0, "discussion": 1.2, "abstract": 1.0, "experiment": 0.4},
        2,
        (("limitation", 2.5), ("future work", 2.5)),
    ),
    "limitations": (
        (("limitation", 3.0), ("not designed", 2.5), ("room for improvement", 2.5),
         ("future work", 2.0), ("struggl", 1.8), ("we cannot", 1.5), ("fail", 1.5),
         ("caveat", 2.0), ("bias", 1.5), ("small sample", 2.0), ("confound", 1.8),
         ("generaliz", 1.5), ("computational cost", 1.5), ("not tested", 1.8),
         ("further validation", 1.8), ("remains", 1.2), ("cannot", 1.2), ("restrict", 1.0),
         ("only", 0.5), ("局限", 3.0), ("不足", 2.0), ("未来工作", 2.0), ("难以", 1.5),
         ("偏差", 1.8), ("样本量", 1.8), ("泛化", 1.5), ("有待验证", 2.0), ("限制", 1.5)),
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
    return [s for s in out if (len(s) >= 8 if HAS_CJK.search(s) else len(s) > 20)]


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
        card: dict = {"title": self.parsed.get("title")}
        limits: dict[str, int] = {}
        all_scored: list[tuple[float, str, int, str]] = []
        for field, (cues, prior, limit, bad) in CARD_FIELDS.items():
            card[field] = []
            limits[field] = limit
            for bid, s, role in cands:
                if SKIP_PAT.match(s.strip()):
                    continue
                low = s.lower()
                cue_score = sum(w for cue, w in cues if cue in low)
                if cue_score <= 0.0:
                    continue
                sc = prior.get(role, 0.0) + cue_score
                if role == "appendix":
                    sc -= 1.5
                if sc <= 0.5:
                    continue
                if CUE_METRIC.search(s):
                    sc += 0.6
                is_cjk = bool(HAS_CJK.search(s))
                if len(s) > (180 if is_cjk else 320):
                    sc -= 1.5
                elif len(s) < (15 if is_cjk else 45):
                    sc -= 1.0
                for cue, pen in bad:
                    if cue in low:
                        sc -= pen
                if sc > 0.5:
                    all_scored.append((sc, field, bid, s))

        all_scored.sort(key=lambda t: -t[0])
        used: set[str] = set()
        for _sc, field, bid, s in all_scored:
            if len(card[field]) >= limits[field]:
                continue
            key = norm(s)[:90]
            if key in used:
                continue
            used.add(key)
            card[field].append(self._note(bid, s, CARD_KIND.get(field, field), "card"))
        return card

    def _block_sections(self) -> dict[int, tuple[str, str]]:
        """Map block_id -> (section_path, section_role)."""
        mapping: dict[int, tuple[str, str]] = {}
        for node, path in self._walk(self.sections):
            role = section_role(node["title"])
            for bid in node.get("blocks") or []:
                mapping[bid] = (path, role)
        return mapping

    # -- knowledge -------------------------------------------------------
    def knowledge(self, limit: int = 40) -> list[dict]:
        defs, abbrs = [], {}
        seen_defs: set[str] = set()
        block_sec = self._block_sections()
        for bid, b in self.blocks.items():
            sec_path, sec_role = block_sec.get(bid, ("", "other"))
            if sec_role == "references":
                continue
            text = b.get("text") or ""
            for s in sentences(text):
                if DEF_PAT.match(s) and len(s) < 300:
                    key = norm(s)[:90]
                    if key not in seen_defs:
                        seen_defs.add(key)
                        defs.append(self._note(bid, s, "definition", sec_path))
                for m in ABBR_PAT.finditer(s):
                    abbr = m.group(2)
                    abbrs.setdefault(
                        abbr,
                        {
                            "long": m.group(1).strip(),
                            "quote": s,
                            "block_id": bid,
                            "page": b.get("page"),
                            "section": sec_path,
                            "bbox": b.get("bbox"),
                        },
                    )
        out = defs[: limit // 2]
        for abbr, rec in list(abbrs.items())[: limit // 2]:
            out.append(
                {
                    "kind": "abbreviation",
                    "text": f"{abbr} = {rec['long']}",
                    "quote": rec["quote"],
                    "block_id": rec["block_id"],
                    "page": rec["page"],
                    "section": rec["section"],
                    "bbox": rec["bbox"],
                }
            )
        return out

    # -- figures & tables ------------------------------------------------
    def figures_and_tables(self) -> list[dict]:
        """Build a concise index of figures, tables, and captions with anchors."""
        captions = self.parsed.get("captions") or []
        cap_by_text = {(c.get("page"), (c.get("text") or "").strip()): c for c in captions}
        cap_by_bbox = {
            (c.get("page"), tuple(c.get("bbox") or [])): c for c in captions if c.get("bbox")
        }
        items: list[dict] = []
        used_cap_blocks: set[int] = set()

        for f in self.parsed.get("figures") or []:
            bid = f.get("caption_block")
            if bid is not None:
                used_cap_blocks.add(bid)
            items.append(
                {
                    "id": f.get("id"),
                    "kind": "figure",
                    "page": f.get("page"),
                    "caption": f.get("caption"),
                    "block_id": bid,
                    "path": f.get("png"),
                }
            )
        for t in self.parsed.get("tables") or []:
            cap = cap_by_bbox.get((t.get("page"), tuple(t.get("caption_bbox") or []))) or cap_by_text.get(
                (t.get("page"), (t.get("caption") or "").strip())
            )
            bid = cap.get("block_id") if cap else None
            if bid is not None:
                used_cap_blocks.add(bid)
            items.append(
                {
                    "id": t.get("id"),
                    "kind": "table",
                    "page": t.get("page"),
                    "caption": t.get("caption"),
                    "block_id": bid,
                    "path": t.get("markdown_file"),
                }
            )
        for ti in self.parsed.get("table_images") or []:
            cap = cap_by_text.get((ti.get("page"), (ti.get("caption") or "").strip()))
            bid = cap.get("block_id") if cap else None
            if bid is not None:
                used_cap_blocks.add(bid)
            items.append(
                {
                    "id": ti.get("id"),
                    "kind": "table",
                    "page": ti.get("page"),
                    "caption": ti.get("caption"),
                    "block_id": bid,
                    "path": ti.get("png"),
                }
            )
        for idx, c in enumerate(captions, 1):
            bid = c.get("block_id")
            if bid in used_cap_blocks:
                continue
            items.append(
                {
                    "id": f"cap{idx}",
                    "kind": c.get("kind", "figure"),
                    "page": c.get("page"),
                    "caption": c.get("text"),
                    "block_id": bid,
                    "path": None,
                }
            )
        items.sort(key=lambda x: (x.get("page") or 0, x.get("kind") or "", str(x.get("id") or "")))
        return items

    # -- assemble --------------------------------------------------------
    def build(self) -> dict:
        card = self.card()
        sections = self.section_notes()
        knowledge = self.knowledge()
        figs_tabs = self.figures_and_tables()
        notes = flatten_notes(card, sections, knowledge)
        return {
            "title": self.parsed.get("title"),
            "source": self.parsed["source"],
            "card": card,
            "sections": sections,
            "knowledge": knowledge,
            "figures_and_tables": figs_tabs,
            "notes": notes,
            "stats": {
                "notes": len(notes),
                "sections": len(sections),
                "with_anchor": sum(1 for n in notes if n.get("block_id")),
                "pages": self.parsed["source"]["pages"],
            },
        }


def flatten_notes(card: dict, sections: list[dict], knowledge: list[dict]) -> list[dict]:
    notes: list[dict] = []
    for s in sections or []:
        if s.get("purpose"):
            notes.append(s["purpose"])
        notes.extend(s.get("key_points") or [])
    for k in CARD_FIELD_ORDER:
        notes.extend((card or {}).get(k) or [])
    notes.extend(knowledge or [])
    return notes


CARD_LABELS = {
    "research_question": "研究问题",
    "data": "数据",
    "method": "方法",
    "conditions": "前提与条件",
    "findings": "主要发现",
    "conclusions": "结论",
    "limitations": "局限",
}


def collect_uncertainties(data: dict, parsed: dict, chk: dict | None = None) -> list[dict]:
    """把"未报告""取不到""需人工确认"逐条记下来，避免静默留空。"""
    items: list[dict] = []
    for p in parsed.get("ocr_pages") or []:
        items.append({"item": f"p.{p}", "kind": "ocr_page",
                      "issue": "该页无文字层，经 OCR 识别，需人工复核数值与公式",
                      "action": "人工核对 OCR 识别出的关键数值、符号与公式"})
    for p in parsed.get("scanned_pages") or []:
        items.append({"item": f"p.{p}", "kind": "scanned_page",
                      "issue": "该页无文字层（扫描页或整页图片），未纳入笔记", "action": "需人工 OCR 后补录"})
    for field, label in CARD_LABELS.items():
        if not data["card"].get(field):
            items.append({"item": label, "kind": "field_empty",
                          "issue": f"原文未见可判定为「{label}」的句子，字段留空而不是补造",
                          "action": "人工阅读确认原文是否报告"})
    empty_sec = [s for s in data["sections"] if not s.get("key_points")]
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

    with (out_dir / "anchors.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["note_id", "kind", "section", "page", "block_id", "chars", "text_head"])
        for i, n in enumerate(data["notes"], 1):
            w.writerow([i, n.get("kind", ""), n.get("section", ""), n.get("page"), n.get("block_id"),
                        len(n.get("text") or ""), (n.get("text") or "")[:80]])

    lines = [f"# {data.get('title') or 'Reading notes'}", ""]
    card = data["card"]
    lines.append("## 论文卡片")
    for key in CARD_FIELD_ORDER:
        label = CARD_LABELS[key]
        items = card.get(key) or []
        lines.append(f"- **{label}**")
        if not items:
            lines.append("  - （原文未明确报告）")
        for n in items:
            lines.append(f"  - {n['text']}  \n    <sub>p.{n.get('page')} · block {n.get('block_id')}</sub>")
    lines.append("")
    lines.append("## 章节笔记")
    for sec in data["sections"]:
        lines.append(f"### {sec['section']}  (p.{sec.get('page')})")
        if sec.get("purpose"):
            p = sec["purpose"]
            lines.append(f"- 目的：{p['text']} <sub>p.{p.get('page')} · block {p.get('block_id')}</sub>")
        for n in sec.get("key_points") or []:
            lines.append(f"- 要点：{n['text']} <sub>p.{n.get('page')} · block {n.get('block_id')}</sub>")
        if sec.get("numbers"):
            lines.append(f"- 数值：{', '.join(sec['numbers'])}")
        lines.append("")
    if data.get("figures_and_tables"):
        lines.append("## 图表索引")
        for ft in data["figures_and_tables"]:
            cap = ft.get("caption") or "（无题注）"
            meta_parts = [f"p.{ft.get('page')}"]
            if ft.get("block_id") is not None:
                meta_parts.append(f"block {ft['block_id']}")
            if ft.get("path"):
                meta_parts.append(ft["path"])
            lines.append(f"- [{ft.get('kind', 'figure')}] {cap} <sub>{' · '.join(meta_parts)}</sub>")
        lines.append("")
    lines.append("## 知识点")
    for k in data.get("knowledge") or []:
        sec_part = f" · {k['section']}" if k.get("section") else ""
        lines.append(f"- [{k['kind']}] {k['text']} <sub>p.{k.get('page')} · block {k.get('block_id')}{sec_part}</sub>")
    (out_dir / "notes.md").write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def sync_notes(out_dir: Path) -> dict:
    """Read an Agent-refined notes.json and deterministically regenerate all views."""
    notes_path = out_dir / "notes.json"
    if not notes_path.exists():
        raise FileNotFoundError(f"notes.json not found in {out_dir}")
    data = json.loads(notes_path.read_text(encoding="utf-8-sig"))
    card = data.get("card") or {}
    sections = data.get("sections") or []
    knowledge = data.get("knowledge") or []
    notes = flatten_notes(card, sections, knowledge)
    data["notes"] = notes
    pages = (data.get("source") or {}).get("pages")
    if pages is None:
        pages = (data.get("stats") or {}).get("pages", 0)
    data["stats"] = {
        "notes": len(notes),
        "sections": len(sections),
        "with_anchor": sum(1 for n in notes if n.get("block_id")),
        "pages": pages,
    }
    write_notes(out_dir, data)
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="构建或同步结构化笔记视图")
    ap.add_argument("--sync", action="store_true", help="从 notes.json 重新生成 notes.md / card.json / anchors.csv")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)
    out_dir = Path(args.out)
    if args.sync:
        data = sync_notes(out_dir)
        print(f"synced notes={data['stats']['notes']} sections={data['stats']['sections']} -> {out_dir}")
        return 0
    parsed_path = out_dir / "parsed.json"
    if not parsed_path.exists():
        print(f"error: {parsed_path} not found")
        return 2
    parsed = json.loads(parsed_path.read_text(encoding="utf-8-sig"))
    data = NoteBuilder(parsed).build()
    write_notes(out_dir, data)
    print(f"built notes={data['stats']['notes']} sections={data['stats']['sections']} -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
