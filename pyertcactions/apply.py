"""Create V5 robot tasks, operations, and generic actions from a plan."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pyv5.base.exceptions import CATIAApplicationException
from pyv5.interfaces.dnb_igp_setup.generic_action import GenericAction
from pyv5.interfaces.dnb_igp_setup.generic_action_factory import GenericActionFactory
from pyv5.interfaces.dnb_igp_setup.operation import Operation as ComOperation
from pyv5.interfaces.dnb_igp_setup.robot_motion import RobotMotion as ComRobotMotion
from pyv5robotlib import Robot, V5RobotMotionSettings, V5RobotTask, V5Tag
from pyv5robotlib.robot.motion_profile_editor import RobotMotionProfileEditor
from pyv5robotlib.robot.tag_group import V5TagGroup
from pyv5robotlib.utils.com_out import (
    call_out_bool,
    call_out_dispatch,
    call_out_safe_array,
    call_out_str,
    com_nothing,
    raw_com,
)
from pywintypes import com_error

from pyertcactions.names import v5_name
from pyertcactions.plan import PlannedAction, PlannedOperation, PlannedTask

logger = logging.getLogger(__name__)

DEFAULT_TAG_GROUP = "ErtcCatalog"
DEFAULT_TAG = "ErtcCatalogTag"
LINEAR_MOVE = 1
DEFAULT_TOOL_NUMBER = 1
DEFAULT_BASE_NUMBER = 1
DEFAULT_LIN_MOTION_PROFILE = "2m/s"
_CONTROLLER_NAME = "RobGenericController"
_MS_PROFILE_CANDIDATES = (DEFAULT_LIN_MOTION_PROFILE, "1m/s", "m/s")


class ExistingTaskAction(StrEnum):
    """What to do when a RobotTask with the planned name already exists."""

    KEEP = "keep"
    CLEAR_OPERATIONS = "clear-operations"
    DELETE_TASK = "delete-task"

    @classmethod
    def from_value(cls, value: ExistingTaskAction | str) -> ExistingTaskAction:
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).strip())
        except ValueError:
            choices = ", ".join(item.value for item in cls)
            raise ValueError(
                f"existing_task must be one of {choices}; got {value!r}."
            ) from None


_COM_ERRORS = (AttributeError, TypeError, RuntimeError, com_error)
_TAG_PROP_ERRORS = (*_COM_ERRORS, ValueError, CATIAApplicationException)
_DELAY_INSERT_TYPES = frozenset({"delayactivity", "dnbigpdelayactivity"})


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
                f"DELMIA could not create RobotTask on '{self.robot.name}': "
                "no factory."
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
        for planned in tasks:
            if planned.proc in tags:
                continue
            if not any(op.needs_robot_motion for op in planned.operations):
                continue
            tag = first_or_create_tag(
                self.robot, session=self.session, proc=planned.proc
            )
            tags[planned.proc] = tag
            logger.info(
                "Using tag '%s' (PROC=%s) for motion operations.",
                tag.name,
                planned.proc,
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

    def _prepare_task(self, planned: PlannedTask) -> V5RobotTask:
        name = planned.name
        if self.existing_task is ExistingTaskAction.DELETE_TASK:
            self._delete_existing_task(name)
        task = self.robot.ensure_robot_task(name)
        if self.existing_task is ExistingTaskAction.CLEAR_OPERATIONS:
            logger.info("Clearing operations on RobotTask '%s'.", name)
            _clear_task_operations(task)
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
        task: V5RobotTask,
        planned: PlannedOperation,
        tag: V5Tag | None,
    ) -> None:
        operation = create_named_operation(task, planned.name)
        _set_via_mode(operation, 0)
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
    and ``PROC`` is written on its ``UserRefProperties``. Without ``proc``, an
    existing robot tag is reused, or a placeholder is created in the TagList.
    """
    process = (proc or "").strip()
    if process:
        return _catalog_tag_for_proc(robot, process, session=session)

    tag = _first_tag_on_groups(_safe_tag_groups(robot))
    if tag is not None:
        return tag
    return _catalog_tag_for_proc(robot, None, session=session)


