"""Step 3: create V5 process actions from ERTC Technology#*.xml.

Testing helper: ``examples/create_actions.py`` does the same job with a
folder constant. Folders: ``examples/folders.py``. Same step:
``python -m mbolp v5-process``. Needs an open DELMIA CATProcess.
"""

from __future__ import annotations

import logging
import sys

from folders import LAYOUT, TECHNOLOGY_XML

from mbolp import create_process_actions
from pyertcactions import ExistingTaskAction

EXISTING_TASK = ExistingTaskAction.DELETE_TASK


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = create_process_actions(
            TECHNOLOGY_XML,
            existing_task=EXISTING_TASK,
            layout=LAYOUT,
        )
    except (FileNotFoundError, RuntimeError, TypeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(
        f"Created {result.tasks} task(s), {result.operations} operation(s), "
        f"{result.actions} action(s), {result.motions} motion(s)."
    )
    if result.errors:
        for error in result.errors:
            print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
