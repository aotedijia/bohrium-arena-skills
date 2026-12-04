"""Discover the case fields and assemble the material bundle.

Cases for this topic arrive in two shapes: a list of material files (config, logs, code, data notes,
draft) or one combined text. Both are handled, and the kind of each source is decided by suffix
first and content second, so a `.txt` that is really a training log is still parsed as one.
"""
from __future__ import annotations

import re
from pathlib import Path

import materials

DRAFT_KEYS = ("draft", "manuscript", "section", "text", "content", "body", "paper", "草稿", "正文",
              "材料", "materials_text")
FILES_KEYS = ("materials", "files", "inputs", "sources", "materials_files", "输入", "材料文件")
CONFIG_KEYS = ("config", "configs", "hyperparameters", "hparams", "配置")
LOG_KEYS = ("log", "logs", "run_log", "training_log", "日志")
CODE_KEYS = ("code", "script", "scripts", "source_code", "代码")
DATA_KEYS = ("dataset", "data", "data_note", "data_description", "数据", "数据集")
NOTE_KEYS = ("notes", "records", "experiment_notes", "protocol", "说明", "记录")
TASK_KEYS = ("task", "instruction", "instructions", "prompt", "任务")
LANG_KEYS = ("language", "lang", "语言")
CONTRACT_KEYS = ("output_contract", "outputs_contract", "required_outputs", "expected_outputs",
                 "deliverables", "outputs")
MAX_FILES = 40
MAX_CHARS = 120000


class CaseError(Exception):
    def __init__(self, code, message, detail=None):
        super().__init__(message)
        self.code = code
        self.detail = detail or {}


def _pick(case, keys):
    for key in keys:
        if key in case and case[key] not in (None, ""):
            return key, case[key]
    return None, None


