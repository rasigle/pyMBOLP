"""Steps 3 and 4: write V5 actions from ERTC process XML or non-process UserTech."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from mbolp.actions import (
    ApplyResult,
    ExistingTaskAction,
    PlannedTask,
    actions_for_planned_tasks,
    actions_for_technology_xmls,
    plan_usertech_xml,
)
from mbolp.config import (
    classify_usertech_bucket,
    iter_nonprocess_xmls,
    load_master_config,
    load_sort_rules,
)
from mbolp.paths import Layout, default_layout

logger = logging.getLogger(__name__)


@dataclass
class NonProcessResult:
    """Non-process UserTech XML planned (and optionally written) as V5 tasks."""

    xml_files: tuple[Path, ...] = ()
    tasks: tuple[PlannedTask, ...] = ()
    apply: ApplyResult | None = None
    implemented: bool = True
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.apply is None or self.apply.ok


NonProcessPlan = NonProcessResult


def create_process_actions(
    folder: Path | str | None = None,
    *,
    existing_task: ExistingTaskAction | str = ExistingTaskAction.KEEP,
    recursive: bool = True,
    layout: Layout | None = None,
) -> ApplyResult:
    """Optional: create V5 tasks from ERTC ``Technology#*.xml`` files."""
    workspace = layout or default_layout()
    source = Path(folder) if folder is not None else workspace.ertc
    logger.info("Creating V5 process actions from %s.", source)
    return actions_for_technology_xmls(
        source,
        recursive=recursive,
        existing_task=existing_task,
    )


def plan_nonprocess_actions(
    usertechs: Path | str | None = None,
    *,
    config: Path | str | None = None,
    layout: Layout | None = None,
    include_unmapped: bool = True,
) -> NonProcessResult:
    """Optional: plan one V5 task per non-process UserTech XML (COM-free)."""
    workspace = layout or default_layout()
    source = Path(usertechs) if usertechs is not None else workspace.usertechs
    mapping = Path(config) if config is not None else workspace.config
    maps = load_master_config(mapping)
    rules = load_sort_rules(mapping)
    xml_files: list[Path] = []
    tasks: list[PlannedTask] = []
    for path in iter_nonprocess_xmls(
        source, maps, include_unmapped=include_unmapped, rules=rules
    ):
        if classify_usertech_bucket(path.parent.name, maps, rules) == "NoDelivery":
            continue
        xml_files.append(path)
        planned = plan_usertech_xml(path)
        if planned is not None:
            tasks.append(planned)
    message = (
        f"{len(tasks)} non-process UserTech task(s) from {len(xml_files)} "
        f"XML file(s) under {source}."
    )
    logger.info(message)
    for task in tasks:
        src = task.source_path if task.source_path is not None else ""
        logger.info(
            "Non-process: task %s PROC=%s ops=%s %s",
            task.name,
            task.proc,
            len(task.operations),
            src,
        )
    return NonProcessResult(
        xml_files=tuple(xml_files),
        tasks=tuple(tasks),
        implemented=True,
        message=message,
    )


def create_nonprocess_actions(
    usertechs: Path | str | None = None,
    *,
    config: Path | str | None = None,
    layout: Layout | None = None,
    include_unmapped: bool = True,
    existing_task: ExistingTaskAction | str = ExistingTaskAction.KEEP,
) -> NonProcessResult:
    """Optional: create one V5 RobotTask per non-process UserTech XML.

    Each teachable inline form (``InlineForm`` or ``MotionInlineForm``)
    becomes one operation plus generic action. Packages classified as
    ``NoDelivery`` and XML files without teachable forms are skipped.
    An empty plan does not attach to DELMIA.
    """
    result = plan_nonprocess_actions(
        usertechs,
        config=config,
        layout=layout,
        include_unmapped=include_unmapped,
    )
    if not result.tasks:
        result.message = f"{result.message} No teachable inline forms to write to V5."
        logger.info(result.message)
        return result
    apply = actions_for_planned_tasks(result.tasks, existing_task=existing_task)
    result.apply = apply
    result.message = (
        f"Created {apply.tasks} task(s), {apply.operations} operation(s), "
        f"{apply.actions} action(s), {apply.motions} motion(s) from "
        f"{len(result.tasks)} non-process UserTech XML file(s)."
    )
    logger.info(result.message)
    return result
