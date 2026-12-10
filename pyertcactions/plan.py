"""COM-free plan: ERTC ``Technology#*.xml`` files to V5 tasks, operations, and actions."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pymercedes.mb_olp.ertc_proc_xml import (
    ActionCommand,
    ErtcTechnologyConfig,
    ErtcTechnologyRepository,
)

from pyertcactions.names import exact_name, unique_name, v5_name

ACTION_VERSION = "1.0"
DEFAULT_MOVE_ACTION_TYPE = "DoubleMoveMechanism"
DEFAULT_DELAY_ACTION_TYPE = "Delay"
DEFAULT_MOVE_OLP_INFO = "OLPMoveAction"
DEFAULT_OLP_INFO = "OLPAction"

# LIN as its own token (Key_LIN_SPOT, LIN_MB_CL_Process) or a suffix (WeldLIN).
_LIN_TOKEN = re.compile(r"(?:^|[^A-Za-z0-9])LIN(?:[^A-Za-z0-9]|$)", re.IGNORECASE)
_LIN_SUFFIX = re.compile(r"[A-Za-z]LIN(?:[^A-Za-z]|$)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class PlannedAction:
    """One generic action to create under a V5 operation."""

    name: str
    action_type: str
    proc: str
    olp_info: str
    action_version: str = ACTION_VERSION
    action_icon: str = ""
    before_reference: bool = False


@dataclass(frozen=True, slots=True)
class PlannedOperation:
    """One V5 operation: optional robot motion, then a generic action."""

    name: str
    action: PlannedAction
    needs_robot_motion: bool
    is_lin_motion: bool = False


@dataclass(frozen=True, slots=True)
class PlannedTask:
    """One V5 RobotTask for one ERTC technology file."""

    name: str
    proc: str
    display_name: str | None
    source_path: Path | None
    operations: tuple[PlannedOperation, ...]


def tech_xmls_from_directory(
    folder: Path | str, *, recursive: bool = True
) -> tuple[PlannedTask, ...]:
    """Load every ``Technology#*.xml`` in ``folder`` and return the V5 creation plan."""
    repo = ErtcTechnologyRepository.from_directory(folder, recursive=recursive)
    return plan_from_repository(repo)


def plan_from_repository(repo: ErtcTechnologyRepository) -> tuple[PlannedTask, ...]:
    """One planned task per technology document, ordered by PROC."""
    configs = sorted(repo, key=lambda cfg: (cfg.proc or "").casefold())
    return tuple(plan_config(cfg) for cfg in configs)


def plan_config(config: ErtcTechnologyConfig) -> PlannedTask:
    """Map one ERTC technology document to a RobotTask of operations."""
    proc = (config.proc or "").strip() or "Unknown"
    used_names: set[str] = set()
    operations: list[PlannedOperation] = []
    for action in config.actions:
        action_proc = (action.proc or proc).strip() or proc
        for command in action.commands:
            operations.append(plan_command(command, action_proc, used_names))
    return PlannedTask(
        name=v5_name(proc, fallback="T"),
        proc=proc,
        display_name=config.display_name,
        source_path=config.source_path,
        operations=tuple(operations),
    )


def plan_command(
    command: ActionCommand,
    proc: str,
    used_operation_names: set[str],
) -> PlannedOperation:
    """Map one ``ActionCommand`` to an operation plus generic-action spec."""
    move = command.is_move_action
    action_type = (command.action_type or "").strip() or (
        DEFAULT_MOVE_ACTION_TYPE if move else DEFAULT_DELAY_ACTION_TYPE
    )
    olp_info = (command.olp_info or "").strip() or (
        DEFAULT_MOVE_OLP_INFO if move else DEFAULT_OLP_INFO
    )
    direction = (command.direction or "").strip().casefold()
    action_icon = (command.icon or "").strip()
    command_name = exact_name(command.name, fallback="Action")
    operation_name = unique_name(
        (command_name,),
        used_operation_names,
        fallback=command_name,
    )
    lin = move and any(
        is_lin_action_name(part)
        for part in (command.name, command.command_key, command.inline_form or "")
    )
    action = PlannedAction(
        name=command_name,
        action_type=action_type,
        proc=proc,
        olp_info=olp_info,
        action_version=ACTION_VERSION,
        action_icon=action_icon,
        before_reference=direction == "before",
    )
    return PlannedOperation(
        name=operation_name,
        action=action,
        needs_robot_motion=move,
        is_lin_motion=lin,
    )


def is_lin_action_name(name: str) -> bool:
    """True when ``name`` is a LIN motion (token ``LIN`` or suffix such as WeldLIN)."""
    text = (name or "").strip()
    if not text:
        return False
    if _LIN_TOKEN.search(text) is not None:
        return True
    return _LIN_SUFFIX.search(text) is not None


def summarize(tasks: Iterable[PlannedTask]) -> str:
    """Human-readable plan summary."""
    rows: list[str] = []
    for task in tasks:
        moves = sum(1 for op in task.operations if op.needs_robot_motion)
        label = task.display_name or task.proc
        src = task.source_path.name if task.source_path is not None else ""
        rows.append(
            f"{task.name:<12} PROC={task.proc:<8} "
            f"ops={len(task.operations):<3} motion={moves:<3} {label}  {src}"
        )
    return "\n".join(rows)