def _as_paths(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def _looks_like_path(value):
    if not isinstance(value, str) or len(value) > 260 or "\n" in value:
        return False
    suf = Path(value).suffix.lower()
    return suf in materials.ALL_SUFFIXES or suf == ".pdf"


FENCE_RE = re.compile(r"```([A-Za-z0-9_+\-]*)\n(.*?)```", re.S)


def _classify_block(body):
    if re.search(r"(?m)^\s*(?:def |class |import |from \w+ import)", body):
        return "code"
    if re.search(r"(?m)^\s*\[?(epoch|step|iter)\s*[=: ]?\d", body, re.I) or \
       re.search(r"(?m)^\s*\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", body):
        return "log"
    if len(re.findall(r"(?m)^\s*[\w.\-]+\s*[:=]", body)) >= 3:
        return "config"
    return "note"


def _split_fences(source):
    """A combined material file often puts config/log/code in fenced blocks with prose around them."""
    text = source.get("text") or ""
    blocks = FENCE_RE.findall(text)
    if len(blocks) < 2:
        return [source]
    parts, prose = [], FENCE_RE.sub("\u0000", text)
    for i, (_lang, body) in enumerate(blocks, 1):
        parts.append(_source("%s#block%d" % (source["name"], i), body, kind=_classify_block(body)))
    remainder = re.sub(r"\n{3,}", "\n\n", prose.replace("\u0000", "")).strip()
    if len(remainder) >= 120:
        parts.append(_source(source["name"] + "#prose", remainder, kind="text"))
    return parts


def _source(name, text, kind=None, status="ok"):
    lines = (text or "").splitlines()
    return {"name": name, "kind": kind or materials.guess_kind(name, text), "text": text,
            "lines": lines, "status": status}


def _expand(value, base_dir):
    """A field may be a path, a list of paths, a {name: text} mapping or an inline blob."""
    out = []
    if isinstance(value, str):
        if _looks_like_path(value):
            source = materials.read_source(value, base_dir)
            if source["status"] != "ok":
                out.append(_source(value, "", status=source["status"]))
            else:
                out.append(_source(value, source["text"]))
        else:
            out.append(_source("inline", value))
    elif isinstance(value, list):
        for item in value:
            out.extend(_expand(item, base_dir))
    elif isinstance(value, dict):
        for key, item in value.items():
            for src in _expand(item, base_dir):
                src["name"] = str(key) if src["name"] == "inline" else src["name"]
                out.append(src)
    return out


def load(case_path, extra_intro=None):
    path = Path(case_path)
    if not path.is_file():
        raise CaseError("no_case", "找不到 case.json", {"path": str(path)})
    import json
    try:
        case = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise CaseError("bad_case", "case.json 不是合法 JSON", {"error": str(exc)})
    base_dir = path.parent

    sources = []
    for keys, kind in ((CONFIG_KEYS, "config"), (LOG_KEYS, "log"), (CODE_KEYS, "code"),
                       (DATA_KEYS, "data"), (NOTE_KEYS, "note")):
        _key, value = _pick(case, keys)
        for src in _expand(value, base_dir):
            if kind in ("config", "log", "code", "data") and src["kind"] == "text":
                src["kind"] = kind
            sources.append(src)

    _fk, files_value = _pick(case, FILES_KEYS)
    for src in _expand(files_value, base_dir):
        sources.append(src)

    directory = None
    for key in ("data_dir", "materials_dir", "input_dir"):
        if isinstance(case.get(key), str):
            directory = base_dir / case[key]
    if directory and Path(directory).is_dir():
        for item in sorted(Path(directory).iterdir()):
            if item.is_file() and item.suffix.lower() in materials.ALL_SUFFIXES:
                src = materials.read_source(item.name, directory)
                if src["status"] == "ok":
                    sources.append(_source(item.name, src["text"]))
            if len(sources) >= MAX_FILES:
                break

    draft = ""
    _dk, draft_value = _pick(case, DRAFT_KEYS)
    draft_sources = _expand(draft_value, base_dir) if draft_value is not None else []
    for src in draft_sources:
        if src["kind"] in ("text", "note") and len(src["text"]) > len(draft):
            draft = src["text"]
        else:
            sources.append(src)
    if not draft:
        # a draft may still be one of the listed files: take the longest markdown/text one
        candidates = [s for s in sources if s["kind"] == "text" and len(s["text"]) > 200]
        if candidates:
            best = max(candidates, key=lambda s: len(s["text"]))
            draft = best["text"]
            sources = [s for s in sources if s is not best]

    case_id = case.get("case_id") or case.get("id") or path.stem
    if not sources and not draft:
        raise CaseError("no_materials", "case.json 中没有找到方法与实验材料",
                        {"keys": sorted(case.keys()), "case_id": case_id})

    # a combined material file: split fenced blocks, and use the surrounding prose as the draft
    expanded = []
    for src in sources:
        if len(FENCE_RE.findall(src.get("text") or "")) >= 2:
            parts = _split_fences(src)
        else:
            parts = [src]
        for part in parts:
            if part["name"].endswith("#prose") and len(part["text"]) > len(draft):
                draft = part["text"]
            else:
                expanded.append(part)
    sources = expanded

    deduped, seen = [], set()
    for src in sources:
        token = (src["name"], src["text"][:120])
        if token in seen:
            continue
        seen.add(token)
        src["text"] = src["text"][:MAX_CHARS]
        deduped.append(src)

    _tk, task = _pick(case, TASK_KEYS)
    task_text = ""
    for sibling in ("task.md", "task.txt"):
        cand = base_dir / sibling
        if cand.is_file():
            try:
                task_text = cand.read_text(encoding="utf-8-sig")
            except OSError:
                task_text = ""
            if task_text:
                break
    _lk, language = _pick(case, LANG_KEYS)
    language = str(language or "").lower()
    if language not in ("zh", "en"):
        language = "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in (draft or "")[:2000]) else "en"
        if not draft and deduped:
            sample = " ".join(s["text"][:600] for s in deduped[:3])
            language = "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in sample) else "en"
    _ck, contract = _pick(case, CONTRACT_KEYS)
    return {"case_id": case_id,
            "task": str(task or ""), "task_text": task_text, "language": language, "draft": draft,
            "sources": deduped, "contract": contract or {}, "raw_keys": sorted(case.keys()),
            "path": str(path)}
