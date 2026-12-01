"""Entrypoint used by the ARM manifest: one PDF in, one note bundle out.

Thin wrapper over ``cli.main`` so the manifest's ``entrypoint`` names a file that
exists and does exactly what SKILL.md describes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cli import main as cli_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PDF -> 结构化笔记 + 锚点 + result.json")
    ap.add_argument("pdf", nargs="?", default=None, help="输入 PDF；省略时从 --case 或 --input 推断")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)

    if args.pdf:
        return cli_main(["--pdf", args.pdf, "--case", args.case, "--work", args.work, "--out", args.out])
    return cli_main(["--case", args.case, "--input", args.input, "--work", args.work, "--out", args.out])


if __name__ == "__main__":
    raise SystemExit(main())
