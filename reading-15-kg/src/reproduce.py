"""ARM manifest entrypoint: prepare, apply when work files exist, then finish.

Running it twice is safe: the second run re-validates the work files (if any) and rebuilds
the graph with the same node ids, because ids are recorded in registry.json.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cli import main as cli_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out = "/app/output"
    work = "/app/work"
    for i, a in enumerate(args):
        if a == "--out" and i + 1 < len(args):
            out = args[i + 1]
        if a == "--work" and i + 1 < len(args):
            work = args[i + 1]

    code = cli_main(["prepare"] + args)
    if code != 0:
        return code

    rows = list(Path(work).glob("entities*.jsonl")) + list(Path(work).glob("relations*.jsonl"))
    filled = [p for p in rows if _has_rows(p)]
    if not filled:
        print("prepared only: work sheets are empty, run the extraction step before finish")
        return 0

    code = cli_main(["apply"] + args)
    if code not in (0, 1):
        return code
    return cli_main(["finish"] + args)


def _has_rows(path: Path) -> bool:
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("//"):
                return True
    except OSError:
        return False
    return False


if __name__ == "__main__":
    raise SystemExit(main())
