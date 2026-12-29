"""Sandbox entrypoint: copy PREDICTED.json to /output/PREDICTED.json."""
import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    src = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot")) / "PREDICTED.json"
    if not src.exists():
        src = Path(__file__).resolve().parent / "PREDICTED.json"
    dst = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")) / "PREDICTED.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(src, dst)
    except OSError as exc:
        print(f"PREDICTED.json copy failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
