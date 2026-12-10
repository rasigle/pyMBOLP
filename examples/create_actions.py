"""Create V5 robot tasks from ERTC Technology#*.xml files.

1. Set ``TECHNOLOGY_FOLDER`` below to a folder of ``Technology#*.xml`` files.
2. Start DELMIA V5 with an open CATProcess that contains a robot.
3. Run this script and select the robot when prompted.

Each technology file becomes one RobotTask. Each ActionCommand becomes one
operation with a generic action (ActionVersion=1.0, PROC, OLPInfo,
ActionIcon). Motion
actions also get a RobotMotion that targets a catalog tag with PROC set to
the process code. Every motion uses tool and base number 1; LIN actions also
get MotionType LIN and an ``m/s`` motion profile. ``EXISTING_TASK`` chooses
keep, clear-operations, or delete-task when a RobotTask of that name is
already on the robot.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from pyertcactions import ExistingTaskAction, actions_for_technology_xmls

# Folder with ERTC Technology#*.xml files.
TECHNOLOGY_FOLDER = Path("xmls")

# When a RobotTask with the planned name already exists:
#   keep               reuse the task and its operations
#   clear-operations   remove every operation, then write the catalog
#   delete-task        delete the task, then recreate it
EXISTING_TASK = ExistingTaskAction.DELETE_TASK


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        result = actions_for_technology_xmls(TECHNOLOGY_FOLDER, existing_task=EXISTING_TASK)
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
