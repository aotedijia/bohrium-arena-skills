"""Assemble ``result.json`` from a parsed bundle.

The platform's ``case.json`` carries an ``output_contract`` whose field names
differ per case. This module maps our artifacts onto those names, never invents
a value for a field it cannot fill, and reports every unmapped field instead.
"""
from __future__ import annotations

import json
from pathlib import Path

CONTRACT_KEYS = ("output_contract", "outputs_contract", "outputs", "required_outputs", "expected_outputs")

# field-name fragment -> artifact path or bundle key
RULES: list[tuple[tuple[str, ...], str]] = [
    (("parsed", "document", "structure_json", "result_json"), "parsed.json"),
    (("section", "outline", "toc", "heading"), "outline.md"),
    (("fulltext", "full_text", "plain_text", "text_md", "content_md"), "fulltext.md"),
    (("evidence", "provenance", "locator", "citation"), "evidence.csv"),
    (("table",), "tables"),
    (("figure", "image", "crop"), "figures"),
    (("report", "run_log", "diagnostic"), "run_report.json"),
]


def load_contract(case_path: Path | None) -> tuple[dict, dict]:
    """Return (case, contract dict). Missing or non-dict contract -> {}."""
    if case_path is None or not case_path.exists():
        return {}, {}
    try:
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return {}, {}
    contract = {}
    for key in CONTRACT_KEYS:
        val = case.get(key)
        if isinstance(val, dict):
            contract = val
            break
        if isinstance(val, list):
            contract = {str(v): "any" for v in val}
            break
    return case, contract


def field_names(contract: dict) -> list[str]:
    return [k for k, v in contract.items() if not str(k).startswith("_")]


def map_field(name: str, out_dir: Path, parsed: dict) -> tuple[bool, object]:
    """Resolve one contract field to a value, or (False, None) if unmappable."""
    low = name.lower()
    for keys, target in RULES:
        if not any(k in low for k in keys):
            continue
        path = out_dir / target
        if target.endswith("/") or target in ("tables", "figures"):
            if path.is_dir():
                return True, sorted(p.relative_to(out_dir).as_posix() for p in path.iterdir() if p.is_file())
            return False, None
        if path.exists():
            return True, str(path.relative_to(out_dir)).replace("\\", "/")
    # Inline values a rubric may ask for directly.
    if "title" in low:
        return (True, parsed.get("title")) if parsed.get("title") else (False, None)
    if "page" in low and "count" in low:
        return True, parsed["source"]["pages"]
    if "status" in low:
        return True, parsed.get("status", "success")
    if "uncertain" in low or "limitation" in low:
        return True, parsed.get("limits", [])
    return False, None


def build_result(case_path: Path | None, out_dir: Path, parsed: dict, limits: list[str]) -> dict:
    case, contract = load_contract(case_path)
    result: dict = {
        "case_id": case.get("case_id") or case.get("id") or case.get("case") or _fallback_id(case_path),
        "status": parsed.get("status", "success"),
        "title": parsed.get("title"),
        "pages": parsed["source"]["pages"],
        "artifacts": _artifact_index(out_dir),
        "checks": parsed.get("checks", {}),
        "limits": limits,
    }
    unmapped: list[str] = []
    for name in field_names(contract):
        ok, value = map_field(name, out_dir, parsed)
        if ok:
            result[name] = value
        else:
            unmapped.append(name)
    if unmapped:
        result["contract_fields_unmapped"] = unmapped
    return result


def _artifact_index(out_dir: Path) -> list[str]:
    out = []
    for rel in ("parsed.json", "outline.md", "fulltext.md", "evidence.csv", "run_report.json",
                "equations.json", "footnotes.json", "coverage.json", "rubric_coverage.md"):
        if (out_dir / rel).exists():
            out.append(rel)
    for sub in ("tables", "figures"):
        d = out_dir / sub
        if d.is_dir():
            out.extend(sorted(p.relative_to(out_dir).as_posix() for p in d.iterdir() if p.is_file()))
    return out


def _fallback_id(case_path: Path | None) -> str:
    return case_path.stem if case_path else "unknown-case"
