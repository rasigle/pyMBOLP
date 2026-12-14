"""Optional: V5 actions for non-process KUKA UserTech XML.

Not part of the default pipeline. One RobotTask per UserTech XML that has
no ProcessCode in MasterConfig.json. Each teachable inline form becomes
one operation plus generic action. Needs an open DELMIA CATProcess.
Folders: ``examples/local/folders.py``. Same step: ``python -m mbolp v5-nonprocess``.
"""

from __future__ import annotations

import logging
import sys

from folders import CONFIG, LAYOUT, USERTECHS

from mbolp import create_nonprocess_actions
from mbolp.actions import ExistingTaskAction

EXISTING_TASK = ExistingTaskAction.DELETE_TASK


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = create_nonprocess_actions(
            USERTECHS,
            config=CONFIG,
            layout=LAYOUT,
            existing_task=EXISTING_TASK,
        )
    except (RuntimeError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(result.message)
    if result.apply is not None:
        for error in result.apply.errors:
            print(error, file=sys.stderr)
        return 2 if result.apply.errors else 0
    for path in result.xml_files:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