def _catalog_tag_for_proc(
    robot: Robot,
    proc: str | None,
    *,
    session: Any | None = None,
) -> V5Tag:
    document = _active_document(robot, session)
    if document is None:
        raise RuntimeError(
            f"No tag found for motion operations on '{robot.name}'. "
            "Open a CATProcess so a tag group can be created in the document "
            "TagList."
        )
    group = V5TagGroup.ensure_in_document(document, DEFAULT_TAG_GROUP)
    tag_name = v5_name(proc, fallback=DEFAULT_TAG) if proc else DEFAULT_TAG
    tag = group.ensure_tag(tag_name)
    if proc:
        set_tag_proc(tag, proc, document=document)
    logger.info(
        "Using tag '%s' in document TagList group '%s' for motion operations.",
        tag.name,
        group.name,
    )
    return tag


def _safe_tag_groups(owner: Any) -> list[Any]:
    getter = getattr(owner, "get_tag_groups", None)
    if not callable(getter):
        return []
    try:
        return list(getter() or [])
    except _COM_ERRORS:
        return []


def _first_tag_on_groups(groups: list[Any]) -> V5Tag | None:
    for group in groups:
        getter = getattr(group, "get_tags", None)
        if not callable(getter):
            continue
        try:
            tags = list(getter() or [])
        except _COM_ERRORS:
            continue
        if tags:
            return tags[0]
    return None


def _active_document(robot: Robot, session: Any | None) -> Any | None:
    if session is not None:
        for name in ("active_document", "get_active_document"):
            getter = getattr(session, name, None)
            if not callable(getter):
                continue
            try:
                document = getter()
            except _COM_ERRORS:
                document = None
            if document is not None:
                return getattr(document, "com_document", document)
        application = getattr(session, "application", None)
    else:
        application = None
    if application is None:
        product = getattr(robot, "product", None)
        application = getattr(product, "_application", None)
        if application is None:
            inner = getattr(product, "product", None)
            application = getattr(inner, "application", None)
    if application is None:
        return None
    document = None
    try_active = getattr(application, "try_active_document", None)
    if callable(try_active):
        try:
            document = try_active()
        except _COM_ERRORS:
            document = None
    if document is None:
        try:
            document = application.active_document
        except _COM_ERRORS:
            document = None
    return document


def create_named_operation(task: V5RobotTask, name: str) -> ComOperation:
    """Create or reuse a named operation on ``task``."""
    existing = _find_named_operation(task, name)
    if existing is not None:
        logger.info(f"Reusing operation '{name}' on RobotTask '{task.name}'.")
        return existing

    operations = _list_operations(task)
    last = operations[-1] if operations else None
    nothing = com_nothing()
    created = None
    create_error: BaseException | None = None
    if last is not None:
        try:
            created = call_out_dispatch(
                task.com_task, "CreateAfterOperation", raw_com(last)
            )
        except com_error as exc:
            create_error = exc
            created = None
        if created is None:
            try:
                created = call_out_dispatch(
                    task.com_task, "CreateOperation", raw_com(last), nothing
                )
            except com_error as exc:
                if create_error is None:
                    create_error = exc
                created = None
    else:
        try:
            created = call_out_dispatch(
                task.com_task, "CreateOperation", nothing, nothing
            )
        except com_error as exc:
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


def ensure_robot_motion(
    operation: Any,
    tag: V5Tag,
    *,
    robot: Any | None = None,
    lin: bool = False,
    tool_number: int = DEFAULT_TOOL_NUMBER,
    base_number: int = DEFAULT_BASE_NUMBER,
) -> ComRobotMotion:
    """Get or create a RobotMotion on ``operation`` and target ``tag``.

    Tool and base profiles (default number 1) are assigned on every motion.
    LIN actions also get ``LINEARMOVE`` and a cartesian ``m/s`` motion profile.
    Profiles are applied before the tag so IK uses that TCP.
    """
    motion_com = None
    try:
        motion_com = call_out_dispatch(operation, "GetRobotMotion")
    except _COM_ERRORS:
        motion_com = None

    if motion_com is None:
        try:
            motion_com = call_out_dispatch(
                operation, "CreateRobotMotion", com_nothing(), True
            )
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
    _configure_robot_motion(
        motion,
        robot,
        lin=lin,
        tool_number=tool_number,
        base_number=base_number,
    )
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
    if (
        reference is not None
        and not _is_same_activity(reference, operation)
        and not _is_delay_insert_point(reference)
    ):
        ref = reference
        before = planned.before_reference
    else:
        # Delay/Trace: a fresh operation has no exposed child. CreateGenericAction
        # accepts Python None. VARIANT Nothing and pyv5 Activity wraps raise
        # TypeError ("Python instance can not be converted to a COM object").
        ref = None
        before = False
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
    """Write ``ActionVersion``, ``PROC``, ``OLPInfo``, and ``ActionIcon``."""
    parameters = _action_parameters(action)
    set_string_parameter(parameters, "ActionVersion", planned.action_version)
    set_string_parameter(parameters, "PROC", planned.proc)
    set_string_parameter(parameters, "OLPInfo", planned.olp_info)
    if planned.action_icon:
        set_string_parameter(parameters, "ActionIcon", planned.action_icon)


