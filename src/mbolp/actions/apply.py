"""Create V5 robot tasks, operations, and generic actions from a plan."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from typing import Any

from pyv5robotlib import Robot, V5Tag
from pyv5robotlib.core.pose import Pose
from pyv5robotlib.robot._com import COM_ERRORS, LiveObjectMap, try_set_name
from pyv5robotlib.robot.generic_action import (
    ensure_generic_action as _ensure_generic_action,
)
from pyv5robotlib.robot.motion import (
    DEFAULT_BASE_NUMBER,
    DEFAULT_LIN_MOTION_PROFILE,
    DEFAULT_TOOL_NUMBER,
    LINEAR_MOVE,
    base_profile_candidates,
    configure_robot_motion,
    ensure_numbered_profiles,
    ensure_robot_motion,
    numbered_base_profile_name,
    numbered_tool_profile_name,
    pick_ms_motion_profile,
    pick_numbered_profile,
    tool_profile_candidates,
)
from pyv5robotlib.robot.motion_profile_editor import (
    RobotMotionProfileEditor,
    ensure_motion_type,
)
from pyv5robotlib.robot.motion_settings import V5RobotMotionSettings
from pyv5robotlib.robot.parameters import set_string_parameter, set_tag_user_property
from pyv5robotlib.robot.tag import active_document, first_tag_on_robot
from pyv5robotlib.robot.tag_group import V5TagGroup
from pyv5robotlib.robot.task import (
    ExistingTaskAction,
    clear_operations,
    create_named_operation,
    set_via_mode,
)
from pyv5robotlib.utils.com_out import (
    call_out_dispatch,
    call_out_doubles,
    com_nothing,
    raw_com,
)
from pyv5robotlib.utils.names import unique_name, v5_name

from mbolp.actions.plan import PlannedAction, PlannedOperation, PlannedTask

logger = logging.getLogger(__name__)

DEFAULT_TAG_GROUP = "TechnologyTags"
DEFAULT_TAG = "Technology"
HOME_OPERATION_NAME = "HOME"
VIA_TO_OPERATION_NAME = "LHP010"
VIA_OFF_OPERATION_NAME = "LHP020"
VIA_MODE_PROCESS = 0
VIA_MODE_VIA = 1
JOINT_MOVE = 0
CIRCULAR_MOVE = 3
VIA_OFFSET_MM = 200.0
VIA_FALLBACK_X_MM = 800.0
VIA_FALLBACK_Z_MM = 800.0
# Typical 6-axis ready pose: A2 tucked, A3 up. DELMIA SetJointTarget uses radians.
REACHABLE_JOINT_DEGREES = (10.0, -90.0, 80.0, -30, 10.0, 45.0)
# KUKA S2. Same value MB_Tech_Tool writes with RobotMotion.SetConfig.
CARTESIAN_CONFIG_S2 = 2
_METERS_TO_MM = 1000.0
_CARTESIAN_METERS_LIMIT = 20.0
_TCP_NAME_HINTS = ("tcp", "flange", "tool")
_COM_ERRORS = COM_ERRORS
_PLACE_ERRORS = (*COM_ERRORS, AttributeError, TypeError, RuntimeError, ValueError)
_tcp_product_by_robot = LiveObjectMap()
_tcp_pose_by_robot = LiveObjectMap()

__all__ = [
    "CARTESIAN_CONFIG_S2",
    "CIRCULAR_MOVE",
    "DEFAULT_BASE_NUMBER",
    "DEFAULT_LIN_MOTION_PROFILE",
    "DEFAULT_TAG",
    "DEFAULT_TAG_GROUP",
    "DEFAULT_TOOL_NUMBER",
    "HOME_OPERATION_NAME",
    "JOINT_MOVE",
    "LINEAR_MOVE",
    "REACHABLE_JOINT_DEGREES",
    "VIA_OFF_OPERATION_NAME",
    "VIA_TO_OPERATION_NAME",
    "ApplyResult",
    "ExistingTaskAction",
    "V5ActionCatalogWriter",
    "base_profile_candidates",
    "create_named_operation",
    "ensure_generic_action",
    "ensure_numbered_profiles",
    "ensure_robot_motion",
    "first_or_create_tag",
    "numbered_base_profile_name",
    "numbered_tool_profile_name",
    "pick_ms_motion_profile",
    "pick_numbered_profile",
    "reachable_joint_radians",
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
        complete_program: bool = False,
    ) -> None:
        if robot is None:
            raise TypeError("robot must not be None")
        self.robot = robot
        self.motion_tag = motion_tag
        self.session = session
        self.existing_task = ExistingTaskAction.from_value(existing_task)
        self.tool_number = tool_number if tool_number >= 1 else DEFAULT_TOOL_NUMBER
        self.base_number = base_number if base_number >= 1 else DEFAULT_BASE_NUMBER
        self.complete_program = complete_program
        self._program_joints: list[float] = []
        self._program_pose: Pose | None = None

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

        self._program_joints = self._home_joint_values()
        self._program_pose = reachable_cartesian_pose(self.robot, self._program_joints)
        tool_name, base_name = ensure_numbered_profiles(
            self.robot,
            tool_number=self.tool_number,
            base_number=self.base_number,
        )
        logger.info(
            "RobotMotion tool '%s' and base '%s' on '%s'.",
            tool_name or numbered_tool_profile_name(self.tool_number),
            base_name or numbered_base_profile_name(self.base_number),
            self.robot.name,
        )
        if self.motion_tag is not None:
            _place_tag_pose(self.motion_tag, self._program_pose)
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
            needs_tag = self.complete_program or any(
                op.needs_robot_motion for op in planned.operations
            )
            if not needs_tag:
                continue
            if group is None:
                group = _catalog_tag_group(self.robot, session=self.session)
                document = active_document(self.robot, self.session)
            tag = _tag_in_catalog_group(group, planned.proc, document=document)
            _place_tag_pose(tag, self._program_pose)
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
        used_names = {operation.name for operation in planned.operations}
        joints = list(self._program_joints or reachable_joint_radians(self.robot))
        via_to: V5Tag | None = None
        via_off: V5Tag | None = None
        if self.complete_program:
            home_motion = self._apply_program_step(
                result,
                planned.name,
                HOME_OPERATION_NAME,
                lambda: self._apply_home(task, used_names, joints),
            )
            pose = (
                cartesian_pose_from_motion(home_motion)
                or self._program_pose
                or reachable_cartesian_pose(self.robot, joints)
            )
            self._program_pose = pose
            if tag is not None:
                _place_tag_pose(tag, pose)
            try:
                via_to, via_off = self._via_tags(planned, tag, pose)
            except _COM_ERRORS as exc:
                message = f"ViaPoint tags on task '{planned.name}': {exc}"
                logger.exception(message)
                result.errors.append(message)
            self._apply_program_step(
                result,
                planned.name,
                VIA_TO_OPERATION_NAME,
                lambda: self._apply_via(
                    task, used_names, VIA_TO_OPERATION_NAME, via_to
                ),
            )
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
        if self.complete_program:
            self._apply_program_step(
                result,
                planned.name,
                VIA_OFF_OPERATION_NAME,
                lambda: self._apply_via(
                    task, used_names, VIA_OFF_OPERATION_NAME, via_off
                ),
            )
            self._apply_program_step(
                result,
                planned.name,
                HOME_OPERATION_NAME,
                lambda: self._apply_home(task, used_names, joints),
            )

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
        set_via_mode(operation, VIA_MODE_PROCESS)
        reference: Any = None
        if planned.needs_robot_motion:
            if tag is None:
                raise RuntimeError(
                    f"Motion operation '{planned.name}' needs a tag "
                    f"(robot '{self.robot.name}')."
                )
            cartesian = planned.is_lin_motion or planned.is_circ_motion
            reference = ensure_robot_motion(
                operation,
                tag,
                robot=self.robot,
                lin=cartesian,
                tool_number=self.tool_number,
                base_number=self.base_number,
            )
            motion_type = _process_motion_type(planned)
            _set_motion_type(reference, motion_type)
            if motion_type == JOINT_MOVE:
                _apply_joint_target(reference, self._program_joints_or_default())
            else:
                _set_cartesian_config(reference)
        action = ensure_generic_action(operation, planned.action, reference)
        set_action_attributes(action, planned.action)

    def _apply_program_step(
        self,
        result: ApplyResult,
        task_name: str,
        step_name: str,
        write: Any,
    ) -> Any:
        try:
            created = write()
            result.operations += 1
            result.motions += 1
            return created
        except _COM_ERRORS as exc:
            message = f"Operation '{step_name}' on task '{task_name}': {exc}"
            logger.exception(message)
            result.errors.append(message)
            return None

    def _program_joints_or_default(self) -> list[float]:
        if self._program_joints:
            return list(self._program_joints)
        return reachable_joint_radians(self.robot)

    def _apply_home(
        self,
        task: Any,
        used_names: set[str],
        joints: Sequence[float],
    ) -> Any:
        name = unique_name(
            (HOME_OPERATION_NAME,), used_names, fallback=HOME_OPERATION_NAME
        )
        operation = create_named_operation(task, name)
        try_set_name(operation, HOME_OPERATION_NAME)
        set_via_mode(operation, VIA_MODE_PROCESS)
        motion = _get_or_create_motion(operation)
        configure_robot_motion(
            motion,
            self.robot,
            lin=False,
            tool_number=self.tool_number,
            base_number=self.base_number,
        )
        if joints:
            _apply_joint_target(motion, joints)
        else:
            _set_motion_type(motion, JOINT_MOVE)
            logger.warning(
                "HOME on '%s' has no joint values; tool and base were still set.",
                self.robot.name,
            )
        return motion

    def _apply_via(
        self,
        task: Any,
        used_names: set[str],
        label: str,
        tag: V5Tag | None,
    ) -> None:
        if tag is None:
            raise RuntimeError(
                f"ViaPoint '{label}' needs a cartesian tag (robot '{self.robot.name}')."
            )
        name = unique_name((label,), used_names, fallback=label)
        operation = create_named_operation(task, name)
        set_via_mode(operation, VIA_MODE_VIA)
        motion = ensure_robot_motion(
            operation,
            tag,
            robot=self.robot,
            lin=True,
            tool_number=self.tool_number,
            base_number=self.base_number,
        )
        _set_cartesian_config(motion)

    def _home_joint_values(self) -> list[float]:
        joints = reachable_joint_radians(self.robot)
        logger.info(
            f"Using reachable HOME joints ({len(joints)} "
            f"DOF {'/'.join(f'{math.degrees(j):.2f}' for j in joints)} deg) on '{self.robot.name}'."
        )
        return joints

    def _via_tags(
        self,
        planned: PlannedTask,
        process_tag: V5Tag | None,
        pose: Pose | None = None,
    ) -> tuple[V5Tag | None, V5Tag | None]:
        taggroup = None
        tag = process_tag
        if tag is None:
            taggroup = _catalog_tag_group(self.robot, session=self.session)
            document = active_document(self.robot, self.session)
            tag = _tag_in_catalog_group(taggroup, planned.proc, document=document)
        if taggroup is None:
            taggroup = _catalog_tag_group(self.robot, session=self.session)

        stem = v5_name(tag.name, fallback=DEFAULT_TAG).replace("-", "")
        via_to = taggroup.ensure_tag(f"{stem}_LHP010")
        via_off = taggroup.ensure_tag(f"{stem}_LHP020")
        base = pose or process_cartesian_pose(tag)
        _place_tag_pose(via_to, offset_pose(base, 0.0, VIA_OFFSET_MM, VIA_OFFSET_MM))
        _place_tag_pose(via_off, offset_pose(base, VIA_OFFSET_MM, VIA_OFFSET_MM, 0.0))
        logger.info(
            "ViaPoints '%s' and '%s' use cartesian tags offset from '%s'.",
            via_to.name,
            via_off.name,
            tag.name,
        )
        return via_to, via_off


def _process_motion_type(planned: PlannedOperation) -> int:
    if planned.is_circ_motion:
        return CIRCULAR_MOVE
    if planned.is_lin_motion:
        return LINEAR_MOVE
    return JOINT_MOVE


def _set_motion_type(motion: Any, motion_type: int) -> None:
    try:
        ensure_motion_type(motion, motion_type)
    except _COM_ERRORS as exc:
        logger.warning(
            "DELMIA could not set motion type %s on RobotMotion: %s",
            motion_type,
            exc,
        )


def _set_cartesian_config(motion: Any, config: int = CARTESIAN_CONFIG_S2) -> None:
    """Set KUKA S2 (DELMIA config 2) on a cartesian RobotMotion."""
    try:
        setter = getattr(motion, "set_config", None)
        if callable(setter):
            setter(config)
            return
        com = raw_com(motion)
        raw_setter = getattr(com, "SetConfig", None)
        if callable(raw_setter):
            raw_setter(config)
            return
        raise AttributeError("SetConfig")
    except _PLACE_ERRORS as exc:
        logger.warning(
            "DELMIA could not set cartesian config %s (S2) on RobotMotion: %s",
            config,
            exc,
        )


def _get_or_create_motion(operation: Any) -> Any:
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
        except _COM_ERRORS as exc:
            raise RuntimeError(
                f"DELMIA could not create a robot motion on operation "
                f"'{getattr(operation, 'name', '')}': {exc}"
            ) from exc
    if motion_com is None:
        raise RuntimeError(
            f"DELMIA returned no robot motion on operation "
            f"'{getattr(operation, 'name', '')}'."
        )
    from pyv5.interfaces.dnb_igp_setup.robot_motion import RobotMotion as ComRobotMotion

    return ComRobotMotion(motion_com)


def reachable_joint_radians(robot: Any | None = None) -> list[float]:
    """Joint target for a reachable 6-axis home: 0, -90, 90, 0, 0, 0 degrees.

    Extra robot DOFs (rail, and so on) are padded with 0.
    """
    joints = [math.radians(value) for value in REACHABLE_JOINT_DEGREES]
    extra = _robot_dof_count(robot) - len(joints)
    if extra > 0:
        joints.extend(0.0 for _ in range(extra))
    return joints


def reachable_cartesian_pose(
    robot: Any | None,
    joints: Sequence[float] | None = None,
) -> Pose:
    """Cartesian TCP for ``joints``, or a workspace point in front of the robot."""
    values = list(joints) if joints else reachable_joint_radians(robot)
    posed = _tcp_pose_at_joints(robot, values)
    if posed is not None and not _is_origin_pose(posed):
        return posed
    base = _robot_world_pose(robot)
    if base is not None and not _is_origin_pose(base):
        return offset_pose(base, VIA_FALLBACK_X_MM, 0.0, VIA_FALLBACK_Z_MM)
    return Pose(px=VIA_FALLBACK_X_MM, py=0.0, pz=VIA_FALLBACK_Z_MM)


def cartesian_pose_from_motion(motion: Any) -> Pose | None:
    """Read XYZ+YPR from a RobotMotion after its joint target is set."""
    if motion is None:
        return None
    try:
        values = call_out_doubles(motion, "GetCartesianTarget", size=6)
    except _PLACE_ERRORS:
        values = []
    if len(values) < 3:
        return None
    x, y, z = float(values[0]), float(values[1]), float(values[2])
    if max(abs(x), abs(y), abs(z)) < _CARTESIAN_METERS_LIMIT:
        x *= _METERS_TO_MM
        y *= _METERS_TO_MM
        z *= _METERS_TO_MM
    if x == 0.0 and y == 0.0 and z == 0.0:
        return None
    yaw = float(values[3]) if len(values) > 3 else 0.0
    pitch = float(values[4]) if len(values) > 4 else 0.0
    roll = float(values[5]) if len(values) > 5 else 0.0
    return Pose.from_xyz_ypr(x, y, z, yaw, pitch, roll)


def process_cartesian_pose(process_tag: V5Tag) -> Pose:
    """World pose of ``process_tag``, or a reachable fallback at the origin."""
    try:
        pose = process_tag.get_world_pose()
    except _PLACE_ERRORS:
        pose = None
    if pose is None or _is_origin_pose(pose):
        return Pose(px=VIA_FALLBACK_X_MM, py=0.0, pz=VIA_FALLBACK_Z_MM)
    return pose


def offset_pose(pose: Pose, dx_mm: float, dy_mm: float, dz_mm: float) -> Pose:
    """Translate ``pose`` in world millimetres, keeping orientation."""
    return replace(pose, px=pose.px + dx_mm, py=pose.py + dy_mm, pz=pose.pz + dz_mm)


def _via_cartesian_pose(process_tag: V5Tag, offset_mm: float) -> Pose:
    return offset_pose(process_cartesian_pose(process_tag), 0.0, 0.0, offset_mm)


def _place_tag_pose(tag: V5Tag | None, pose: Pose | None) -> None:
    if tag is None or pose is None:
        return
    setter = getattr(tag, "set_world_pose", None)
    if not callable(setter):
        return
    try:
        setter(pose)
    except _PLACE_ERRORS as exc:
        logger.warning(
            "Could not place tag '%s' at a reachable cartesian target: %s",
            getattr(tag, "name", ""),
            exc,
        )


def _apply_joint_target(motion: Any, joints: Sequence[float]) -> None:
    if motion is None or not joints:
        return
    settings = V5RobotMotionSettings()
    settings.joint_values = list(joints)
    try:
        RobotMotionProfileEditor.apply_joint_target(motion, settings)
    except _PLACE_ERRORS as exc:
        logger.warning(
            "DELMIA could not set reachable joint target (%s DOF): %s",
            len(joints),
            exc,
        )


def _robot_dof_count(robot: Any | None) -> int:
    default = len(REACHABLE_JOINT_DEGREES)
    if robot is None:
        return default
    getter = getattr(robot, "get_joint_values", None)
    if not callable(getter):
        return default
    try:
        values = list(getter() or [])
    except _PLACE_ERRORS:
        return default
    return len(values) if values else default


def _is_origin_pose(pose: Pose) -> bool:
    return pose.px == 0.0 and pose.py == 0.0 and pose.pz == 0.0


def _robot_world_pose(robot: Any | None) -> Pose | None:
    if robot is None:
        return None
    try:
        pose = getattr(robot, "world_pose", None)
    except _PLACE_ERRORS:
        pose = None
    if isinstance(pose, Pose):
        return pose
    getter = getattr(robot, "get_world_pose", None)
    if callable(getter):
        try:
            value = getter()
        except _PLACE_ERRORS:
            value = None
        if isinstance(value, Pose):
            return value
    product = getattr(robot, "product", None)
    product_getter = getattr(product, "get_world_pose", None) if product else None
    if callable(product_getter):
        try:
            value = product_getter()
        except _PLACE_ERRORS:
            value = None
        if isinstance(value, Pose):
            return value
    return None


def _tcp_pose_at_joints(robot: Any | None, joints: Sequence[float]) -> Pose | None:
    if robot is None or not joints:
        return None
    joints_key = tuple(float(value) for value in joints)
    poses: dict[tuple[float, ...], Pose] = _tcp_pose_by_robot.get(robot)
    if poses is None:
        poses = {}
        _tcp_pose_by_robot.store(robot, poses)
    cached = poses.get(joints_key)
    if cached is not None:
        return cached
    setter = getattr(robot, "set_joint_values", None)
    getter = getattr(robot, "get_joint_values", None)
    if not callable(setter):
        return None
    previous: list[float] = []
    if callable(getter):
        try:
            previous = list(getter() or [])
        except _PLACE_ERRORS:
            previous = []
    try:
        setter(list(joints))
    except _PLACE_ERRORS:
        return None
    try:
        pose = _best_tcp_pose(robot)
    finally:
        if previous:
            try:
                setter(previous)
            except _PLACE_ERRORS:
                logger.warning(
                    "Could not restore joint values on '%s' after TCP sample.",
                    getattr(robot, "name", ""),
                )
    if pose is not None:
        poses[joints_key] = pose
    return pose


def _best_tcp_pose(robot: Any) -> Pose | None:
    product = getattr(robot, "product", None)
    if product is None:
        return None
    cached_product = _tcp_product_by_robot.get(robot)
    if cached_product is not None:
        return _product_world_pose(cached_product)

    named_product: Any = None
    named_pose: Pose | None = None
    farthest_product: Any = None
    farthest_pose: Pose | None = None
    farthest_dist = 0.0

    def visit(node: Any, depth: int, parent_pose: Pose | None) -> None:
        nonlocal named_product, named_pose, farthest_product, farthest_pose, farthest_dist
        if node is None or depth > 12:
            return
        pose = _node_world_pose(node, parent_pose)
        if pose is not None and not _is_origin_pose(pose):
            label = (getattr(node, "name", None) or "").casefold()
            if any(hint in label for hint in _TCP_NAME_HINTS):
                named_product = node
                named_pose = pose
                return
            dist = pose.px * pose.px + pose.py * pose.py + pose.pz * pose.pz
            if dist > farthest_dist:
                farthest_product = node
                farthest_pose = pose
                farthest_dist = dist
        for child in _product_children(node):
            visit(child, depth + 1, pose)
            if named_product is not None:
                return

    visit(product, 0, None)
    chosen = named_product if named_product is not None else farthest_product
    if chosen is not None:
        _tcp_product_by_robot.store(robot, chosen)
    return named_pose if named_pose is not None else farthest_pose


def _product_children(product: Any) -> list[Any]:
    getter = getattr(product, "get_children", None)
    if not callable(getter):
        return []
    try:
        return list(getter() or [])
    except _PLACE_ERRORS:
        return []


def _node_world_pose(node: Any, parent_pose: Pose | None) -> Pose | None:
    if parent_pose is not None:
        composed = _compose_local_pose(parent_pose, node)
        if composed is not None:
            return composed
    return _product_world_pose(node)


def _compose_local_pose(parent_pose: Pose, node: Any) -> Pose | None:
    getter = getattr(node, "get_local_pose", None)
    if not callable(getter):
        return None
    try:
        local = getter()
    except _PLACE_ERRORS:
        return None
    if not isinstance(local, Pose):
        return None
    return Pose.matrix_to_pose(
        Pose.matrix_multiply(
            Pose.pose_to_matrix(local), Pose.pose_to_matrix(parent_pose)
        )
    )


def _product_world_pose(product: Any) -> Pose | None:
    getter = getattr(product, "get_world_pose", None)
    if not callable(getter):
        pose = getattr(product, "world_pose", None)
        return pose if isinstance(pose, Pose) else None
    try:
        pose = getter()
    except _PLACE_ERRORS:
        return None
    return pose if isinstance(pose, Pose) else None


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
