"""Assemble ``result.json``: map our artifacts onto the case's output_contract.

Field names differ per case, so matching is by keyword, and anything that cannot
be resolved is listed in ``contract_fields_unmapped`` instead of being filled
with a placeholder.
"""
from __future__ import annotations

import json
from pathlib import Path

CONTRACT_KEYS = ("output_contract", "outputs_contract", "outputs", "required_outputs", "expected_outputs")

RULES: list[tuple[tuple[str, ...], str]] = [
    (("segment", "unit", "chunk"), "segments.json"),
    (("gloss", "term", "术语"), "glossary_locked.csv"),
    (("bilingual", "对照", "align"), "bilingual.md"),
    (("translation", "translate", "zh", "译文", "target"), "translation.md"),
    (("check", "qa", "verify", "report", "核验"), "checks.json"),
    (("outline", "section", "章节", "目录"), "outline.md"),
    (("uncertain", "limit", "caveat", "不确定", "局限", "边界"), "uncertainties.json"),
    (("evidence", "provenance", "locator", "source", "来源", "证据"), "segments.json"),
]


def load_contract(case_path: Path | None) -> tuple[dict, dict]:
    if case_path is None or not case_path.exists():
        return {}, {}
    try:
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return {}, {}
    contract: dict = {}
    for key in CONTRACT_KEYS:
        val = case.get(key)
        if isinstance(val, dict):
            contract = val
            break
        if isinstance(val, list):
            contract = {str(v): "any" for v in val}
            break
    return case, contract


def map_field(name: str, out_dir: Path) -> tuple[bool, object]:
    low = name.lower()
    for keys, target in RULES:
        if not any(k in low for k in keys):
            continue
        path = out_dir / target
        if path.is_file():
            return True, target
    return False, None
