"""Dependency probe: says what this skill can and cannot do on this machine.

Run it first. It never installs anything and never fails silently: a missing
component is reported with the exact command that would fix it.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys


def probe() -> dict:
    out: dict = {"python": sys.version.split()[0], "checks": {}, "ready": True}

    def add(name: str, ok: bool, detail: str, fix: str = "", *, optional: bool = False) -> None:
        out["checks"][name] = {"ok": ok, "detail": detail, "optional": optional}
        if fix:
            out["checks"][name]["fix"] = fix
        if not ok and not optional:
            out["ready"] = False

    try:
        import pymupdf

        ver = (pymupdf.__doc__ or "").strip().splitlines()[0].rstrip(":")
        add("pymupdf", True, ver or "pymupdf 可用")
    except ImportError as exc:
        add("pymupdf", False, f"未安装 ({exc})", "python -m pip install pymupdf")

    try:
        import rdflib

        add("rdflib", True, f"rdflib {getattr(rdflib, '__version__', '')}".strip(), optional=True)
    except ImportError:
        add("rdflib", False, "未安装（可选，用于 TriG 语法解析校验）", "python -m pip install rdflib", optional=True)

    try:
        from PIL import Image  # noqa: F401

        add("pillow", True, "可用（用于图块重编码）", optional=True)
    except ImportError:
        add("pillow", False, "未安装（可选）", "python -m pip install pillow", optional=True)

    pdftotext = shutil.which("pdftotext")
    add("pdftotext", bool(pdftotext), pdftotext or "未找到（可选的回退路径）", "安装 poppler-utils", optional=True)

    tess = shutil.which("tesseract")
    add("tesseract", bool(tess), tess or "未找到（可选）：扫描页将无法 OCR", "安装 tesseract-ocr", optional=True)

    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="检查本机依赖")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = probe()
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for name, st in res["checks"].items():
            mark = "ok " if st["ok"] else "缺失"
            print(f"[{mark}] {name}: {st['detail']}")
        print("ready" if res["ready"] else "not ready")
    return 0 if res["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
