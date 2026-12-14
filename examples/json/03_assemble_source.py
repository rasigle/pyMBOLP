"""Step 3: assemble the MBOLP package using ``config/MasterConfig.json``.

Writes ``xml/`` and ``Config-Files/`` under ``InputData.MBOLPTargetPath``.
Same step: ``python -m mbolp source``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mbolp import assemble_source_folder
from mbolp.paths import Layout

MASTER_CONFIG = Path(__file__).resolve().parents[2] / "config" / "MasterConfig.json"


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = assemble_source_folder(layout=Layout.from_root(config=MASTER_CONFIG))
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Copied {result.copied_files} source file(s) into {result.output}.")
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
