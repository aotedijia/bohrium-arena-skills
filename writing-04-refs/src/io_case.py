"""Load a citation-management case: manuscript text, reference library, target style.

Field names are not fixed by the platform, so the loader tries the usual synonyms and records
where it found what. A missing manuscript or library is an error with a reason, not a guess.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import materials
import parsers
import styles
import cite
from util import cjk_ratio, read_text

TEXT_KEYS = ["manuscript", "draft", "text", "paper", "content", "body", "article", "document",
             "原文", "正文", "稿件", "论文"]
LIB_KEYS = ["references", "library", "bibliography", "refs", "bib", "citations", "reference_list",
            "文献库", "参考文献", "文献表", "引文"]
STYLE_KEYS = ["style", "citation_style", "reference_style", "target_style", "format", "规范",
              "引用格式", "参考文献格式"]
CONTRACT_KEYS = ["output_contract", "outputs_contract", "required_outputs", "expected_outputs",
                 "deliverables", "outputs"]


class CaseError(Exception):
    def __init__(self, code, message, detail=None):
        super().__init__(message)
        self.code = code
        self.detail = detail or {}


def _textify(value, depth=0):
    if depth > 6:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n\n".join(p for p in (_textify(v, depth + 1).strip() for v in value) if p)
    if isinstance(value, dict):
        for key in ("text", "content", "value", "body", "sentence"):
            if isinstance(value.get(key), str):
                return value[key]
        parts = []
        for k, v in value.items():
            piece = _textify(v, depth + 1).strip()
            if piece:
                parts.append("%s\n\n%s" % (str(k).strip(), piece))
        return "\n\n".join(parts)
    return ""


def _walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, path + "/" + str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, path + "/" + str(i))
    else:
        yield path, node


def _extract_text(case):
    for key in TEXT_KEYS:
        if key in case:
            text = _textify(case[key]).strip()
            if len(text) >= 40:
                return "/" + key, text
    best = None
    for path, value in _walk(case):
        if isinstance(value, str) and len(value) >= 200:
            if re.match(r"^(?:https?://|[A-Za-z]:\\|/)", value.strip()):
                continue
            if not re.search(r"[A-Za-z\u4e00-\u9fff]", value):
                continue
            if best is None or len(value) > len(best[1]):
                best = (path, value)
    if best:
        return best
    raise CaseError("no_manuscript", "case.json 中没有找到稿件正文", {"keys": sorted(case.keys())})


def _extract_library(case, base_dir):
    for key in LIB_KEYS:
        if key in case:
            value = case[key]
            if value in (None, "", [], {}):
                continue
            return "/" + key, value
    for path, value in _walk(case):
        if isinstance(value, str) and re.search(r"@\w+\s*[{(]|^TY  - ", value, re.M):
            return path, value
        if isinstance(value, list) and value and isinstance(value[0], dict):
            if {"title", "author"} & set(value[0].keys()):
                return path, value
    raise CaseError("no_library", "case.json 中没有找到文献库", {"keys": sorted(case.keys())})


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


def load(case_path, task_path=None):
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

    text_path, text = _extract_text(case)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lib_path, lib_value = _extract_library(case, path.parent)
    records, parse_errors, lib_format = parsers.parse_library(lib_value, path.parent)
    if not records:
        raise CaseError("library_unreadable", "文献库无法解析出任何条目",
                        {"format": lib_format, "errors": parse_errors})

    style_raw = _first(case, STYLE_KEYS)
    style = styles.resolve_style(style_raw or _style_from_task(task_text))
    language = "zh" if cjk_ratio(text) > 0.3 else "en"
    units, occurrences = cite.scan(text)

    return {
        "path": str(path),
        "case_id": str(case.get("case_id") or case.get("id") or path.stem),
        "task_text": task_text.strip(),
        "text": text, "text_path": text_path,
        "library_path": lib_path, "library_format": lib_format,
        "library": records, "parse_errors": parse_errors,
        "style": style, "style_raw": style_raw,
        "language": language,
        "format": "latex" if re.search(r"\\documentclass|\\cite\{|\\begin\{document\}", text) else "md",
        "units": units, "occurrences": occurrences,
        "contract": _contract(case),
        "raw_keys": sorted(case.keys()),
    }


def _style_from_task(task_text):
    low = (task_text or "").lower()
    for needle, style in (("gb/t", "gbt7714"), ("gbt", "gbt7714"), ("国标", "gbt7714"),
                          ("apa", "apa"), ("vancouver", "vancouver"), ("ieee", "ieee"),
                          ("nature", "nature")):
        if needle in low:
            return style
    return ""
