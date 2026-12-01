"""ARM manifest entrypoint: prepare on first run, finish on later runs."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cli import main as cli_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out = "/app/output"
    for i, a in enumerate(args):
        if a == "--out" and i + 1 < len(args):
            out = args[i + 1]
    phase = "finish" if (Path(out) / "claims.json").exists() else "prepare"
    return cli_main([phase] + args)


if __name__ == "__main__":
    raise SystemExit(main())
