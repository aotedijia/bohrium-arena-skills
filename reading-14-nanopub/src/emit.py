"""Assemble result.json: map artifacts onto the case's output_contract."""
from __future__ import annotations

import json
from pathlib import Path

CONTRACT_KEYS = ("output_contract", "outputs_contract", "outputs", "required_outputs", "expected_outputs")

RULES: list[tuple[tuple[str, ...], str]] = [
    (("trig", "nanopub", "rdf", "serialize", "序列化"), "nanopubs.trig"),
    (("claim", "assertion", "断言"), "claims.json"),
    (("valid", "check", "qa", "verify", "核验", "检查"), "validation.json"),
    (("evidence", "provenance", "locator", "evidence_table", "证据", "来源"), "claims.csv"),
    (("paper", "source", "metadata", "meta"), "claims.json"),
    (("uncertain", "limit", "caveat", "不确定", "局限"), "uncertainties.json"),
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