def set_tag_proc(tag: Any, proc: str, *, document: Any | None = None) -> None:
    """Write ``PROC`` on the tag's ``UserRefProperties``.

    A DELMIA Tag is a Product. The Tag dispatch does not expose
    ``UserRefProperties``; VBA assigns the Tag to ``Product`` first.
    """
    parameters = _tag_user_ref_properties(tag, document=document)
    set_string_parameter(parameters, "PROC", proc)
    logger.info("Set PROC='%s' on tag '%s'.", proc, _safe_name(tag))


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


def _clear_task_operations(task: V5RobotTask) -> None:
    """Remove every operation and leftover child activity on ``task``."""
    operations = _list_operations(task)
    if operations and _try_delete_operations(task, operations):
        leftover = _list_operations(task)
        if leftover:
            logger.warning(
                "RobotTask '%s' still has %s operation(s) after DeleteOperations.",
                task.name,
                len(leftover),
            )
        else:
            logger.info(
                "Removed %s operation(s) from RobotTask '%s'.",
                len(operations),
                task.name,
            )
    _remove_child_activities(task)


def _try_delete_operations(task: V5RobotTask, operations: Sequence[Any]) -> bool:
    coms = tuple(raw_com(op) for op in operations)
    names = tuple(_safe_name(op) for op in operations if _safe_name(op))
    com_task = task.com_task
    raw = raw_com(com_task)
    attempts: list[tuple[Any, tuple[Any, ...]]] = []
    deleter = getattr(com_task, "delete_operations", None)
    if callable(deleter):
        attempts.append((deleter, coms))
    raw_deleter = getattr(raw, "DeleteOperations", None)
    if callable(raw_deleter) and raw_deleter is not deleter:
        attempts.append((raw_deleter, coms))
        if names:
            attempts.append((raw_deleter, names))
    for method, payload in attempts:
        try:
            method(payload)
            return True
        except _COM_ERRORS:
            continue
    return False


def _remove_child_activities(owner: Any) -> None:
    collection = _children_collection(owner)
    if collection is None:
        return
    if isinstance(collection, list):
        collection.clear()
        return
    items = _iter_activity_collection(collection)
    if not items:
        return
    remover = None
    for name in ("remove", "Remove"):
        candidate = getattr(collection, name, None)
        if callable(candidate):
            remover = candidate
            break
    if not callable(remover):
        return
    for index in range(len(items), 0, -1):
        try:
            remover(index)
        except _COM_ERRORS:
            continue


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


def _configure_robot_motion(
    motion: Any,
    robot: Any | None,
    *,
    lin: bool,
    tool_number: int,
    base_number: int,
) -> None:
    """Set LIN motion type when needed, then tool, base, and m/s profiles."""
    if lin:
        _set_linear_motion_type(motion)
    if robot is None:
        return

    controller = _robot_controller(robot)
    settings = V5RobotMotionSettings()
    settings.tool_profile = _resolve_numbered_profile(
        controller,
        "HasToolProfile",
        "GetToolProfiles",
        tool_number,
        tool_profile_candidates(tool_number),
        kind="tool",
    )
    settings.object_frame_profile = _resolve_numbered_profile(
        controller,
        "HasObjFrameProfile",
        "GetObjFrameProfiles",
        base_number,
        base_profile_candidates(base_number),
        kind="base",
    )
    if lin:
        motion_names = _list_profile_names(controller, "GetMotionProfiles")
        settings.motion_profile = _resolve_ms_motion_profile(controller, motion_names)
    if not settings.has_controller_profiles():
        logger.warning(
            "RobotMotion tool, base, and motion profiles were not found on the controller."
        )
        return
    try:
        RobotMotionProfileEditor.apply(
            getattr(robot, "product", robot), motion, settings
        )
    except _COM_ERRORS as exc:
        logger.warning(
            "DELMIA could not assign tool, base, or motion profiles on RobotMotion: %s",
            exc,
        )


