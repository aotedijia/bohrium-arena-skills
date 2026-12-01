"""Entrypoint used by the ARM manifest: one PDF in, one bundle out.

Thin wrapper over ``cli.main`` so the manifest's ``entrypoint`` names a file that
actually exists and does the work the SKILL.md describes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cli import main as cli_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PDF -> structured parse + evidence + result.json")
    ap.add_argument("pdf", nargs="?", default=None, help="输入 PDF；省略时从 --case 或 --input 推断")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)

    forwarded = ["--case", args.case, "--input", args.input, "--work", args.work, "--out", args.out]
    if args.pdf:
        # A bare PDF on the command line: parse it directly, then emit result.json.
        from emit import build_result
        from parse_document import parse

        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        parsed = parse(Path(args.pdf), out_dir)
        limits = [f"字符覆盖 {parsed['checks']['coverage']:.2%}"]
        import json

        result = build_result(Path(args.case) if Path(args.case).exists() else None, out_dir, parsed, limits)
        (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"ok pages={parsed['source']['pages']} -> {out_dir / 'result.json'}")
        return 0
    return cli_main(forwarded)


if __name__ == "__main__":
    raise SystemExit(main())
