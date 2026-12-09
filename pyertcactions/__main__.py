"""CLI: ``python -m pyertcactions --folder PATH``."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from pyertcactions.catalog import run_catalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Create V5 robot tasks and generic actions from ERTC Technology#*.xml files. "
            "Start DELMIA with an open CATProcess, then select a robot when prompted."
        )
    )
    parser.add_argument(
        "--folder",
        type=Path,
        required=True,
        help="Folder containing ERTC Technology#*.xml files.",
    )
    parser.add_argument(
        "--non-recursive",
        action="store_true",
        help="Do not scan subfolders for Technology#*.xml files.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        result = run_catalog(args.folder, recursive=not args.non_recursive)
    except (FileNotFoundError, RuntimeError, TypeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    if result.errors:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
