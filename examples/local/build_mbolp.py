"""Build script: run the pipeline from ``config/MasterConfig.json``.

The KOP input and assembled package come from MasterConfig ``InputData``.
Work folders, conversion knobs, and steps come from ``Settings``
(``KopExtraction``, ``TechnologyConversion``, ``DefaultFolders``,
``Build``, ``V5Actions``, ``Documentation``).
V5 steps need an open DELMIA session; set ``Settings.Build.V5Process`` /
``V5Nonprocess`` / ``V5DownloadProcess`` or pass ``--v5``. Same run:
``python -m mbolp build``.
"""

from __future__ import annotations

import logging
import sys

from folders import LAYOUT

from mbolp import build


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = build(layout=LAYOUT)
    except (RuntimeError, TypeError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print("Ran: " + ", ".join(result.steps))
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
