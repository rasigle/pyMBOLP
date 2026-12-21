"""Load an ERTC technology folder and write the matching V5 action catalog."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pymercedes.mb_olp import UserTechMaps
from pyv5robotlib import Robot, try_attach
from pyv5robotlib.robot._com import COM_ERRORS

from mbolp.actions.apply import (
    DEFAULT_BASE_NUMBER,
    DEFAULT_TOOL_NUMBER,
    ApplyResult,
    ExistingTaskAction,
    V5ActionCatalogWriter,
)
from mbolp.actions.plan import PlannedTask, summarize, tech_xmls_from_directory
from mbolp.actions.select import select_robot

logger = logging.getLogger(__name__)
_COM_ERRORS = COM_ERRORS


@dataclass
class DownloadResult:
    """Files written by downloading planned RobotTasks as OLP XML."""

    output: Path | None = None
    tasks: tuple[str, ...] = ()
    files: tuple[Path, ...] = ()
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def load_technology_files(
    folder: Path | str,
    *,
    recursive: bool = True,
    maps: UserTechMaps | None = None,
    task_name: str | None = None,
) -> tuple[PlannedTask, ...]:
    """Load ``Technology#*.xml`` files from ``folder`` into a creation plan."""
    path = Path(folder)
    if not path.is_dir():
        raise FileNotFoundError(f"ERTC technology folder not found: {path}")
    tasks = tech_xmls_from_directory(
        path, recursive=recursive, maps=maps, task_name=task_name
    )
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
    complete_program: bool = False,
    tool_number: int = DEFAULT_TOOL_NUMBER,
    base_number: int = DEFAULT_BASE_NUMBER,
) -> ApplyResult:
    """Create the planned tasks, operations, and actions on ``robot``."""
    result = V5ActionCatalogWriter(
        robot,
        session=session,
        existing_task=existing_task,
        complete_program=complete_program,
        tool_number=tool_number,
        base_number=base_number,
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
    complete_program: bool = False,
    tool_number: int = DEFAULT_TOOL_NUMBER,
    base_number: int = DEFAULT_BASE_NUMBER,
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

    return create_actions(
        robot,
        planned,
        session=session,
        existing_task=existing_task,
        complete_program=complete_program,
        tool_number=tool_number,
        base_number=base_number,
    )


def actions_for_technology_xmls(
    folder: Path | str,
    *,
    recursive: bool = True,
    existing_task: ExistingTaskAction | str = ExistingTaskAction.KEEP,
    maps: UserTechMaps | None = None,
    task_name: str | None = None,
    tool_number: int = DEFAULT_TOOL_NUMBER,
    base_number: int = DEFAULT_BASE_NUMBER,
) -> ApplyResult:
    """Attach to V5, select a robot, and create the ERTC action catalog.

    ``folder`` is a directory of ERTC ``Technology#*.xml`` files.
    ``existing_task`` is ``keep``, ``clear-operations``, or ``delete-task``.
    Motion operations use ``Tool[{tool_number}]`` and ``Base[{base_number}]``.
    """
    tasks = load_technology_files(
        folder, recursive=recursive, maps=maps, task_name=task_name
    )
    if not tasks:
        raise RuntimeError(f"No ERTC technology files found in {folder}.")
    return actions_for_planned_tasks(
        tasks,
        existing_task=existing_task,
        complete_program=True,
        tool_number=tool_number,
        base_number=base_number,
    )


def download_planned_tasks(
    tasks: Sequence[PlannedTask],
    output: Path | str,
    *,
    part_coordinates: bool = False,
) -> DownloadResult:
    """Attach to V5 and download each planned RobotTask into its own folder."""
    planned = tuple(tasks)
    dest = Path(output)
    dest.mkdir(parents=True, exist_ok=True)
    result = DownloadResult(output=dest)
    if not planned:
        return result

    session = try_attach()
    if session is None:
        raise RuntimeError("Start DELMIA V5 with an open CATProcess first.")

    robot = select_robot(session)
    if robot is None:
        raise RuntimeError("No robot selected.")

    names: list[str] = []
    files: list[Path] = []
    for task in planned:
        existing = robot.try_get_task(task.name)
        if existing is None:
            message = f"RobotTask '{task.name}' was not found on '{robot.name}'."
            logger.error(message)
            result.errors.append(message)
            continue
        folder = dest / task.name
        folder.mkdir(parents=True, exist_ok=True)
        xml_path = folder / f"{task.name}.xml"
        try:
            robot.download_task_as_xml(
                existing, xml_path, part_coordinates=part_coordinates
            )
        except _COM_ERRORS as exc:
            message = f"Download '{task.name}': {exc}"
            logger.exception(message)
            result.errors.append(message)
            continue
        names.append(task.name)
        files.append(xml_path)
        logger.info("Downloaded RobotTask '%s' to %s.", task.name, xml_path)
    result.tasks = tuple(names)
    result.files = tuple(files)
    logger.info(
        "Downloaded %s task(s) into %s.",
        len(result.files),
        dest,
    )
    return result