def _set_linear_motion_type(motion: Any) -> None:
    try:
        setter = getattr(motion, "set_motion_type", None)
        if callable(setter):
            setter(LINEAR_MOVE)
            logger.info("Set RobotMotion type to LIN (LINEARMOVE).")
            return
        com = raw_com(motion)
        raw_setter = getattr(com, "SetMotionType", None)
        if callable(raw_setter):
            raw_setter(LINEAR_MOVE)
            logger.info("Set RobotMotion type to LIN (LINEARMOVE).")
            return
        raise AttributeError("SetMotionType")
    except _COM_ERRORS as exc:
        logger.warning("DELMIA could not set LIN motion type on RobotMotion: %s", exc)


def tool_profile_candidates(number: int) -> tuple[str, ...]:
    """Controller names that usually mean tool profile ``number`` (TOOL1, ...)."""
    n = number if number >= 1 else DEFAULT_TOOL_NUMBER
    return (f"TOOL{n}", f"TOOL {n}", f"Tool{n}", f"Tool {n}", str(n))


def base_profile_candidates(number: int) -> tuple[str, ...]:
    """Controller names that usually mean object-frame/base profile ``number``."""
    n = number if number >= 1 else DEFAULT_BASE_NUMBER
    return (f"BASE{n}", f"BASE {n}", f"Base{n}", f"Base {n}", str(n))


def pick_numbered_profile(
    names: Sequence[str],
    number: int,
    candidates: Sequence[str],
) -> str:
    """Prefer a named match (TOOL1), else the 1-based profile, else the first candidate."""
    picked = _pick_named_profile(names, candidates)
    if picked:
        return picked
    index = (number if number >= 1 else 1) - 1
    if 0 <= index < len(names):
        return names[index]
    if names:
        return names[0]
    return candidates[0] if candidates else f"TOOL{DEFAULT_TOOL_NUMBER}"


def pick_ms_motion_profile(names: Sequence[str]) -> str:
    """Cartesian ``m/s`` profile: ``2m/s``, ``1m/s``, ``m/s``, or any name with ``m/s``."""
    picked = _pick_named_profile(names, _MS_PROFILE_CANDIDATES)
    if picked:
        return picked
    for name in names:
        compact = name.casefold().replace(" ", "")
        if "m/s" in compact:
            return name
    return DEFAULT_LIN_MOTION_PROFILE


def _resolve_numbered_profile(
    controller: Any,
    has_method: str,
    list_method: str,
    number: int,
    candidates: Sequence[str],
    *,
    kind: str,
) -> str | None:
    names = _list_profile_names(controller, list_method)
    chosen = pick_numbered_profile(names, number, candidates)
    resolved = _existing_profile_name(controller, has_method, chosen, candidates, names)
    if resolved:
        return resolved
    logger.warning(
        "DELMIA has no %s profile for number %s (tried %s).",
        kind,
        number,
        ", ".join(candidates),
    )
    return None


def _resolve_ms_motion_profile(controller: Any, names: Sequence[str]) -> str | None:
    chosen = pick_ms_motion_profile(names)
    resolved = _existing_profile_name(
        controller, "HasMotionProfile", chosen, _MS_PROFILE_CANDIDATES, names
    )
    if resolved:
        return resolved
    logger.warning(
        "DELMIA has no cartesian m/s motion profile (tried %s).",
        ", ".join(_MS_PROFILE_CANDIDATES),
    )
    return None


def _existing_profile_name(
    controller: Any,
    has_method: str,
    chosen: str,
    candidates: Sequence[str],
    names: Sequence[str],
) -> str | None:
    ordered: list[str] = []
    for name in (chosen, *candidates, *names):
        if name and name not in ordered:
            ordered.append(name)
    for name in ordered:
        if controller is None or _has_profile(controller, has_method, name):
            if controller is None:
                return chosen
            return name
    return None


