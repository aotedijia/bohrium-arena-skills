"""Single entry point used by the platform: one command produces every deliverable.

    python src/reproduce.py --case /input/case.json --out /app/output

This is equivalent to `cli.py finish`. The pipeline is deterministic: parsing, deduplication,
renumbering, formatting and checking all run from the case alone, so the same input gives the same
output on any machine. `prepare` remains available through cli.py for the interactive path where a
human reviews duplicate clusters before the manuscript is rewritten.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cli  # noqa: E402


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not any(a.startswith("--case") for a in argv):
        argv += ["--case", os.environ.get("CASE_PATH", "/input/case.json")]
    if not any(a.startswith("--out") for a in argv):
        argv += ["--out", os.environ.get("OUTPUT_DIR", "/app/output")]
    return cli.main(["finish"] + argv)


if __name__ == "__main__":
    sys.exit(main())
