"""Create V5 robot tasks, operations, and generic actions from a plan."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any

from pyv5.interfaces.dmaps.activity import Activity
from pyv5.interfaces.dnb_igp_setup.generic_action import GenericAction
from pyv5.interfaces.dnb_igp_setup.generic_action_factory import GenericActionFactory
from pyv5.interfaces.dnb_igp_setup.operation import Operation as ComOperation
from pyv5.interfaces.dnb_igp_setup.robot_motion import RobotMotion as ComRobotMotion
from pyv5robotlib import Robot, V5RobotTask, V5Tag
from pyv5robotlib.utils.com_out import call_out_dispatch, call_out_safe_array, raw_com
from pywintypes import com_error

from pyertcactions.plan import PlannedAction, PlannedOperation, PlannedTask

logger = logging.getLogger(__name__)

DEFAULT_TAG_GROUP = "ErtcCatalog"
DEFAULT_TAG = "ErtcCatalogTag"

_COM_ERRORS = (AttributeError, TypeError, RuntimeError, com_error)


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

    def __init__(self, robot: Robot, *, motion_tag: V5Tag | None = None) -> None:
        if robot is None:
            raise TypeError("robot must not be None")
        self.robot = robot
        self.motion_tag = motion_tag

    def apply(self, tasks: Sequence[PlannedTask]) -> ApplyResult:
        """Create tasks, operations, and generic actions on ``self.robot``."""
        result = ApplyResult()
        if not tasks:
            return result

        tag = self.motion_tag
        if tag is None and any(
            op.needs_robot_motion for task in tasks for op in task.operations
        ):
            tag = first_or_create_tag(self.robot)
            logger.info(f"Using tag '{tag.name}' for motion operations.")

        with _quiet_refresh(self.robot):
            for planned in tasks:
                try:
                    self._apply_task(planned, tag, result)
                except _COM_ERRORS as exc:
                    message = f"Task '{planned.name}': {exc}"
                    logger.exception(message)
                    result.errors.append(message)
        return result

    def _apply_task(
        self,
        planned: PlannedTask,
        tag: V5Tag | None,
        result: ApplyResult,
    ) -> None:
        task = self.robot.ensure_robot_task(planned.name)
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

    def _apply_operation(
        self,
        task: V5RobotTask,
        planned: PlannedOperation,
        tag: V5Tag | None,
    ) -> None:
        operation = create_named_operation(task, planned.name)
        _set_via_mode(operation, 0)
        reference: Any = operation
        if planned.needs_robot_motion:
            if tag is None:
                raise RuntimeError(
                    f"Motion operation '{planned.name}' needs a tag on robot "
                    f"'{self.robot.name}'."
                )
            reference = ensure_robot_motion(operation, tag)
        action = ensure_generic_action(operation, planned.action, reference)
        set_action_attributes(action, planned.action)


def first_or_create_tag(robot: Robot) -> V5Tag:
    """Return any existing tag on ``robot``, or create a catalog placeholder."""
    for group in robot.get_tag_groups():
        tags = group.get_tags()
        if tags:
            return tags[0]
    group = robot.ensure_tag_group(DEFAULT_TAG_GROUP)
    return group.ensure_tag(DEFAULT_TAG)


def create_named_operation(task: V5RobotTask, name: str) -> ComOperation:
    """Create or reuse a named operation on ``task``."""
    existing = _find_named_operation(task, name)
    if existing is not None:
        logger.info(f"Reusing operation '{name}' on RobotTask '{task.name}'.")
        return existing

    operations = _list_operations(task)
    last = operations[-1] if operations else None
    created = None
    create_error: BaseException | None = None
    try:
        last_com = raw_com(last) if last is not None else None
        created = call_out_dispatch(task.com_task, "CreateOperation", None, last_com)
    except com_error as exc:
        create_error = exc
        created = None

    if created is None and last is not None:
        try:
            created = call_out_dispatch(task.com_task, "CreateAfterOperation", last)
        except com_error as exc:
            if create_error is None:
                create_error = exc
            created = None

    if created is None:
        created = _try_create_child_operation(task)

    if created is None:
        detail = (
            "no operation was returned." if create_error is None else str(create_error)
        )
        raise RuntimeError(
            f"DELMIA could not create operation '{name}' on RobotTask "
            f"'{task.name}': {detail}"
        )

    operation = ComOperation(created)
    _try_set_name(operation, name)
    logger.info(f"Created operation '{name}' on RobotTask '{task.name}'.")
    return operation


def ensure_robot_motion(operation: Any, tag: V5Tag) -> ComRobotMotion:
    """Get or create a RobotMotion on ``operation`` and target ``tag``."""
    motion_com = None
    try:
        motion_com = call_out_dispatch(operation, "GetRobotMotion")
    except _COM_ERRORS:
        motion_com = None

    if motion_com is None:
        try:
            motion_com = call_out_dispatch(operation, "CreateRobotMotion", None, True)
        except com_error as exc:
            raise RuntimeError(
                f"DELMIA could not create a robot motion on operation "
                f"'{_safe_name(operation)}': {exc}"
            ) from exc

    if motion_com is None:
        raise RuntimeError(
            f"DELMIA returned no robot motion on operation '{_safe_name(operation)}'."
        )

    motion = ComRobotMotion(motion_com)
    _set_tag_target(motion, tag)
    logger.info(f"RobotMotion on '{_safe_name(operation)}' targets tag '{tag.name}'.")
    return motion


def ensure_generic_action(
    operation: Any,
    planned: PlannedAction,
    reference: Any,
) -> GenericAction:
    """Create or reuse the generic action named ``planned.name``."""
    existing = _find_named_action(operation, planned.name)
    if existing is not None:
        logger.info(
            f"Reusing action '{planned.name}' on operation '{_safe_name(operation)}'."
        )
        return existing

    factory = _generic_action_factory(operation)
    before = planned.before_reference
    ref = reference if reference is not None else operation
    try:
        action = _create_generic_action(factory, planned.action_type, before, ref)
    except _COM_ERRORS as exc:
        raise RuntimeError(
            f"DELMIA could not create generic action '{planned.name}' "
            f"({planned.action_type}) on operation '{_safe_name(operation)}': {exc}"
        ) from exc

    _try_set_name(action, planned.name)
    logger.info(
        f"Created generic action '{planned.name}' ({planned.action_type}) "
        f"on operation '{_safe_name(operation)}'."
    )
    return action


def set_action_attributes(action: Any, planned: PlannedAction) -> None:
    """Write ``ActionVersion``, ``PROC``, and ``OLPInfo`` on the generic action."""
    parameters = _action_parameters(action)
    set_string_parameter(parameters, "ActionVersion", planned.action_version)
    set_string_parameter(parameters, "PROC", planned.proc)
    set_string_parameter(parameters, "OLPInfo", planned.olp_info)


def set_string_parameter(parameters: Any, name: str, value: str) -> None:
    """Create or update a string knowledge parameter."""
    existing = _try_get_parameter(parameters, name)
    if existing is not None:
        _write_parameter_value(existing, value)
        return
    create_string = getattr(parameters, "create_string", None)
    if callable(create_string):
        create_string(name, value)
        return
    com = raw_com(parameters)
    creator = getattr(com, "CreateString", None)
    if callable(creator):
        creator(name, value)
        return
    raise RuntimeError(f"Could not create string parameter '{name}'.")


def _quiet_refresh(robot: Robot):
    begin = getattr(robot.product, "begin_quiet_refresh", None)
    if callable(begin):
        return begin()
    return nullcontext()


def _list_operations(task: V5RobotTask) -> list[Any]:
    try:
        buffer = call_out_safe_array(task.com_task, "GetAllOperations")
    except _COM_ERRORS:
        return []
    result: list[Any] = []
    for item in buffer:
        if item is None:
            break
        result.append(ComOperation(item))
    return result


def _find_named_operation(task: V5RobotTask, name: str) -> ComOperation | None:
    folded = name.casefold()
    for operation in _list_operations(task):
        if _safe_name(operation).casefold() == folded:
            return operation
    return None


def _try_create_child_operation(task: V5RobotTask) -> Any:
    for child_type in ("Operation", "DNBIgpOperation"):
        try:
            child = task.com_task.create_child(child_type)
        except _COM_ERRORS:
            continue
        if child is None:
            continue
        return raw_com(child)
    return None


def _set_via_mode(operation: Any, mode: int) -> None:
    setter = getattr(operation, "set_via_mode", None)
    if callable(setter):
        try:
            setter(mode)
            return
        except _COM_ERRORS:
            pass
    com = raw_com(operation)
    raw_setter = getattr(com, "SetViaMode", None)
    if callable(raw_setter):
        try:
            raw_setter(mode)
        except _COM_ERRORS:
            pass


def _set_tag_target(motion: Any, tag: V5Tag) -> None:
    com = raw_com(motion)
    setter = getattr(com, "SetTagTarget", None)
    if callable(setter):
        setter(raw_com(tag.com_tag))
        return
    motion.set_tag_target(tag.com_tag)


def _generic_action_factory(operation: Any) -> GenericActionFactory:
    getter = getattr(operation, "get_technological_object", None)
    tech = None
    if callable(getter):
        tech = getter("GenericActionFactory")
    if tech is None:
        com = raw_com(operation)
        tech = com.GetTechnologicalObject("GenericActionFactory")
    return GenericActionFactory(raw_com(tech))


def _create_generic_action(
    factory: GenericActionFactory,
    action_type: str,
    before: bool,
    reference: Any,
) -> GenericAction:
    ref_activity = reference
    if not isinstance(ref_activity, Activity):
        ref_activity = Activity(raw_com(reference))
    try:
        return factory.create_generic_action(action_type, before, ref_activity)
    except (AttributeError, TypeError, com_error):
        created = raw_com(factory).CreateGenericAction(
            action_type, before, raw_com(ref_activity)
        )
        return GenericAction(created)


def _find_named_action(operation: Any, name: str) -> GenericAction | None:
    folded = name.casefold()
    try:
        buffer = call_out_safe_array(operation, "GetActions")
    except _COM_ERRORS:
        return None
    for item in buffer:
        if item is None:
            break
        action_name = ""
        try:
            action_name = item.Name or ""
        except _COM_ERRORS:
            try:
                action_name = item.name or ""
            except _COM_ERRORS:
                action_name = ""
        if action_name.casefold() == folded:
            return GenericAction(item)
    return None


def _action_parameters(action: Any) -> Any:
    parameters = getattr(action, "parameters", None)
    if parameters is not None:
        return parameters
    com = raw_com(action)
    return com.Parameters


def _try_get_parameter(parameters: Any, name: str) -> Any | None:
    for getter_name in ("get_item", "item"):
        getter = getattr(parameters, getter_name, None)
        if callable(getter):
            try:
                return getter(name)
            except _COM_ERRORS:
                continue
    com = raw_com(parameters)
    for method_name in ("GetItem", "Item"):
        method = getattr(com, method_name, None)
        if callable(method):
            try:
                return method(name)
            except _COM_ERRORS:
                continue
    return None


def _write_parameter_value(parameter: Any, value: str) -> None:
    if hasattr(parameter, "value"):
        try:
            parameter.value = value
            return
        except _COM_ERRORS:
            pass
    com = raw_com(parameter)
    try:
        com.Value = value
        return
    except _COM_ERRORS:
        pass
    valuate = getattr(parameter, "valuate_from_string", None)
    if callable(valuate):
        valuate(value)
        return
    raw_valuate = getattr(com, "ValuateFromString", None)
    if callable(raw_valuate):
        raw_valuate(value)
        return
    raise RuntimeError(f"Could not write parameter value {value!r}.")


def _try_set_name(named: Any, value: str) -> None:
    try:
        if hasattr(named, "name"):
            named.name = value
            return
    except _COM_ERRORS:
        pass
    com = raw_com(named)
    try:
        com.Name = value
    except _COM_ERRORS:
        pass


def _safe_name(named: Any) -> str:
    try:
        return named.name or ""
    except _COM_ERRORS:
        try:
            return raw_com(named).Name or ""
        except _COM_ERRORS:
            return ""
