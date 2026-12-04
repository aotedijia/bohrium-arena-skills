"""Shared input discovery for the notes and parsing entry points."""
from __future__ import annotations

from pathlib import Path

PDF_KEYS = ("pdf", "pdf_path", "file", "file_path", "input_file", "document", "paper", "source_file")
TEXT_KEYS = ("text_file", "markdown", "md", "txt", "file", "file_path", "input_file", "document", "paper", "source_file")
INLINE_KEYS = ("paper_text", "document_text", "text", "content", "passage", "abstract")
TEXT_EXTS = {".txt", ".md", ".markdown"}
SKIP_NAMES = {"task.md", "readme.md"}


def _resolve(p: str | Path, case_dir: Path | None, input_dir: Path | None) -> Path:
    path = Path(p)
    if not path.is_absolute():
        for base in (case_dir, input_dir):
            if base and (base / path).exists():
                return base / path
    return path


def find_pdfs(case: dict, case_dir: Path | None, input_dir: Path | None) -> list[Path]:
    found: list[Path] = []

    def add(p: str | Path) -> None:
        path = _resolve(p, case_dir, input_dir)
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


def find_text_inputs(case: dict, case_dir: Path | None, input_dir: Path | None) -> tuple[Path | None, str | None]:
    """Fallback when no PDF is supplied: return (.txt/.md path, None) or (None, inline_text)."""
    for key in TEXT_KEYS:
        val = case.get(key)
        if isinstance(val, str):
            path = _resolve(val, case_dir, input_dir)
            if path.suffix.lower() in TEXT_EXTS and path.is_file():
                return path, None
    for key in ("files", "inputs", "materials", "attachments"):
        for item in case.get(key) or []:
            raw = item if isinstance(item, str) else (
                next((item[k] for k in TEXT_KEYS if isinstance(item, dict) and isinstance(item.get(k), str)), None)
            )
            if raw:
                path = _resolve(raw, case_dir, input_dir)
                if path.suffix.lower() in TEXT_EXTS and path.is_file():
                    return path, None
    if input_dir and input_dir.is_dir():
        for ext in ("*.txt", "*.md"):
            for p in sorted(input_dir.rglob(ext)):
                if p.is_file() and p.name.lower() not in SKIP_NAMES:
                    return p, None
    for key in INLINE_KEYS:
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            return None, val.strip()
    return None, None
