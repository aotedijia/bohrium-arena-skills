"""Load an introduction-writing case: paper material, reference library, target language and style.

The material is whatever the case provides as the paper: abstract, method notes, results, figure
and table captions. Everything the checks call "evidence" must be findable in this text, so the raw
material is kept verbatim alongside each extracted field.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import materials
import parsers
import styles
from util import cjk_ratio, read_text

PAPER_KEYS = ["paper", "materials", "material", "manuscript", "draft", "text", "content", "body",
              "article", "原文", "材料", "稿件", "正文", "论文", "初稿"]
LIB_KEYS = ["references", "library", "bibliography", "refs", "bib", "citations", "文献库",
            "参考文献", "文献表", "引文"]
INTRO_KEYS = ["introduction", "intro", "sections", "outline", "structure", "draft_intro",
              "引言", "初稿", "结构"]
CONTRACT_KEYS = ["output_contract", "outputs_contract", "required_outputs", "expected_outputs",
                 "deliverables", "outputs"]
STYLE_KEYS = ["citation_style", "style", "reference_style", "format", "引用格式", "参考文献格式"]


class CaseError(Exception):
    def __init__(self, code, message, detail=None):
        super().__init__(message)
        self.code = code
        self.detail = detail or {}


def _walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, path + "/" + str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, path + "/" + str(i))
    else:
        yield path, node


def _textify(value, depth=0, base_dir=None):
    if depth > 6:
        return ""
    if isinstance(value, str):
        if base_dir is not None:
            side = _read_side_file(value, base_dir)
            if side:
                return side
        return value
    if isinstance(value, list):
        return "\n\n".join(p for p in (_textify(v, depth + 1, base_dir).strip() for v in value) if p)
    if isinstance(value, dict):
        if base_dir is not None:
            for pkey in ("path", "file", "filepath", "filename"):
                if isinstance(value.get(pkey), str):
                    side = _read_side_file(value[pkey], base_dir)
                    if side:
                        return side
        for key in ("text", "content", "value", "body", "sentence", "abstract"):
            if isinstance(value.get(key), str):
                return value[key]
        parts = []
        for k, v in value.items():
            piece = _textify(v, depth + 1, base_dir).strip()
            if piece:
                parts.append("%s\n\n%s" % (str(k).strip(), piece))
        return "\n\n".join(parts)
    return ""


def _read_side_file(value, base_dir):
    if not isinstance(value, str) or len(value) > 400 or "\n" in value:
        return ""
    if Path(value).suffix.lower() not in materials.SUFFIXES:
        return ""
    for candidate in ([Path(base_dir) / value] if base_dir else []) + [Path(value)]:
        if candidate.is_file():
            text, _kind = materials.read_any(candidate)
            return text or ""
    return ""


def _extract_paper(case, base_dir, case_path=None):
    for key in PAPER_KEYS:
        if key in case and not isinstance(case[key], (int, float, bool)):
            raw = case[key]
            text = _read_side_file(raw, base_dir) or _textify(raw, 0, base_dir)
            text = text.strip()
            if len(text) >= 40:
                return "/" + key, text
    best = None
    for path, value in _walk(case):
        if isinstance(value, str) and len(value) >= 200:
            if re.match(r"^(?:https?://|[A-Za-z]:\\|/)", value.strip()):
                continue
            if parsers.looks_like(value) in ("bibtex", "ris", "tagged"):
                continue
            if best is None or len(value) > len(best[1]):
                best = (path, value)
    if best:
        return best
    if case_path is not None:
        side = materials.find_side_file(
            case_path,
            ("paper", "manuscript", "draft", "article", "material", "main", "text"),
            exclude_suffixes=(".bib", ".ris", ".nbib", ".enw", ".json"),
        )
        if side is not None:
            text, _kind = materials.read_any(side)
            text = (text or "").strip()
            if len(text) >= 40:
                return side.name, text
    raise CaseError("no_paper", "case.json 中没有找到论文材料", {"keys": sorted(case.keys())})


def _extract_library(case, base_dir, case_path=None):
    for key in LIB_KEYS:
        value = case.get(key)
        if value in (None, "", [], {}):
            continue
        return "/" + key, value
    for path, value in _walk(case):
        if isinstance(value, str) and parsers.looks_like(value) in ("bibtex", "ris", "tagged"):
            return path, value
        if isinstance(value, list) and value and isinstance(value[0], dict):
            if {"title", "author", "authors"} & set(value[0].keys()):
                return path, value
    if case_path is not None:
        side = materials.find_side_file(
            case_path,
            ("bib", "ref", "library", "citation"),
            suffixes=(".bib", ".ris", ".nbib", ".enw"),
        )
        if side is not None:
            return side.name, str(side)
    return None, None


def _extract_intro(case, base_dir):
    for key in INTRO_KEYS:
        value = case.get(key)
        if value in (None, "", [], {}):
            continue
        if isinstance(value, dict):
            return "/" + key, value
        text = _read_side_file(value, base_dir) or _textify(value, 0, base_dir)
        if text.strip().startswith("{"):
            try:
                return "/" + key, json.loads(text)
            except json.JSONDecodeError:
                pass
    return None, None


def _extract_existing_draft(case, base_dir):
    for key in ("existing_intro", "original_intro", "previous_intro", "draft_intro",
                "introduction", "intro", "引言", "初稿"):
        value = case.get(key)
        if not value or isinstance(value, dict):
            continue
        text = (_read_side_file(value, base_dir) or _textify(value, 0, base_dir)).strip()
        if len(text) >= 40 and not text.startswith("{"):
            return text
    return ""


def _first(case, keys):
    for key in keys:
        if isinstance(case.get(key), str) and case[key].strip():
            return case[key].strip()
    return ""


def _contract(case):
    for key in CONTRACT_KEYS:
        value = case.get(key)
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {str(v): "any" for v in value}
    return {}


def _style(case, task_text):
    raw = _first(case, STYLE_KEYS)
    if not raw:
        m = re.search(r"(GB/T\s*7714|APA|Vancouver|IEEE|Nature|顺序编码|著者[—\-－]出版年)", task_text or "", re.I)
        raw = m.group(1) if m else ""
    style, defaulted, reason = styles.resolve_style_info(raw)
    return style, raw, defaulted, reason


def _language(case, task_text, paper):
    explicit = _first(case, ("language", "lang", "target_language", "output_language", "语言", "目标语言"))
    if explicit:
        low = explicit.lower()
        if low.startswith(("zh", "cn")) or any(k in low for k in ("chinese", "中文", "汉语")):
            return "zh"
        if low.startswith("en") or any(k in low for k in ("english", "英文", "英语")):
            return "en"
    if task_text:
        if re.search(r"(?:write|draft|output|produce|compose)\b.{0,30}\bin\s+english\b|language\s*[:=]\s*en(?:glish)?\b|用英文|英文撰写|英文写作|目标语言[：:\s]*英文", task_text, re.I):
            return "en"
        if re.search(r"(?:write|draft|output|produce|compose)\b.{0,30}\bin\s+chinese\b|language\s*[:=]\s*(?:zh|chinese)\b|用中文|中文撰写|中文写作|目标语言[：:\s]*中文", task_text, re.I):
            return "zh"
    return "zh" if cjk_ratio(paper) > 0.3 else "en"


def load(case_path, task_path=None, intro_path=None):
    path = Path(case_path)
    if not path.exists():
        raise CaseError("case_missing", "输入文件不存在: %s" % path, {"path": str(path)})
    try:
        case = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CaseError("case_invalid", "case.json 无法解析: %s" % exc, {"path": str(path)})
    if not isinstance(case, dict):
        raise CaseError("case_invalid", "case.json 顶层必须是对象")

    task_text = ""
    for candidate in [task_path, path.parent / "task.md", path.parent / "task.txt"]:
        if candidate and Path(candidate).exists():
            task_text = read_text(candidate)
            break

    paper_path, paper = _extract_paper(case, path.parent, path)
    paper = paper.replace("\r\n", "\n").replace("\r", "\n")

    lib_path, lib_value = _extract_library(case, path.parent, path)
    if lib_value is None:
        records, parse_errors, lib_format = [], [], "none"
    else:
        records, parse_errors, lib_format = parsers.parse_library(lib_value, path.parent)

    intro_path_used, intro = _extract_intro(case, path.parent)
    existing_draft = _extract_existing_draft(case, path.parent)
    if intro_path and Path(intro_path).is_file():
        try:
            intro = json.loads(Path(intro_path).read_text(encoding="utf-8-sig"))
            intro_path_used = str(intro_path)
        except json.JSONDecodeError as exc:
            raise CaseError("intro_invalid", "引言 JSON 无法解析: %s" % exc, {"path": str(intro_path)})

    style, style_raw, style_defaulted, style_default_reason = _style(case, task_text)
    language = _language(case, task_text, paper)

    return {
        "path": str(path),
        "case_id": str(case.get("case_id") or case.get("id") or path.stem),
        "task_text": task_text.strip(),
        "paper": paper, "paper_path": paper_path,
        "library": records, "library_path": lib_path, "library_format": lib_format,
        "parse_errors": parse_errors,
        "intro": intro, "intro_path": intro_path_used,
        "existing_draft": existing_draft,
        "style": style, "style_raw": style_raw,
        "style_defaulted": style_defaulted, "style_default_reason": style_default_reason,
        "language": language,
        "contract": _contract(case),
        "raw_keys": sorted(case.keys()),
    }
