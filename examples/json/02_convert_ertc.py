"""Step 2: create ERTC Technology#*.xml using ``config/MasterConfig.json``.

Reads ``Settings.DefaultFolders`` and ``Settings.TechnologyConversion``.
Same step: ``python -m mbolp convert``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mbolp import convert_usertech_to_ertc
from mbolp.paths import Layout

MASTER_CONFIG = Path(__file__).resolve().parents[2] / "config" / "MasterConfig.json"


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = convert_usertech_to_ertc(layout=Layout.from_root(config=MASTER_CONFIG))
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(result)
    if result.failures:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