def _has_profile(controller: Any, method: str, name: str) -> bool:
    try:
        return call_out_bool(controller, method, name)
    except _COM_ERRORS:
        return False


def _pick_named_profile(names: Sequence[str], candidates: Sequence[str]) -> str | None:
    folded = {name.casefold(): name for name in names if name}
    for candidate in candidates:
        match = folded.get(candidate.casefold())
        if match:
            return match
    return None


def _robot_controller(robot: Any) -> Any | None:
    product = getattr(robot, "product", robot)
    inner = getattr(product, "product", None)
    target = inner if inner is not None else product
    for getter_name in ("try_get_technological_object", "get_technological_object"):
        getter = getattr(target, getter_name, None)
        if not callable(getter):
            continue
        try:
            return getter(_CONTROLLER_NAME)
        except _COM_ERRORS:
            return None
    return None


def _list_profile_names(controller: Any, method: str) -> list[str]:
    if controller is None:
        return []
    try:
        items = call_out_safe_array(controller, method)
    except _COM_ERRORS:
        return []
    names: list[str] = []
    for item in items:
        name = _profile_item_name(item)
        if name:
            names.append(name)
    return names


def _profile_item_name(item: Any) -> str:
    if item is None:
        return ""
    if isinstance(item, str):
        return item.strip()
    try:
        name = call_out_str(item, "GetName")
    except _COM_ERRORS:
        name = ""
    if name:
        return name.strip()
    return _safe_name(item)


def _set_tag_target(motion: Any, tag: V5Tag) -> None:
    com = raw_com(motion)
    setter = getattr(com, "SetTagTarget", None)
    if callable(setter):
        setter(raw_com(tag.com_tag))
        return
    motion.set_tag_target(tag.com_tag)


def _child_reference_for_action(operation: Any, preferred: Any | None) -> Any | None:
    """Return a child of ``operation`` for ``CreateGenericAction``.

    ``CreateGenericAction`` inserts as predecessor or successor of
    ``iReferenceActivity``. Passing the Operation itself creates a sibling
    operation (``Operation.N``) that then owns the action. Delay and Trace
    operations use the existing ``Start`` activity. A ``DelayActivity`` is
    never created as an insert point.
    """
    if (
        preferred is not None
        and not _is_same_activity(preferred, operation)
        and not _is_delay_insert_point(preferred)
    ):
        return preferred
    children = [
        child
        for child in _list_child_activities(operation)
        if not _is_same_activity(child, operation) and not _is_delay_insert_point(child)
    ]
    for child in children:
        if _is_start_activity(child):
            return child
    for child in children:
        if not _is_stop_activity(child):
            return child
    return children[0] if children else None


def _list_child_activities(activity: Any) -> list[Any]:
    collection = _children_collection(activity)
    items = _iter_activity_collection(collection)
    if items:
        return items
    try:
        buffer = call_out_safe_array(activity, "GetActions")
    except _COM_ERRORS:
        return []
    result: list[Any] = []
    for item in buffer:
        if item is None:
            break
        result.append(item)
    return result


def _children_collection(activity: Any) -> Any | None:
    com = raw_com(activity)
    try:
        value = com.ChildrenActivities
        if value is not None:
            return value
    except _COM_ERRORS:
        pass
    for name in ("children_activities", "ChildrenActivities"):
        value = getattr(activity, name, None)
        if value is None:
            continue
        if callable(value):
            try:
                return value()
            except _COM_ERRORS:
                continue
        return value
    return None


def _iter_activity_collection(collection: Any) -> list[Any]:
    if collection is None:
        return []
    if isinstance(collection, (list, tuple)):
        return [item for item in collection if item is not None]
    count: int | None = None
    for count_name in ("count", "Count"):
        value = getattr(collection, count_name, None)
        if value is None:
            continue
        try:
            count = int(value() if callable(value) else value)
            break
        except _COM_ERRORS:
            continue
        except ValueError:
            continue
    if count is not None:
        items: list[Any] = []
        for index in range(1, count + 1):
            item = None
            for getter_name in ("item", "Item"):
                getter = getattr(collection, getter_name, None)
                if not callable(getter):
                    continue
                try:
                    item = getter(index)
                    break
                except _COM_ERRORS:
                    continue
            if item is not None:
                items.append(item)
        return items
    try:
        return [item for item in collection if item is not None]
    except _COM_ERRORS:
        return []


