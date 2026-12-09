"""Load an ERTC technology folder and write the matching V5 action catalog."""

from __future__ import annotations

import logging
from pathlib import Path

from pyv5robotlib import Robot, try_attach

from pyertcactions.apply import ApplyResult, V5ActionCatalogWriter
from pyertcactions.plan import PlannedTask, plan_from_directory, summarize
from pyertcactions.select import select_robot

logger = logging.getLogger(__name__)


def load_plan(folder: Path | str, *, recursive: bool = True) -> tuple[PlannedTask, ...]:
    """Load ``Technology#*.xml`` files from ``folder`` into a creation plan."""
    path = Path(folder)
    if not path.is_dir():
        raise FileNotFoundError(f"ERTC technology folder not found: {path}")
    tasks = plan_from_directory(path, recursive=recursive)
    logger.info(f"Loaded {len(tasks)} technology file(s) from {path}.")
    summary = summarize(tasks)
    if summary:
        logger.info("Plan:\n%s", summary)
    return tasks


def write_catalog(
    robot: Robot, tasks: tuple[PlannedTask, ...] | list[PlannedTask]
) -> ApplyResult:
    """Create the planned tasks, operations, and actions on ``robot``."""
    result = V5ActionCatalogWriter(robot).apply(tasks)
    logger.info(
        "Created %s task(s), %s operation(s), %s action(s), %s motion(s) on '%s'.",
        result.tasks,
        result.operations,
        result.actions,
        result.motions,
        robot.name,
    )
    if result.errors:
        for error in result.errors:
            logger.error(error)
    return result


def run_catalog(folder: Path | str, *, recursive: bool = True) -> ApplyResult:
    """Attach to V5, select a robot, and create the ERTC action catalog.

    ``folder`` is a directory of ERTC ``Technology#*.xml`` files.
    """
    tasks = load_plan(folder, recursive=recursive)
    if not tasks:
        raise RuntimeError(f"No ERTC technology files found in {folder}.")

    session = try_attach()
    if session is None:
        raise RuntimeError("Start DELMIA V5 with an open CATProcess first.")

    robot = select_robot(session)
    if robot is None:
        raise RuntimeError("No robot selected.")

    return write_catalog(robot, tasks)
