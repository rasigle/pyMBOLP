"""Optional: download created V5 process tasks as OLP XML.

Not part of the default pipeline. Folders: ``examples/local/folders.py``.
Same step: ``python -m mbolp v5-download-process``. Needs an open DELMIA
CATProcess with the process tasks already created. Each RobotTask is
written into its own subfolder under ``V5_PROCESS_ACTIONS``.
"""

from __future__ import annotations

import logging
import sys

from folders import LAYOUT, TECHNOLOGY_XML, V5_PROCESS_ACTIONS

from mbolp import download_process_actions


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = download_process_actions(
            TECHNOLOGY_XML,
            output=V5_PROCESS_ACTIONS,
            layout=LAYOUT,
        )
    except (FileNotFoundError, RuntimeError, TypeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Downloaded {len(result.files)} task(s) into {result.output}.")
    if result.errors:
        for error in result.errors:
            print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
