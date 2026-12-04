"""Load a case: locate the text to polish, the genre, the audience and the term list.

The fixed evaluation cases are not visible in advance, so nothing here assumes a schema. The
loader looks for text under the usual key names, falls back to any long string in the JSON, and
records where it found what. If it cannot find text, it fails with an explicit reason instead of
inventing content.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import materials
import units
from util import cjk_ratio, read_text

TEXT_KEYS = [
    "draft", "manuscript", "source_text", "original_text", "text", "content", "body",
    "paragraphs", "sections", "passage", "abstract", "document", "input_text", "input",
    "\u539f\u6587", "\u6b63\u6587", "\u7a3f\u4ef6", "\u8349\u7a3f", "\u5f85\u6da6\u8272\u6587\u672c",
]
GENRE_KEYS = ["genre", "text_type", "document_type", "register", "style", "target_genre",
              "\u4f53\u88c1", "\u6587\u79cd", "\u98ce\u683c"]
AUDIENCE_KEYS = ["audience", "readers", "target_audience", "readership", "\u8bfb\u8005"]
LANG_KEYS = ["target_language", "output_language", "language", "lang", "\u76ee\u6807\u8bed\u8a00"]
JOURNAL_KEYS = ["journal", "target_journal", "venue", "publisher"]
TERM_KEYS = ["glossary", "terminology", "terms", "term_list", "termbase", "\u672f\u8bed\u8868", "\u672f\u8bed"]
CONTRACT_KEYS = ["output_contract", "outputs_contract", "required_outputs", "expected_outputs",
                 "deliverables", "outputs"]

GENRE_HINTS = [
    ("abstract", r"\babstract\b|\u6458\u8981"),
    ("introduction", r"\bintroduction\b|\u5f15\u8a00|\u5e8f\u8a00"),
    ("methods", r"\bmethods?\b|\bmaterials and methods\b|\u65b9\u6cd5|\u5b9e\u9a8c\u90e8\u5206"),
    ("results", r"\bresults?\b|\u7ed3\u679c"),
    ("discussion", r"\bdiscussion\b|\u8ba8\u8bba"),
    ("conclusion", r"\bconclusions?\b|\u7ed3\u8bba"),
    ("grant", r"\bgrant\b|\bproposal\b|\u57fa\u91d1|\u7533\u8bf7\u4e66"),
    ("response", r"\bresponse to (?:the )?reviewers?\b|\brebuttal\b|\u5ba1\u7a3f\u610f\u89c1|\u56de\u590d\u5ba1\u7a3f"),
    ("thesis", r"\bthesis\b|\bdissertation\b|\u5b66\u4f4d\u8bba\u6587|\u6bd5\u4e1a\u8bba\u6587"),
    ("review", r"\breview article\b|\brentgen\b|\b\u7efc\u8ff0\b"),
    ("cover_letter", r"\bcover letter\b|\u6e05\u6837\u4fe1"),
]


class CaseError(Exception):
    def __init__(self, code, message, detail=None):
        super().__init__(message)
        self.code = code
        self.detail = detail or {}


def _textify(value, depth=0):
    """Flatten a JSON value into text; returns '' when it holds no prose."""
    if depth > 6:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return ""
    if isinstance(value, list):
        parts = [_textify(v, depth + 1).strip() for v in value]
        parts = [p for p in parts if p]
        return "\n\n".join(parts)
    if isinstance(value, dict):
        for key in ("text", "content", "value", "body", "sentence", "paragraph"):
            if isinstance(value.get(key), str):
                return value[key]
        parts = []
        for k, v in value.items():
            piece = _textify(v, depth + 1).strip()
            if piece:
                parts.append("%s\n\n%s" % (str(k).strip(), piece))
        return "\n\n".join(parts)
    return ""


def _score(path, text):
    last = path.rsplit("/", 1)[-1].lower()
    weight = 0
    for i, key in enumerate(TEXT_KEYS):
        if last == key:
            weight = 100 - i
            break
    return (weight, min(len(text), 20000))


def _walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, path + "/" + str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, path + "/" + str(i))
    else:
        yield path, node


def _extract_top_text(case):
    candidates = []
    for key in TEXT_KEYS:
        if key in case:
            raw = case[key]
            # If the value looks like a path to a side file, let _find_explicit_side handle it.
            if isinstance(raw, str) and len(raw.strip()) <= 300 and raw.strip().lower().endswith(materials.SUFFIXES):
                continue
            text = _textify(raw).strip()
            if len(text) >= 40:
                candidates.append(("/" + key, text))
    if not candidates:
        return None
    candidates.sort(key=lambda c: _score(*c), reverse=True)
    path, text = candidates[0]
    others = [p for p, _ in candidates[1:]]
    return path, text, others


def _extract_walk_text(case):
    candidates = []
    for path, value in _walk(case):
        if isinstance(value, str) and len(value) >= 120:
            if re.match(r"^(?:https?://|/|[A-Za-z]:\\)", value.strip()):
                continue
            if not re.search(r"[A-Za-z\u4e00-\u9fff]", value):
                continue
            candidates.append((path, value))
    if not candidates:
        keys = sorted(case.keys()) if isinstance(case, dict) else []
        raise CaseError("no_text", "case.json 中没有找到待处理的正文文本", {"top_level_keys": keys})
    candidates.sort(key=lambda c: _score(*c), reverse=True)
    path, text = candidates[0]
    others = [p for p, _ in candidates[1:]]
    return path, text, others


def _extract_text(case):
    top = _extract_top_text(case)
    if top:
        return top
    return _extract_walk_text(case)


def _first(case, keys, default=None):
    for key in keys:
        if isinstance(case.get(key), str) and case[key].strip():
            return case[key].strip()
        if isinstance(case.get(key), list) and case[key]:
            return case[key]
    return default


def _norm_term(item):
    if isinstance(item, str):
        return {"preferred": item.strip(), "abbrev": "", "alts": [], "zh": "", "note": ""}
    if isinstance(item, (list, tuple)) and len(item) == 2:
        return {"preferred": str(item[0]).strip(), "abbrev": "", "alts": [str(item[1]).strip()],
                "zh": "", "note": ""}
    if not isinstance(item, dict):
        return None
    low = {str(k).lower(): v for k, v in item.items()}

    def pick(*names):
        for n in names:
            if isinstance(low.get(n), str) and low[n].strip():
                return low[n].strip()
        return ""

    preferred = pick("preferred", "term", "en", "english", "source", "target", "canonical", "form")
    zh = pick("zh", "chinese", "cn", "target_zh", "\u4e2d\u6587")
    alts = low.get("alts") or low.get("variants") or low.get("alternatives") or low.get("synonyms") or []
    if isinstance(alts, str):
        alts = [a.strip() for a in re.split(r"[;,/]", alts) if a.strip()]
    alts = [str(a).strip() for a in alts if str(a).strip() and str(a).strip() != preferred]
    return {
        "preferred": preferred,
        "abbrev": pick("abbrev", "abbreviation", "acronym", "short"),
        "alts": alts,
        "zh": zh if zh != preferred else "",
        "note": pick("note", "definition", "gloss", "comment"),
    }


def _terms(case):
    raw = None
    for key in TERM_KEYS:
        if key in case:
            raw = case[key]
            break
    if raw is None:
        return [], []
    if isinstance(raw, dict):
        items = []
        for k, v in raw.items():
            if isinstance(v, str):
                items.append({"preferred": k, "zh": v})
            elif isinstance(v, dict):
                items.append(dict(v, preferred=v.get("preferred", k)))
            elif isinstance(v, list):
                items.append({"preferred": k, "alts": v})
        raw = items
    if not isinstance(raw, list):
        return [], []
    terms, bad = [], []
    for item in raw:
        norm = _norm_term(item)
        if norm and norm["preferred"]:
            terms.append(norm)
        else:
            bad.append(str(item)[:80])
    conflicts = []
    seen_p, seen_a = {}, {}
    for t in terms:
        key = t["preferred"].lower()
        if key in seen_p:
            conflicts.append({"type": "duplicate_preferred", "value": t["preferred"],
                              "items": [seen_p[key], t["preferred"]]})
        seen_p.setdefault(key, t["preferred"])
        if t["abbrev"]:
            ak = t["abbrev"].lower()
            if ak in seen_a and seen_a[ak] != t["preferred"]:
                conflicts.append({"type": "abbrev_collision", "value": t["abbrev"],
                                  "items": [seen_a[ak], t["preferred"]]})
            seen_a.setdefault(ak, t["preferred"])
    return terms, conflicts


def _headings(case):
    """Section names taken from a dict-of-sections source, so they are not read as sentences."""
    out = set()
    for key in TEXT_KEYS:
        value = case.get(key)
        if isinstance(value, dict):
            for k, v in value.items():
                if isinstance(v, (str, list, dict)):
                    out.add(str(k).strip())
    return out


def _contract(case):
    for key in CONTRACT_KEYS:
        value = case.get(key)
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {str(v): "any" for v in value}
    return {}


def _genre(task_text, case):
    explicit = _first(case, GENRE_KEYS)
    if isinstance(explicit, str):
        return explicit.lower()
    hay = (task_text or "")[:4000]
    for name, pattern in GENRE_HINTS:
        if re.search(pattern, hay, re.I):
            return name
    return "unknown"


def _find_explicit_side(case, case_path):
    """Read a draft explicitly referenced by a file path inside case.json."""
    directory = Path(case_path).parent
    for _, value in _walk(case):
        if not isinstance(value, str):
            continue
        val = value.strip()
        if not val or len(val) > 300:
            continue
        if not val.lower().endswith(materials.SUFFIXES):
            continue
        candidate = (directory / val) if not Path(val).is_absolute() else Path(val)
        if candidate.exists() and candidate.is_file():
            text, _ = materials.read_any(candidate)
            if len(text.strip()) >= 40:
                return str(candidate), text, []
    return None


def _find_side(case, case_path):
    """Read a draft that the case points at, or a plausible side file next to case.json."""
    explicit = _find_explicit_side(case, case_path)
    if explicit:
        return explicit
    found = materials.find_side_file(case_path)
    if found:
        text, _ = materials.read_any(found)
        if len(text.strip()) >= 40:
            return str(found), text, []
    return None


def load(case_path, task_path=None):
    path = Path(case_path)
    if not path.exists():
        raise CaseError("case_missing", "输入文件不存在: %s" % path, {"path": str(path)})
    try:
        case = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CaseError("case_invalid", "case.json 无法解析: %s" % exc, {"path": str(path)})
    if not isinstance(case, dict):
        raise CaseError("case_invalid", "case.json 顶层必须是对象", {"type": type(case).__name__})

    task_text = ""
    for candidate in [task_path, path.parent / "task.md", path.parent / "task.txt"]:
        if candidate and Path(candidate).exists():
            task_text = read_text(candidate)
            break
    if not task_text and isinstance(case.get("task"), str) and case["task"].strip():
        task_text = case["task"].strip()

    # Priority: 1) top-level TEXT_KEYS -> 2) explicit file paths / side files -> 3) generic _walk() fallback
    found = _extract_top_text(case)
    if not found:
        found = _find_side(case, path)
    if not found:
        found = _extract_walk_text(case)
    text_path, text, others = found
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    terms, term_conflicts = _terms(case)
    genre = _genre(task_text, case)
    language = units.detect_language(text)
    target = _first(case, LANG_KEYS)
    if not isinstance(target, str):
        target = ""
    target = target.lower()
    if target.startswith("zh") or "\u4e2d\u6587" in target or "\u6c49\u8bed" in target:
        target = "zh"
    elif target.startswith("en") or "english" in target or "\u82f1\u6587" in target:
        target = "en"
    else:
        target = language if language in ("en", "zh") else "en"

    doc = units.build(text, _headings(case))
    return {
        "path": str(path),
        "case_id": str(case.get("case_id") or case.get("id") or path.stem),
        "task_text": task_text.strip(),
        "text_path": text_path,
        "other_text_paths": others,
        "text": text,
        "doc": doc,
        "format": units.format_of(text, case.get("format") if isinstance(case.get("format"), str) else None),
        "language": language,
        "target_language": target,
        "genre": genre,
        "audience": _first(case, AUDIENCE_KEYS) or "",
        "journal": _first(case, JOURNAL_KEYS) or "",
        "terms": terms,
        "term_conflicts": term_conflicts,
        "contract": _contract(case),
        "raw_keys": sorted(case.keys()),
    }


def cjk_share(text):
    return cjk_ratio(text)
