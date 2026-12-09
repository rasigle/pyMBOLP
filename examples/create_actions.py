"""Create V5 robot tasks from ERTC Technology#*.xml files.

1. Set ``TECHNOLOGY_FOLDER`` below to a folder of ``Technology#*.xml`` files.
2. Start DELMIA V5 with an open CATProcess that contains a robot.
3. Run this script and select the robot when prompted.

Each technology file becomes one RobotTask. Each ActionCommand becomes one
operation with a generic action (ActionVersion=1.0, PROC, OLPInfo). Motion
actions also get a RobotMotion that targets an arbitrary tag on the robot.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from pyertcactions import run_catalog

# Folder with ERTC Technology#*.xml files.
TECHNOLOGY_FOLDER = Path(r"D:\Work\10_Dev\pyMercedes\examples\mb_olp\ertc_xml")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        result = run_catalog(TECHNOLOGY_FOLDER)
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
