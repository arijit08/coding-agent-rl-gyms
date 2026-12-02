import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from .planner import plan


def main():
    parser = argparse.ArgumentParser(description="Plan an incremental build")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("targets", nargs="*")
    args = parser.parse_args()
    nodes = json.loads(args.manifest.read_text(encoding="utf-8"))
    cache = json.loads(args.cache.read_text(encoding="utf-8"))
    try:
        result = plan(nodes, args.targets, cache)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    payload = json.dumps(result, sort_keys=True, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(dir=args.output.parent, delete=False) as temp:
        temporary_path = Path(temp.name)
    try:
        temporary_path.write_text(payload, encoding="utf-8")
        os.replace(temporary_path, args.output)
    finally:
        temporary_path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
