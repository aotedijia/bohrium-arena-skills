"""Write every deliverable and the structured result.json for one case."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import bibscan
import build as build_mod
import checks as checks_mod
import emit
import fix as fix_mod
import logscan
import render
import texscan

GRAPHIC_SUFFIXES = (".pdf", ".png", ".jpg", ".jpeg", ".eps")
TODO_MARKERS = ("TODO", "TBD", "XXX", "待补", "待确认", "FIXME")


def _stage_project(project, work_project):
    """Copy the whole manuscript directory next to the fixed main.tex.

    A .cls/.sty/.bst/图 that the template needs is part of the project: compiling from a directory
    that only holds main.tex fails on `File 'x.cls' not found`, which reads like a broken document.
    """
    base = Path(project.get("base_dir") or ".")
    suffixes = (".tex", ".bib", ".cls", ".sty", ".bst", ".bbl", ".png", ".jpg", ".jpeg", ".eps", ".pdf")
    copied = 0
    if not base.is_dir():
        return copied
    for item in base.rglob("*"):
        if not item.is_file() or item.suffix.lower() not in suffixes:
            continue
        if item.name in ("main.pdf", "result.json"):
            continue
        try:
            shutil.copyfile(item, work_project / item.name)
            copied += 1
        except OSError:
            continue
    return copied


def _render_preview(pdf_path, png_path):
    """First page as PNG when poppler is present; a reviewer can then see the layout without a PDF
    viewer, and the run says explicitly when this step is unavailable."""
    tool = shutil.which("pdftoppm")
    if not tool or not Path(pdf_path).is_file():
        return None
    import subprocess

    try:
        proc = subprocess.run([tool, "-png", "-r", "100", "-f", "1", "-l", "1", str(pdf_path),
                               str(png_path.with_suffix(""))], capture_output=True, text=True,
                              timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    candidates = sorted(png_path.parent.glob(png_path.stem + "*.png"))
    if proc.returncode == 0 and candidates:
        first = candidates[0]
        if first != png_path:
            first.replace(png_path)
        return png_path
    return None


def _engine_preference(text):
    """ctex/中文正文需要 xelatex 或 lualatex；pdflatex 会在字体与 Unicode 上报错。"""
    body = text or ""
    if re.search(r"\\documentclass(\[[^\]]*\])?\{ctex|\\usepackage(\[[^\]]*\])?\{ctex", body) or \
            len(re.findall(r"[\u4e00-\u9fff]", body)) > 40:
        return "xelatex"
    return None


def _write(path, text):
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def run(project, out_dir, options=None):
    options = options or {}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    language = project.get("language") or "en"

    scan = texscan.scan(project.get("main_tex") or "", project.get("main_name") or "main.tex")
    bib = bibscan.scan(project.get("bib_text") or "") if project.get("bib_text") else {
        "entries": [], "keys": [], "duplicates": [], "count": 0}
    scan["cite_keys"] = texscan.cite_keys(scan)

    supplied_log = project.get("log_text") or ""
    supplied_parsed = logscan.parse(supplied_log, (project.get("main_tex") or "").splitlines()) \
        if supplied_log else {}

    fixed_text, fixes = fix_mod.apply_fixes(project.get("main_tex") or "", scan, bib.get("keys"),
                                            options.get("fix_kinds"))
    if fixed_text.strip() != (project.get("main_tex") or "").strip():
        scan = texscan.scan(fixed_text, scan["name"])
        scan["cite_keys"] = texscan.cite_keys(scan)

    project_dir = project.get("project_dir")
    build_record = {"available": False, "notes": ["未提供项目目录，跳过编译"]}
    if project_dir and options.get("compile", True):
        work_project = Path(project_dir)
        staged = _stage_project(project, work_project)
        if staged:
            project.setdefault("notes", []).append("已把 %d 个工程文件（.cls/.sty/.bib/图）复制到构建目录" % staged)
        _write(work_project / (project.get("main_name") or "main.tex"), fixed_text)
        build_dir = out / "build"
        build_record = build_mod.build(work_project, project.get("main_name") or "main.tex", build_dir,
                                       compiler=options.get("compiler"),
                                       max_passes=options.get("max_passes", 4),
                                       prefer=_engine_preference(fixed_text))
        if build_record.get("pdf"):
            target = out / "main.pdf"
            try:
                shutil.copyfile(build_record["pdf"], target)
                build_record["pdf"] = str(target)
            except OSError as exc:
                build_record["notes"].append("PDF 复制失败：%s" % exc)
        preview = _render_preview(out / "main.pdf", out / "preview.png")
        if preview:
            build_record["preview"] = str(preview)

    log = logscan.parse(build_record.get("log_text") or "", fixed_text.splitlines()) \
        if build_record.get("log_text") else supplied_parsed
    log_source = "compile" if build_record.get("log_text") else ("supplied" if supplied_parsed else "none")

    # what a reader needs before anything else: did it build, what broke first, what to do next
    errors = (log or {}).get("errors") or []
    distro = ""
    for line in (build_record.get("log_text") or "").splitlines()[:5]:
        if "TeX Live" in line or "MiKTeX" in line or "pdfTeX" in line:
            distro = line.strip()[:120]
            break
    next_actions = []
    if not build_record.get("available"):
        next_actions.append("安装 TeX（命令行加 --compiler，或设置 TEX_COMPILER）后重跑，才能验证编译")
    for err in errors[:3]:
        if err.get("hint"):
            next_actions.append("第 %s 行：%s → %s" % (err.get("line") or "?", err.get("message"), err["hint"]))
    if build_record.get("available") and build_record.get("converged") and not errors:
        next_actions.append("编译已收敛，可直接用 main.tex 继续写作")
    compile_view = {
        "status": ("ok" if build_record.get("available") and build_record.get("converged") and not errors
                   else ("failed" if build_record.get("available") else "unavailable")),
        "engine": (build_record.get("compiler") or {}).get("name"),
        "engine_path": (build_record.get("compiler") or {}).get("path"),
        "distribution": distro,
        "passes": build_record.get("passes", 0),
        "converged": bool(build_record.get("converged")),
        "pdf": "main.pdf" if (out / "main.pdf").is_file() else None,
        "preview": "preview.png" if (out / "preview.png").is_file() else None,
        "first_error": ({"file": errors[0].get("file"), "line": errors[0].get("line"),
                         "message": errors[0].get("message"), "hint": errors[0].get("hint")}
                        if errors else None),
        "next_actions": next_actions[:5],
    }

    graphics_present = set()
    if project_dir:
        for path in Path(project_dir).rglob("*"):
            if path.is_file() and path.suffix.lower() in GRAPHIC_SUFFIXES:
                graphics_present.add(path.name)
    todo_markers = [m for m in TODO_MARKERS if m in fixed_text]
    check_result = checks_mod.evaluate(scan, bib, log, build_record, fixes, {
        "language": language, "graphics_present": graphics_present, "todo_markers": todo_markers,
        "allow_missing_title": False})

    _write(out / "main.tex", fixed_text)
    if project.get("bib_text"):
        _write(out / (project.get("bib_name") or "refs.bib"), project["bib_text"])
    _write(out / "fixes.jsonl", "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in fixes))
    _write(out / "errors.json", render.dumps(render.errors_json(scan, log, build_record)))
    _write(out / "compile.json", render.dumps(render.compile_json(build_record)))
    _write(out / "checks.json", render.dumps(check_result))
    _write(out / "build_report.md", render.build_report(language, build_record, log, scan, check_result,
                                                        fixes, project.get("notes")))

    sources = []
    for src in project.get("sources") or []:
        sources.append({"name": src.get("name"), "kind": src.get("kind"), "status": src.get("status"),
                        "lines": len(src.get("lines") or []),
                        "sha256": hashlib.sha256((src.get("text") or "").encode("utf-8")).hexdigest()[:16]})
    sources.insert(0, {"name": project.get("main_name") or "main.tex", "kind": "tex", "status": "ok",
                       "lines": len(fixed_text.splitlines()),
                       "sha256": hashlib.sha256(fixed_text.encode("utf-8")).hexdigest()[:16]})
    if project.get("bib_text"):
        sources.append({"name": project.get("bib_name") or "refs.bib", "kind": "bib", "status": "ok",
                        "lines": len(project["bib_text"].splitlines()),
                        "sha256": hashlib.sha256(project["bib_text"].encode("utf-8")).hexdigest()[:16]})
    _write(out / "sources.json", render.dumps({"sources": sources, "log_source": log_source,
                                              "template": project.get("template") or "",
                                              "language": language}))

    gaps = []
    if not build_record.get("available"):
        gaps.append("本环境未安装 TeX，未生成 PDF；编译结论来自静态检查与%s日志。"
                    % ("编译" if log_source == "compile" else "随案例提供的"))
    if log_source == "none":
        gaps.append("没有 .log 也没有编译，编译期错误未核验。")
    for item in check_result["failed_blocking"]:
        gaps.append("阻断检查未通过：%s" % item)
    for err in (log or {}).get("errors") or []:
        if err.get("line"):
            gaps.append("第 %s 行：%s" % (err["line"], err.get("message")))
            break
    _write(out / "uncertainty.json", render.dumps({"gaps": gaps, "log_source": log_source,
                                                   "compiler_available": bool(build_record.get("available")),
                                                   "unresolved_errors": len((log or {}).get("errors") or [])}))

    contract = project.get("contract") or {}
    mapped, unmapped = {}, []
    for field in contract:
        ok, target = emit.map_field(field, out, extra=("result.json", "qa.md"))
        if ok:
            mapped[field] = target
        else:
            unmapped.append(field)
    status = check_result["status"]
    result = {
        "case_id": project.get("case_id"),
        "status": status,
        "contract_fields": mapped,
        "contract_fields_unmapped": unmapped,
        "compile": compile_view,
        "checks": check_result["counts"],
        "fixes": len(fixes),
        "errors": len((log or {}).get("errors") or []),
        "warnings": len((log or {}).get("warnings") or []),
        "log_source": log_source,
        "outputs": sorted(p.name for p in out.iterdir() if p.is_file() and p.suffix != ".log"),
    }
    _write(out / "result.json", render.dumps(result))
    _write(out / "qa.md", render.qa_markdown(language, scan, bib, log, build_record, check_result, fixes,
                                             gaps, ", ".join(sorted(mapped)) or "无"))
    return {"scan": scan, "bib": bib, "log": log, "build": build_record, "fixes": fixes,
            "checks": check_result, "result": result, "gaps": gaps}
