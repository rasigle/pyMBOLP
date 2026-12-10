"""Copy all MBOLP source files into ``work/06_Source``.

Includes MasterConfig.json, the versioned UserTech tree, SortedUserTechs,
and Technology XML. Folders: ``examples/folders.py``.
Same step: ``python -m mbolp source``.
"""

from __future__ import annotations

import logging
import sys

from folders import LAYOUT, SOURCE

from mbolp import assemble_source_folder


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = assemble_source_folder(output=SOURCE, layout=LAYOUT)
    except (FileNotFoundError, OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Copied {result.copied_files} source file(s) into {result.output}.")
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