def _is_delay_insert_point(activity: Any) -> bool:
    """True for a ``DelayActivity`` sibling used as a CreateGenericAction insert point."""
    typ = _activity_type(activity).casefold()
    if typ in _DELAY_INSERT_TYPES:
        return True
    name = _safe_name(activity).casefold()
    return name == "delayactivity" or name.startswith("delayactivity.")


def _is_start_activity(activity: Any) -> bool:
    typ = _activity_type(activity).casefold()
    name = _safe_name(activity).casefold()
    return typ == "start" or name == "start" or name.startswith("start.")


def _is_stop_activity(activity: Any) -> bool:
    typ = _activity_type(activity).casefold()
    name = _safe_name(activity).casefold()
    return typ == "stop" or name == "stop" or name.startswith("stop.")


def _activity_type(activity: Any) -> str:
    com = raw_com(activity)
    for name in ("Type", "type"):
        try:
            value = getattr(com, name, None)
        except _COM_ERRORS:
            continue
        if value:
            return str(value)
    return ""


def _is_com_nothing(value: Any) -> bool:
    if value is None:
        return True
    if getattr(value, "vt", None) is None:
        return False
    return getattr(value, "value", object()) is None


def _is_same_activity(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return False
    if left is right:
        return True
    left_com = raw_com(left)
    right_com = raw_com(right)
    return left_com is right_com and left_com is not None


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
    com_factory = raw_com(factory)
    com_ref = _create_generic_action_reference(reference)
    try:
        created = com_factory.CreateGenericAction(action_type, before, com_ref)
    except TypeError:
        if com_ref is None:
            raise
        created = com_factory.CreateGenericAction(action_type, before, None)
    return GenericAction(created)


def _create_generic_action_reference(reference: Any) -> Any:
    """Return Python ``None`` or an ``IDispatch`` for ``CreateGenericAction``.

    ``CreateGenericAction`` rejects a VARIANT ``Nothing`` (``com_nothing()``)
    with ``TypeError: The Python instance can not be converted to a COM
    object``. Python ``None`` is accepted. RobotMotion must be the raw
    dispatch (``_oleobj_``), not a pyv5 wrapper.
    """
    if reference is None or _is_com_nothing(reference):
        return None
    current = reference
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if _oleobj_of(current) is not None:
            return current
        inner = _instance_attr(current, "com_object")
        if inner is None or inner is current:
            break
        current = inner
    if _oleobj_of(current) is not None:
        return current
    return None


def _oleobj_of(obj: Any) -> Any | None:
    return _instance_attr(obj, "_oleobj_")


def _instance_attr(obj: Any, name: str) -> Any | None:
    if obj is None:
        return None
    try:
        return object.__getattribute__(obj, name)
    except AttributeError:
        return None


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


def _tag_user_ref_properties(tag: Any, *, document: Any | None = None) -> Any:
    com = raw_com(getattr(tag, "com_tag", tag))
    for candidate in _tag_product_candidates(tag, com):
        properties = _user_ref_properties_on(candidate)
        if properties is not None:
            return properties
    properties = _user_ref_properties_via_selection(tag, com, document)
    if properties is not None:
        return properties
    raise RuntimeError(f"Could not get UserRefProperties on tag '{_safe_name(tag)}'.")


def _tag_product_candidates(tag: Any, com: Any) -> list[Any]:
    """Product views of a Tag: itself, a Product cast, then Parent."""
    candidates: list[Any] = []

    def add(obj: Any) -> None:
        if obj is None:
            return
        for existing in candidates:
            if existing is obj:
                return
        candidates.append(obj)

    add(tag)
    add(getattr(tag, "com_tag", None))
    add(com)
    add(_cast_tag_to_product(com))
    add(_wrap_as_product(com))
    parent = _safe_attr(com, "parent", "Parent")
    add(parent)
    add(_cast_tag_to_product(parent))
    add(_wrap_as_product(parent))
    return candidates


def _cast_tag_to_product(com: Any) -> Any | None:
    """VBA ``Dim product As Product = tag``."""
    if com is None:
        return None
    try:
        from win32com.client import CastTo
    except ImportError:
        return None
    for type_name in ("Product", "CATIAProduct"):
        try:
            return CastTo(com, type_name)
        except _TAG_PROP_ERRORS:
            continue
    return None


def _wrap_as_product(com: Any) -> Any | None:
    if com is None:
        return None
    try:
        from pyv5.interfaces.product_structure.product import Product
    except ImportError:
        return None
    try:
        return Product(com)
    except _TAG_PROP_ERRORS:
        return None


def _user_ref_properties_on(product: Any) -> Any | None:
    if product is None:
        return None
    com = raw_com(product)
    refs: list[Any] = []
    for obj in (product, com):
        reference = _safe_attr(obj, "ReferenceProduct", "reference_product")
        if reference is not None:
            refs.append(raw_com(reference))
            wrapped = _wrap_as_product(reference)
            if wrapped is not None:
                refs.append(wrapped)
    for obj in (*refs, product, com):
        properties = _safe_attr(obj, "UserRefProperties", "user_ref_properties")
        if properties is not None:
            return properties
        parameters = _safe_attr(obj, "Parameters", "parameters")
        if parameters is not None:
            return parameters
    return None


def _user_ref_properties_via_selection(
    tag: Any, com: Any, document: Any | None
) -> Any | None:
    """Selection.Add(tag) then LeafProduct.ReferenceProduct.UserRefProperties."""
    selection = _raw_selection(document, tag, com)
    if selection is None:
        return None
    try:
        _call_com(selection, "Clear", "clear")
        adder = _callable_attr(selection, "Add", "add")
        if adder is None:
            return None
        adder(raw_com(com))
        product = _selected_leaf_product(selection)
        properties = _user_ref_properties_on(product)
        if properties is not None:
            return properties
        logger.warning(
            "Selection resolved tag '%s' to '%s' but UserRefProperties was missing.",
            _safe_name(tag),
            _safe_name(product),
        )
        return None
    except _TAG_PROP_ERRORS as exc:
        logger.warning(
            "Selection could not resolve Product for tag '%s': %s",
            _safe_name(tag),
            exc,
        )
        return None
    finally:
        try:
            _call_com(selection, "Clear", "clear")
        except _TAG_PROP_ERRORS:
            pass


def _raw_selection(document: Any | None, tag: Any, com: Any) -> Any | None:
    sources = [
        document,
        raw_com(document) if document is not None else None,
        getattr(document, "com_object", None) if document is not None else None,
        getattr(document, "com_document", None) if document is not None else None,
    ]
    application = _safe_attr(com, "Application", "application") or _safe_attr(
        tag, "Application", "application"
    )
    if application is not None:
        active = _safe_attr(application, "ActiveDocument", "active_document")
        if callable(active):
            try:
                active = active()
            except _TAG_PROP_ERRORS:
                active = None
        sources.extend((active, raw_com(active) if active is not None else None))
    for source in sources:
        selection = _safe_attr(source, "Selection", "selection")
        if selection is not None:
            return raw_com(selection)
    return None


def _selected_leaf_product(selection: Any) -> Any | None:
    for getter_name in ("Item2", "Item", "item2", "item"):
        getter = getattr(selection, getter_name, None)
        if not callable(getter):
            continue
        try:
            item = getter(1)
        except _TAG_PROP_ERRORS:
            continue
        if item is None:
            continue
        leaf = _safe_attr(item, "LeafProduct", "leaf_product")
        if leaf is not None and _safe_name(leaf) != "InvalidLeafProduct":
            return raw_com(leaf)
        value = _safe_attr(item, "Value", "value")
        if value is not None:
            return raw_com(value)
    finder = _callable_attr(selection, "FindObject", "find_object")
    if finder is None:
        return None
    try:
        found = finder("CATIAProduct")
    except _TAG_PROP_ERRORS:
        return None
    return raw_com(found)


def _call_com(obj: Any, *names: str, args: tuple[Any, ...] = ()) -> Any:
    method = _callable_attr(obj, *names)
    if method is None:
        return None
    return method(*args)


def _safe_attr(obj: Any, *names: str) -> Any:
    if obj is None:
        return None
    for name in names:
        try:
            value = getattr(obj, name)
        except _TAG_PROP_ERRORS:
            continue
        if value is not None:
            return value
    return None


def _callable_attr(obj: Any, *names: str) -> Any | None:
    value = _safe_attr(obj, *names)
    return value if callable(value) else None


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
