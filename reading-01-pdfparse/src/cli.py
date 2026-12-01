"""Single entry point used by the harness.

Reads the case description, parses every PDF it names (or every PDF in the input
directory), writes the bundle and ``result.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from emit import build_result  # noqa: E402
from parse_document import parse  # noqa: E402

PDF_KEYS = ("pdf", "pdf_path", "file", "file_path", "input_file", "document", "paper", "source_file")


def find_pdfs(case: dict, case_dir: Path | None, input_dir: Path | None) -> list[Path]:
    """Collect input PDFs from the case description, then the input directory."""
    found: list[Path] = []

    def add(p: str | Path) -> None:
        path = Path(p)
        if not path.is_absolute():
            for base in (case_dir, input_dir):
                if base and (base / path).exists():
                    path = base / path
                    break
        if path.suffix.lower() == ".pdf" and path.exists() and path not in found:
            found.append(path)

    for key in PDF_KEYS:
        val = case.get(key)
        if isinstance(val, str):
            add(val)
    for key in ("files", "inputs", "materials", "attachments"):
        for item in case.get(key) or []:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                for k in PDF_KEYS:
                    if isinstance(item.get(k), str):
                        add(item[k])
    if not found and input_dir and input_dir.is_dir():
        found.extend(sorted(p for p in input_dir.rglob("*.pdf") if p.is_file()))
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="文献文档解析：PDF -> 结构 + 证据 + result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    case: dict = {}
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            case = {}

    pdfs = find_pdfs(case, case_path.parent, Path(args.input))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    Path(args.work).mkdir(parents=True, exist_ok=True)

    if not pdfs:
        result = {
            "case_id": case.get("case_id") or case_path.stem,
            "status": "failed",
            "error": "no PDF found in case.json or input directory",
            "artifacts": [],
            "limits": ["输入缺失：未找到 PDF"],
        }
        (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print("failed: no input PDF")
        return 2

    parsed = parse(pdfs[0], out_dir)
    limits = _limits(parsed)
    parsed["limits"] = limits
    if parsed["source"]["pages"] == 0:
        parsed["status"] = "failed"
        if not (parsed.get("source") or {}).get("error"):
            limits.append("没有可解析的页面：PyMuPDF 与 pdftotext 均不可用，或 PDF 无内容")
    else:
        parsed["status"] = "partial" if _is_partial(parsed) else "success"
    result = build_result(case_path if case_path.exists() else None, out_dir, parsed, limits)

    if len(pdfs) > 1:
        result["extra_inputs"] = [p.name for p in pdfs[1:]]
        result["limits"].append(f"本次只解析第一个 PDF；其余 {len(pdfs) - 1} 个未处理")

    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    c = parsed["checks"]
    print(
        f"ok pages={parsed['source']['pages']} coverage={c['coverage']:.2%} sections={c['sections']} "
        f"tables={c['tables']} figures={c['figures']} -> {out_dir / 'result.json'}"
    )
    return 0


def _is_partial(parsed: dict) -> bool:
    return bool(parsed.get("scanned_pages")) or parsed["checks"]["coverage"] < 0.9


def _limits(parsed: dict) -> list[str]:
    limits = []
    c = parsed["checks"]
    err = (parsed.get("source") or {}).get("error")
    if err == "encrypted":
        limits.append("PDF 有打开口令：未尝试破解，未产出正文；需提供无口令版本")
    elif err == "unreadable":
        limits.append("文件无法作为 PDF 打开（损坏或格式不符）：未产出正文")
    for w in parsed.get("warnings") or []:
        if "解析失败" in w:
            limits.append(w)
    if parsed["source"]["pages"] == 0:
        if not limits:
            limits.append("未解析出任何页面：文件为空或页面全部不可读")
        return limits
    if parsed.get("scanned_pages"):
        pages = parsed["scanned_pages"]
        limits.append(f"{len(pages)} 页无文字层（第 {pages[:6]} 页），未做 OCR，仅记录为图像页")
    if c["coverage"] < 0.95:
        limits.append(f"字符覆盖 {c['coverage']:.2%}，低于 95%，需人工复核缺字页")
    if c["order_violations"]:
        limits.append(f"阅读顺序有 {c['order_violations']} 处回跳，需人工复核")
    if not parsed["tables"]:
        limits.append("未检测到带框线表格；无框线表格以正文行保留，未还原单元格")
    if not parsed["figures"]:
        limits.append("未裁剪到图块，图页仅保留图注与页码证据")
    limits.append("图内小字已并入图块，不作为正文输出")
    limits.append("表格合并单元格按检测到的网格输出，跨页续表不自动拼接")
    return limits


if __name__ == "__main__":
    raise SystemExit(main())
