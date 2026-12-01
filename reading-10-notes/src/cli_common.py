"""Shared input discovery for the notes and parsing entry points."""
from __future__ import annotations

from pathlib import Path

PDF_KEYS = ("pdf", "pdf_path", "file", "file_path", "input_file", "document", "paper", "source_file")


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
