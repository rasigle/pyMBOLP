"""Create V5 robot tasks, operations, and generic actions from a plan."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any

from pyv5robotlib import Robot, V5Tag
from pyv5robotlib.robot._com import COM_ERRORS
from pyv5robotlib.robot.generic_action import (
    ensure_generic_action as _ensure_generic_action,
)
from pyv5robotlib.robot.motion import (
    DEFAULT_BASE_NUMBER,
    DEFAULT_LIN_MOTION_PROFILE,
    DEFAULT_TOOL_NUMBER,
    LINEAR_MOVE,
    base_profile_candidates,
    ensure_robot_motion,
    pick_ms_motion_profile,
    pick_numbered_profile,
    tool_profile_candidates,
)
from pyv5robotlib.robot.parameters import set_string_parameter, set_tag_user_property
from pyv5robotlib.robot.tag import active_document, first_tag_on_robot
from pyv5robotlib.robot.tag_group import V5TagGroup
from pyv5robotlib.robot.task import (
    ExistingTaskAction,
    clear_operations,
    create_named_operation,
    set_via_mode,
)
from pyv5robotlib.utils.names import v5_name

from mbolp.actions.plan import PlannedAction, PlannedOperation, PlannedTask

logger = logging.getLogger(__name__)

DEFAULT_TAG_GROUP = "TechnologyTags"
DEFAULT_TAG = "Technology"
_COM_ERRORS = COM_ERRORS

__all__ = [
    "DEFAULT_LIN_MOTION_PROFILE",
    "DEFAULT_TAG",
    "DEFAULT_TAG_GROUP",
    "LINEAR_MOVE",
    "ApplyResult",
    "ExistingTaskAction",
    "V5ActionCatalogWriter",
    "base_profile_candidates",
    "create_named_operation",
    "ensure_generic_action",
    "ensure_robot_motion",
    "first_or_create_tag",
    "pick_ms_motion_profile",
    "pick_numbered_profile",
    "set_action_attributes",
    "set_string_parameter",
    "set_tag_proc",
    "tool_profile_candidates",
]


@dataclass
class ApplyResult:
    """Counts from applying a plan to a live robot."""

    tasks: int = 0
    operations: int = 0
    actions: int = 0
    motions: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


class V5ActionCatalogWriter:
    """Writes a planned ERTC action catalog onto a live ``Robot``."""

    def __init__(
        self,
        robot: Robot,
        *,
        motion_tag: V5Tag | None = None,
        session: Any | None = None,
        existing_task: ExistingTaskAction | str = ExistingTaskAction.KEEP,
        tool_number: int = DEFAULT_TOOL_NUMBER,
        base_number: int = DEFAULT_BASE_NUMBER,
    ) -> None:
        if robot is None:
            raise TypeError("robot must not be None")
        self.robot = robot
        self.motion_tag = motion_tag
        self.session = session
        self.existing_task = ExistingTaskAction.from_value(existing_task)
        self.tool_number = tool_number if tool_number >= 1 else DEFAULT_TOOL_NUMBER
        self.base_number = base_number if base_number >= 1 else DEFAULT_BASE_NUMBER

    def apply(self, tasks: Sequence[PlannedTask]) -> ApplyResult:
        """Create tasks, operations, and generic actions on ``self.robot``."""
        result = ApplyResult()
        if not tasks:
            return result

        # Bind RobotTaskFactory while display refresh is still on.
        # GetTechnologicalObject can fail after QuietRefresh turns it off.
        has_factory = getattr(self.robot, "has_robot_task_factory", True)
        if has_factory is False:
            message = (
                f"DELMIA could not create RobotTask on '{self.robot.name}': no factory."
            )
            logger.error(message)
            result.errors.append(message)
            return result

        tags_by_proc = self._motion_tags_by_proc(tasks)

        with _quiet_refresh(self.robot):
            for planned in tasks:
                tag = self.motion_tag
                if tag is None:
                    tag = tags_by_proc.get(planned.proc)
                try:
                    self._apply_task(planned, tag, result)
                except _COM_ERRORS as exc:
                    message = f"Task '{planned.name}': {exc}"
                    logger.exception(message)
                    result.errors.append(message)
        return result

    def _motion_tags_by_proc(self, tasks: Sequence[PlannedTask]) -> dict[str, V5Tag]:
        tags: dict[str, V5Tag] = {}
        if self.motion_tag is not None:
            return tags

        group = None
        document = None
        for planned in tasks:
            if planned.proc in tags:
                continue
            if not any(op.needs_robot_motion for op in planned.operations):
                continue
            if group is None:
                group = _catalog_tag_group(self.robot, session=self.session)
                document = active_document(self.robot, self.session)
            tag = _tag_in_catalog_group(group, planned.proc, document=document)
            tags[planned.proc] = tag
            logger.info(
                "Using tag '%s' (PROC=%s) in group '%s' for motion operations.",
                tag.name,
                planned.proc,
                group.name,
            )
        return tags

    def _apply_task(
        self,
        planned: PlannedTask,
        tag: V5Tag | None,
        result: ApplyResult,
    ) -> None:
        task = self._prepare_task(planned)
        result.tasks += 1
        for operation in planned.operations:
            try:
                self._apply_operation(task, operation, tag)
                result.operations += 1
                result.actions += 1
                if operation.needs_robot_motion:
                    result.motions += 1
            except _COM_ERRORS as exc:
                message = (
                    f"Operation '{operation.name}' on task '{planned.name}': {exc}"
                )
                logger.exception(message)
                result.errors.append(message)

    def _prepare_task(self, planned: PlannedTask) -> Any:
        name = planned.name
        if self.existing_task is ExistingTaskAction.DELETE_TASK:
            self._delete_existing_task(name)
        task = self.robot.ensure_robot_task(name)
        if self.existing_task is ExistingTaskAction.CLEAR_OPERATIONS:
            logger.info("Clearing operations on RobotTask '%s'.", name)
            clear_operations(task)
        return task

    def _delete_existing_task(self, name: str) -> None:
        getter = getattr(self.robot, "try_get_task", None)
        existing = None
        if callable(getter):
            try:
                existing = getter(name)
            except _COM_ERRORS:
                existing = None
            if existing is None:
                return
        deleter = getattr(self.robot, "delete_robot_task", None)
        if not callable(deleter):
            return
        deleter(name)
        logger.info(
            "Deleted existing RobotTask '%s' on '%s'.",
            name,
            self.robot.name,
        )

    def _apply_operation(
        self,
        task: Any,
        planned: PlannedOperation,
        tag: V5Tag | None,
    ) -> None:
        operation = create_named_operation(task, planned.name)
        set_via_mode(operation, 0)
        reference: Any = None
        if planned.needs_robot_motion:
            if tag is None:
                raise RuntimeError(
                    f"Motion operation '{planned.name}' needs a tag "
                    f"(robot '{self.robot.name}')."
                )
            reference = ensure_robot_motion(
                operation,
                tag,
                robot=self.robot,
                lin=planned.is_lin_motion,
                tool_number=self.tool_number,
                base_number=self.base_number,
            )
        action = ensure_generic_action(operation, planned.action, reference)
        set_action_attributes(action, planned.action)


def first_or_create_tag(
    robot: Robot,
    *,
    session: Any | None = None,
    proc: str | None = None,
) -> V5Tag:
    """Return a motion-target tag, creating one in the document TagList if needed.

    With ``proc``, a catalog tag named after that process is created or reused
    in ``DEFAULT_TAG_GROUP`` and ``PROC`` is written on its
    ``UserRefProperties``. Every process shares that one TagList group.
    Without ``proc``, an existing robot tag is reused, or a placeholder is
    created in the same group.
    """
    process = (proc or "").strip()
    if process:
        return _catalog_tag_for_proc(robot, process, session=session)

    tag = first_tag_on_robot(robot)
    if tag is not None:
        return tag
    return _catalog_tag_for_proc(robot, None, session=session)


def _catalog_tag_for_proc(
    robot: Robot,
    proc: str | None,
    *,
    session: Any | None = None,
) -> V5Tag:
    group = _catalog_tag_group(robot, session=session)
    return _tag_in_catalog_group(group, proc, document=active_document(robot, session))


def _catalog_tag_group(robot: Robot, *, session: Any | None = None) -> V5TagGroup:
    document = active_document(robot, session)
    if document is None:
        raise RuntimeError(
            f"No tag found for motion operations on '{robot.name}'. "
            "Open a CATProcess so a tag group can be created in the document "
            "TagList."
        )
    return V5TagGroup.ensure_in_document(document, DEFAULT_TAG_GROUP)


def _tag_in_catalog_group(
    group: V5TagGroup,
    proc: str | None,
    *,
    document: Any | None = None,
) -> V5Tag:
    tag_name = v5_name(proc, fallback=DEFAULT_TAG) if proc else DEFAULT_TAG
    # Remove '212-A', as '-' is not allowed on KUKA controls
    tag_name = tag_name.replace("-", "")
    tag = group.ensure_tag(tag_name)
    if proc:
        set_tag_proc(tag, proc, document=document)
    return tag


def ensure_generic_action(
    operation: Any,
    planned: PlannedAction,
    reference: Any,
) -> Any:
    """Create or reuse the generic action named ``planned.name``."""
    return _ensure_generic_action(
        operation,
        planned.name,
        planned.action_type,
        reference=reference,
        before_reference=planned.before_reference,
    )


def set_action_attributes(action: Any, planned: PlannedAction) -> None:
    """Write ``ActionVersion``, ``PROC``, ``OLPInfo``, and ``ActionIcon``."""
    parameters = _action_parameters(action)
    set_string_parameter(parameters, "ActionVersion", planned.action_version)
    set_string_parameter(parameters, "PROC", planned.proc)
    set_string_parameter(parameters, "OLPInfo", planned.olp_info)
    if planned.action_icon:
        set_string_parameter(parameters, "ActionIcon", planned.action_icon)


def set_tag_proc(tag: Any, proc: str, *, document: Any | None = None) -> None:
    """Write ``PROC`` on the tag's ``UserRefProperties``."""
    set_tag_user_property(tag, "PROC", proc, document=document)


def _action_parameters(action: Any) -> Any:
    parameters = getattr(action, "parameters", None)
    if parameters is not None:
        return parameters
    from pyv5robotlib.utils.com_out import raw_com

    return raw_com(action).Parameters


def _quiet_refresh(robot: Robot):
    begin = getattr(robot.product, "begin_quiet_refresh", None)
    if callable(begin):
        return begin()
    return nullcontext()
