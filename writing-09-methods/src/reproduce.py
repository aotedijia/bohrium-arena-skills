"""Platform entry point: finish the section and always leave a result.json behind."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cli
import io_case


def _failed(out_dir, case_id, code, message, detail=None):
    p = Path(out_dir)
    p.mkdir(parents=True, exist_ok=True)
    payload = {"case_id": case_id, "status": "failed",
               "error": {"code": code, "message": message, "detail": detail or {}},
               "contract_fields": {}, "contract_fields_unmapped": [],
               "limits": ["输入不可用，未生成章节。"]}
    with (p / "result.json").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=1) + "\n")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    case_path, out_dir, case_id = "", "", ""
    for i, item in enumerate(argv):
        if item == "--case" and i + 1 < len(argv):
            case_path = argv[i + 1]
        if item == "--out" and i + 1 < len(argv):
            out_dir = argv[i + 1]
    try:
        if case_path:
            case = io_case.load(case_path)
            case_id = case["case_id"]
    except io_case.CaseError:
        case_id = ""
    try:
        code = cli.main(["finish"] + [a for a in argv if a not in ("prepare", "finish", "check")])
    except io_case.CaseError as exc:
        _failed(out_dir or "output", case_id, exc.code, str(exc), exc.detail)
        return 3
    except Exception as exc:  # keep the contract even when a parser surprises us
        _failed(out_dir or "output", case_id, "internal_error", str(exc))
        return 3
    if code == 3 and out_dir:
        target = Path(out_dir) / "result.json"
        if not target.exists():
            _failed(out_dir, case_id, "case_error", "输入不可用")
    return code


if __name__ == "__main__":
    sys.exit(main())
