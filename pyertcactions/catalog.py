"""Load an ERTC technology folder and write the matching V5 action catalog."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pyv5robotlib import Robot, try_attach

from pyertcactions.apply import (
    ApplyResult,
    ExistingTaskAction,
    V5ActionCatalogWriter,
)
from pyertcactions.plan import PlannedTask, summarize, tech_xmls_from_directory
from pyertcactions.select import select_robot

logger = logging.getLogger(__name__)


def load_technology_files(
    folder: Path | str, *, recursive: bool = True
) -> tuple[PlannedTask, ...]:
    """Load ``Technology#*.xml`` files from ``folder`` into a creation plan."""
    path = Path(folder)
    if not path.is_dir():
        raise FileNotFoundError(f"ERTC technology folder not found: {path}")
    tasks = tech_xmls_from_directory(path, recursive=recursive)
    logger.info(f"Loaded {len(tasks)} technology file(s) from {path}.")
    summary = summarize(tasks)
    if summary:
        logger.info("Technology XMLs overview:\n%s", summary)
    return tasks


def create_actions(
    robot: Robot,
    tasks: tuple[PlannedTask, ...] | list[PlannedTask],
    *,
    session: Any | None = None,
    existing_task: ExistingTaskAction | str = ExistingTaskAction.KEEP,
) -> ApplyResult:
    """Create the planned tasks, operations, and actions on ``robot``."""
    result = V5ActionCatalogWriter(
        robot, session=session, existing_task=existing_task
    ).apply(tasks)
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


def actions_for_planned_tasks(
    tasks: tuple[PlannedTask, ...] | list[PlannedTask],
    *,
    existing_task: ExistingTaskAction | str = ExistingTaskAction.KEEP,
) -> ApplyResult:
    """Attach to V5, select a robot, and create the planned action catalog."""
    planned = tuple(tasks)
    if not planned:
        raise RuntimeError("No planned V5 tasks to create.")

    session = try_attach()
    if session is None:
        raise RuntimeError("Start DELMIA V5 with an open CATProcess first.")

    robot = select_robot(session)
    if robot is None:
        raise RuntimeError("No robot selected.")

    return create_actions(robot, planned, session=session, existing_task=existing_task)


def actions_for_technology_xmls(
    folder: Path | str,
    *,
    recursive: bool = True,
    existing_task: ExistingTaskAction | str = ExistingTaskAction.KEEP,
) -> ApplyResult:
    """Attach to V5, select a robot, and create the ERTC action catalog.

    ``folder`` is a directory of ERTC ``Technology#*.xml`` files.
    ``existing_task`` is ``keep``, ``clear-operations``, or ``delete-task``.
    """
    tasks = load_technology_files(folder, recursive=recursive)
    if not tasks:
        raise RuntimeError(f"No ERTC technology files found in {folder}.")
    return actions_for_planned_tasks(tasks, existing_task=existing_task)
