"""Packaging entry point.

    python src/reproduce.py                     # prepare analysis for /input/case.json
    python src/reproduce.py --edits /app/work/edits.jsonl --out /app/output

If an edits file exists, the full pipeline runs (apply → verify → deliverables) and the exit code
is the verification result. Otherwise only the analysis work sheet is produced, so a half-finished
run still leaves honest, inspectable artifacts instead of an empty directory.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cli  # noqa: E402


def _default_case():
    for candidate in ("/input/case.json", "case.json", "examples/abstract/case.json"):
        if Path(candidate).exists():
            return candidate
    return "/input/case.json"


def _default_out():
    if os.environ.get("OUTPUT_DIR"):
        return os.environ["OUTPUT_DIR"]
    return "/app/output" if Path("/app").parent.exists() else "out"


def _default_edits():
    for candidate in ("/app/work/edits.jsonl", "edits.jsonl"):
        if Path(candidate).is_file():
            return candidate
    return None


def main():
    parser = argparse.ArgumentParser(description="Run the polish pipeline end to end")
    parser.add_argument("--case", default=_default_case())
    parser.add_argument("--task", default=None)
    parser.add_argument("--edits", default=None)
    parser.add_argument("--revised", default=None)
    parser.add_argument("--out", default=_default_out())
    args = parser.parse_args()

    edits = args.edits if args.edits is not None else _default_edits()
    argv = ["report" if (edits or args.revised) else "prepare",
            "--case", args.case, "--out", args.out]
    if args.task:
        argv += ["--task", args.task]
    if args.revised:
        argv += ["--revised", args.revised]
    elif edits:
        argv += ["--edits", edits]
    return cli.main(argv)


if __name__ == "__main__":
    sys.exit(main())
