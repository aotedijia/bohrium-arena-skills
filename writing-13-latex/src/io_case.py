"""Read /input/case.json into a project view: main .tex, companion files, .bib, supplied log, contract."""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import materials

TEX_KEYS = ("tex", "latex", "source", "main_tex", "manuscript", "draft", "paper", "text")
DIR_KEYS = ("project_dir", "data_dir", "materials_dir", "input_dir", "project", "files_dir")
BIB_KEYS = ("bib", "bibliography", "references", "refs_bib")
LOG_KEYS = ("log", "logs", "build_log", "compile_log", "error_log")
TEMPLATE_KEYS = ("template", "journal", "class", "venue", "style")
CONTRACT_KEYS = ("output_contract", "deliverables", "outputs")
LANG_KEYS = ("language", "lang", "locale")
MAX_CHARS = 400000


class CaseError(Exception):
    def __init__(self, code, message, detail=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}


def _pick(mapping, keys):
    for key in keys:
        if key in mapping and mapping[key] not in (None, "", [], {}):
            return key, mapping[key]
    return None, None


def _read_path(path, base_dir):
    return materials.read_source(path, base_dir)


def load(case_path, work_dir=None):
    path = Path(case_path)
    if not path.is_file():
        raise CaseError("no_case", "找不到 case.json：%s" % case_path, {"path": str(path)})
    try:
        case = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise CaseError("bad_case", "case.json 不是合法 JSON：%s" % exc, {"path": str(path)})
    if not isinstance(case, dict):
        raise CaseError("bad_case", "case.json 顶层必须是对象", {"type": type(case).__name__})

    base_dir = path.parent
    sources, notes = [], []
    main_tex, main_name = "", "main.tex"

    key, value = _pick(case, TEX_KEYS)
    if isinstance(value, str):
        if "\n" in value or value.lstrip().startswith("\\"):
            main_tex, main_name = value, "main.tex"
        elif (base_dir / value).is_file():
            src = _read_path(value, base_dir)
            main_tex, main_name = src["text"], Path(value).name
        else:
            main_tex, main_name = value, "main.tex"
    elif isinstance(value, dict) and "text" in value:
        main_tex = str(value.get("text") or "")
        main_name = Path(str(value.get("name") or "main.tex")).name
    elif isinstance(value, list) and value:
        parts = []
        for item in value:
            src = _read_path(item, base_dir) if isinstance(item, str) else None
            if src:
                parts.append(src["text"])
                sources.append(src)
                if src["name"].endswith(".tex") and main_name == "main.tex":
                    main_name = Path(src["name"]).name
        main_tex = "\n".join(parts)

    key, value = _pick(case, DIR_KEYS)
    if value:
        dirs = value if isinstance(value, list) else [value]
        for entry in dirs:
            root = Path(entry)
            if not root.is_absolute():
                root = base_dir / entry
            if not root.exists():
                notes.append("目录不存在：%s" % entry)
                continue
            for item in sorted(root.rglob("*")):
                if not item.is_file() or item.suffix.lower() not in materials.ALL_SUFFIXES:
                    continue
                if item.suffix.lower() == ".tex" and not main_tex:
                    main_tex = materials.read_text(item)[0]
                    main_name = item.name
                elif item.suffix.lower() in (".tex", ".bib", ".cls", ".sty"):
                    sources.append(materials.read_source(str(item)))
            if not main_tex:
                candidates = sorted(root.rglob("*.tex"))
                if candidates:
                    best = candidates[0]
                    main_tex, main_name = materials.read_text(best)[0], best.name

    key, value = _pick(case, ("files", "project_files", "attachments"))
    if isinstance(value, list):
        for entry in value:
            if not isinstance(entry, str):
                continue
            if not (base_dir / entry).is_file() and not Path(entry).is_file():
                notes.append("列出的文件不存在：%s" % entry)
                continue
            src = _read_path(entry, base_dir)
            sources.append(src)
            if src["kind"] == "tex" and not main_tex:
                main_tex, main_name = src["text"], Path(src["name"]).name
            elif src["kind"] == "log":
                notes.append("从 files 中读到编译日志：%s" % entry)
    if not main_tex:
        for fallback in ("main.tex", "paper.tex", "manuscript.tex"):
            candidate = base_dir / fallback
            if candidate.is_file():
                main_tex, main_name = materials.read_text(candidate)[0], fallback
                notes.append("从目录中取到 %s 作为主文件" % fallback)
                break

    bib_text, bib_name = "", "refs.bib"
    key, value = _pick(case, BIB_KEYS)
    if isinstance(value, str):
        if "\n" in value or value.lstrip().startswith("@"):
            bib_text = value
        elif (base_dir / value).is_file():
            bib_text, bib_name = materials.read_text(base_dir / value)[0], Path(value).name
    elif isinstance(value, list):
        chunks = []
        for item in value:
            if isinstance(item, str) and (base_dir / item).is_file():
                chunks.append(materials.read_text(base_dir / item)[0])
            elif isinstance(item, str):
                chunks.append(item)
        bib_text = "\n".join(chunks)
    if not bib_text:
        for src in sources:
            if src["kind"] == "bib":
                bib_text = src["text"]
                bib_name = Path(src["name"]).name
                break
    if not bib_text:
        found = sorted(base_dir.rglob("*.bib"))
        if found:
            bib_text, bib_name = materials.read_text(found[0])[0], found[0].name
            sources.append(materials.read_source(str(found[0])))

    log_text = ""
    key, value = _pick(case, LOG_KEYS)
    if isinstance(value, str):
        if "\n" in value or value.startswith(("This is", "! ")):
            log_text = value
        elif (base_dir / value).is_file():
            log_text = materials.read_text(base_dir / value)[0]
    if not log_text:
        for src in sources:
            if src["kind"] == "log":
                log_text = src["text"]
                break

    if not main_tex and not log_text:
        raise CaseError("no_materials", "case.json 中没有 .tex 源码，也没有可分析的编译日志",
                        {"keys": sorted(case.keys()), "notes": notes})

    _tk, template = _pick(case, TEMPLATE_KEYS)
    _ck, contract = _pick(case, CONTRACT_KEYS)
    _lk, language = _pick(case, LANG_KEYS)
    language = str(language or "").lower()
    if language not in ("zh", "en"):
        sample = (main_tex or "")[:4000]
        language = "zh" if len(re.findall(r"[\u4e00-\u9fff]", sample)) > 20 else "en"

    project_dir = None
    if work_dir:
        project_dir = Path(work_dir) / "project"
        project_dir.mkdir(parents=True, exist_ok=True)
        (project_dir / main_name).write_text(main_tex, encoding="utf-8")
        if bib_text:
            (project_dir / bib_name).write_text(bib_text, encoding="utf-8")

    return {
        "case_id": case.get("case_id") or case.get("id") or path.parent.name,
        "raw": case,
        "main_tex": main_tex,
        "main_name": main_name,
        "bib_text": bib_text,
        "bib_name": bib_name,
        "log_text": log_text,
        "template": template if isinstance(template, str) else
        (json.dumps(template, ensure_ascii=False) if template else ""),
        "contract": contract if isinstance(contract, dict) else {},
        "language": language,
        "sources": sources,
        "notes": notes,
        "project_dir": str(project_dir) if project_dir else "",
        "base_dir": str(base_dir),
    }
