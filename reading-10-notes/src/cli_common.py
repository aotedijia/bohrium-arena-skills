"""Shared input discovery for the notes and parsing entry points."""
from __future__ import annotations

from pathlib import Path

PDF_KEYS = ("pdf", "pdf_path", "file", "file_path", "input_file", "document", "paper", "source_file")
TEXT_FILE_KEYS = ("md", "md_path", "markdown_path", "text_path", "txt_path", *PDF_KEYS)
INLINE_TEXT_KEYS = ("text", "content", "paper_text", "markdown", "fulltext", "body")
TEXT_SUFFIXES = (".md", ".markdown", ".txt")


def find_pdfs(case: dict, case_dir: Path | None, input_dir: Path | None) -> list[Path]:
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


def find_text_inputs(case: dict, case_dir: Path | None, input_dir: Path | None) -> tuple[list[Path], str | None]:
    """Fallback input discovery: .md/.txt files or inline text when no PDF exists."""
    found: list[Path] = []

    def add(p: str | Path) -> None:
        path = Path(p)
        if not path.is_absolute():
            for base in (case_dir, input_dir):
                if base and (base / path).exists():
                    path = base / path
                    break
        if path.suffix.lower() in TEXT_SUFFIXES and path.exists() and path not in found:
            found.append(path)

    for key in TEXT_FILE_KEYS:
        val = case.get(key)
        if isinstance(val, str) and len(val) < 400 and "\n" not in val:
            add(val)
    for key in ("files", "inputs", "materials", "attachments"):
        for item in case.get(key) or []:
            if isinstance(item, str) and len(item) < 400 and "\n" not in item:
                add(item)
            elif isinstance(item, dict):
                for k in TEXT_FILE_KEYS:
                    v = item.get(k)
                    if isinstance(v, str) and len(v) < 400 and "\n" not in v:
                        add(v)
    if not found and input_dir and input_dir.is_dir():
        for ext in ("*.md", "*.markdown", "*.txt"):
            for p in sorted(input_dir.rglob(ext)):
                if p.is_file() and p.name.lower() != "task.md" and p not in found:
                    found.append(p)

    inline_text: str | None = None
    for key in INLINE_TEXT_KEYS:
        val = case.get(key)
        if isinstance(val, str) and len(val.strip()) >= 40:
            # Exclude bare file paths
            if not (len(val.strip()) < 260 and "\n" not in val and Path(val.strip()).suffix.lower() in (*TEXT_SUFFIXES, ".pdf")):
                inline_text = val.strip()
                break
    return found, inline_text
