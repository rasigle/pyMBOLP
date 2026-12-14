"""Step 3: assemble the MBOLP package into ``InputData.MBOLPTargetPath``.

Copies MasterConfig.json, sorted KUKA XML into ``xml/``, and Technology
XML into ``Config-Files/``. Folders: ``examples/local/folders.py``.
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
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Copied {result.copied_files} source file(s) into {result.output}.")
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
