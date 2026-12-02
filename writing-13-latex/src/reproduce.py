"""Entry point used by the platform: always runs `finish`, and always leaves a result.json behind."""
from __future__ import annotations

import sys

import cli


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        argv = ["finish"] + argv
    try:
        return cli.main(["finish"] + argv if argv[0] != "finish" else argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    except Exception as exc:  # keep the contract even when the chain breaks
        out = None
        for i, token in enumerate(argv):
            if token == "--out" and i + 1 < len(argv):
                out = argv[i + 1]
        if out:
            from pathlib import Path
            import json

            path = Path(out)
            path.mkdir(parents=True, exist_ok=True)
            (path / "result.json").write_text(
                json.dumps({"case_id": None, "status": "failed", "error": "crash",
                            "message": "%s: %s" % (type(exc).__name__, exc)},
                           ensure_ascii=False, indent=1), encoding="utf-8")
        print("latex-build: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
