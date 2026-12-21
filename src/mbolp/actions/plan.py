"""COM-free plan: ERTC ``Technology#*.xml`` files to V5 tasks, operations, and actions."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from pykuka.usertech import TechPackageError, TechPackageLoader
from pykuka.usertech.model import (
    TEACHABLE_INLINE_FORMS,
    Application,
    CustomMotionInlineForm,
    InlineForm,
    MotionInlineForm,
    ScopeInlineForm,
    TechPackage,
)
from pymercedes.mb_olp import UserTechMaps
from pymercedes.mb_olp.ertc_proc_xml import (
    ActionCommand,
    ErtcTechnologyConfig,
    ErtcTechnologyRepository,
)

from mbolp.actions.names import exact_name, unique_name, unique_v5_name, v5_name

ACTION_VERSION = "1.0"
DEFAULT_MOVE_ACTION_TYPE = "DoubleMoveMechanism"
DEFAULT_DELAY_ACTION_TYPE = "Delay"
DEFAULT_MOVE_OLP_INFO = "OLPMoveAction"
DEFAULT_OLP_INFO = "OLPAction"
DEFAULT_PROCESS_TASK_NAME = "{TagGroupName}_{TechnologyCode}"
_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
_TASK_NAME_FIELDS = {
    "taggroupname": "tag_group_name",
    "taggroup": "tag_group_name",
    "technologycode": "technology_code",
    "tk": "technology_code",
    "processcode": "process_code",
    "proc": "process_code",
}

# LIN as its own token (Key_LIN_SPOT, LIN_MB_CL_Process) or a suffix (WeldLIN).
_LIN_TOKEN = re.compile(r"(?:^|[^A-Za-z0-9])LIN(?:[^A-Za-z0-9]|$)", re.IGNORECASE)
_LIN_SUFFIX = re.compile(r"[A-Za-z]LIN(?:[^A-Za-z]|$)", re.IGNORECASE)
# CIRC / SCIRC as a token (Key_CIRC_SEAM) or a suffix (ArcMoveCIRC).
_CIRC_TOKEN = re.compile(r"(?:^|[^A-Za-z0-9])S?CIRC(?:[^A-Za-z0-9]|$)", re.IGNORECASE)
_CIRC_SUFFIX = re.compile(r"[A-Za-z]S?CIRC(?:[^A-Za-z]|$)", re.IGNORECASE)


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
    is_circ_motion: bool = False


@dataclass(frozen=True, slots=True)
class PlannedTask:
    """One V5 RobotTask for one ERTC technology file."""

    name: str
    proc: str
    display_name: str | None
    source_path: Path | None
    operations: tuple[PlannedOperation, ...]


def tech_xmls_from_directory(
    folder: Path | str,
    *,
    recursive: bool = True,
    maps: UserTechMaps | None = None,
    task_name: str | None = None,
) -> tuple[PlannedTask, ...]:
    """Load every ``Technology#*.xml`` in ``folder`` and return the V5 creation plan."""
    repo = ErtcTechnologyRepository.from_directory(folder, recursive=recursive)
    return plan_from_repository(repo, maps=maps, task_name=task_name)


def plan_from_repository(
    repo: ErtcTechnologyRepository,
    *,
    maps: UserTechMaps | None = None,
    task_name: str | None = None,
) -> tuple[PlannedTask, ...]:
    """One planned task per technology document, ordered by PROC."""
    configs = sorted(repo, key=lambda cfg: (cfg.proc or "").casefold())
    used: set[str] = set()
    tasks: list[PlannedTask] = []
    for cfg in configs:
        planned = plan_config(cfg, maps=maps, task_name=task_name)
        unique = unique_v5_name((planned.name,), used, fallback=planned.name)
        if unique != planned.name:
            planned = replace(planned, name=unique)
        tasks.append(planned)
    return tuple(tasks)


def plan_config(
    config: ErtcTechnologyConfig,
    *,
    maps: UserTechMaps | None = None,
    task_name: str | None = None,
) -> PlannedTask:
    """Map one ERTC technology document to a RobotTask of operations."""
    proc = (config.proc or "").strip() or "Unknown"
    used_names: set[str] = set()
    operations: list[PlannedOperation] = []
    for action in config.actions:
        action_proc = (action.proc or proc).strip() or proc
        for command in action.commands:
            operations.append(plan_command(command, action_proc, used_names))
    tag_group, technology_code = process_task_fields(proc, config=config, maps=maps)
    return PlannedTask(
        name=format_process_task_name(
            task_name,
            process_code=proc,
            tag_group_name=tag_group,
            technology_code=technology_code,
        ),
        proc=proc,
        display_name=config.display_name,
        source_path=config.source_path,
        operations=tuple(operations),
    )


def process_task_fields(
    proc: str,
    *,
    config: ErtcTechnologyConfig | None = None,
    maps: UserTechMaps | None = None,
) -> tuple[str | None, str | None]:
    """Tag-group name and technology code from Processes mapping, then the XML."""
    tag_group: str | None = None
    technology_code: str | None = None
    if maps is not None:
        for row in maps.rows:
            if proc in row.procs:
                tag_group = row.tag_group_name
                technology_code = row.tk
                break
    if not tag_group and config is not None:
        tag_group = config.display_name
    if not technology_code and config is not None:
        technology_code = config.tk
    return tag_group, technology_code


def format_process_task_name(
    pattern: str | None,
    *,
    process_code: str,
    tag_group_name: str | None = None,
    technology_code: str | None = None,
) -> str:
    """Build a V5-safe RobotTask name from ``Settings.V5Actions.TaskName``.

    Default pattern is ``{TagGroupName}_{TechnologyCode}``. Placeholders:
    ``TagGroupName`` / ``TagGroup``, ``TechnologyCode`` / ``TK``,
    ``ProcessCode`` / ``Proc``.
    """
    template = (pattern or "").strip() or DEFAULT_PROCESS_TASK_NAME
    values = {
        "tag_group_name": (tag_group_name or "").strip(),
        "technology_code": (technology_code or "").strip(),
        "process_code": (process_code or "").strip(),
    }

    def _replace(match: re.Match[str]) -> str:
        key = _TASK_NAME_FIELDS.get(
            match.group(1).strip().casefold().replace("_", "").replace("-", "")
        )
        if key is None:
            return match.group(0)
        return values.get(key, "")

    filled = _PLACEHOLDER.sub(_replace, template)
    if not filled.strip("._-"):
        return v5_name(process_code, fallback="T")
    return v5_name(filled, fallback="T")


def plan_usertech_xml(path: Path | str) -> PlannedTask | None:
    """Map one KUKA UserTech XML file to a RobotTask of inline-form actions.

    One operation and generic action per teachable inline form
    (``InlineForm``, ``MotionInlineForm``, or ``CustomMotionInlineForm``).
    Scope forms are skipped.
    """
    xml = Path(path)
    loader = TechPackageLoader()
    if not loader.is_tech_package(xml):
        return None
    try:
        package = loader.load_file(xml)
    except (TechPackageError, OSError, ValueError):
        return None
    return plan_usertech_package(package, source_path=xml)


def plan_usertech_package(
    package: TechPackage, *, source_path: Path | None = None
) -> PlannedTask | None:
    """Map a loaded UserTech package to a V5 task."""
    source = source_path or package.source_path
    used_names: set[str] = set()
    operations: list[PlannedOperation] = []
    proc = (source.stem if source is not None else package.name).strip() or "UserTech"
    for app in package.applications:
        for form in app.inline_forms:
            if isinstance(form, ScopeInlineForm):
                continue
            if isinstance(form, TEACHABLE_INLINE_FORMS):
                operations.append(plan_inline_form(form, app, proc, used_names))
    if not operations:
        return None
    return PlannedTask(
        name=v5_name(proc, fallback="T"),
        proc=proc,
        display_name=package.name or proc,
        source_path=source,
        operations=tuple(operations),
    )


def plan_inline_form(
    form: InlineForm | MotionInlineForm | CustomMotionInlineForm,
    app: Application,
    proc: str,
    used_operation_names: set[str],
) -> PlannedOperation:
    """Map one UserTech inline form to an operation plus generic-action spec."""
    move = isinstance(form, (MotionInlineForm, CustomMotionInlineForm))
    teach = _teach_name(form)
    command_name = exact_name(
        f"{app.key}.{teach}" if app.key else teach,
        fallback="Action",
    )
    operation_name = unique_name(
        (command_name,),
        used_operation_names,
        fallback=command_name,
    )
    icon = (form.inline_form_icon or "").strip()
    action = PlannedAction(
        name=command_name,
        action_type=DEFAULT_MOVE_ACTION_TYPE if move else DEFAULT_DELAY_ACTION_TYPE,
        proc=proc,
        olp_info=DEFAULT_MOVE_OLP_INFO if move else DEFAULT_OLP_INFO,
        action_version=ACTION_VERSION,
        action_icon=icon,
        before_reference=False,
    )
    circ = move and _form_is_circ(form)
    return PlannedOperation(
        name=operation_name,
        action=action,
        needs_robot_motion=move,
        is_lin_motion=move and not circ and _form_is_lin(form),
        is_circ_motion=circ,
    )


def _teach_name(form: InlineForm | MotionInlineForm | CustomMotionInlineForm) -> str:
    if isinstance(form, MotionInlineForm):
        return (form.display_name or form.key or "").strip() or form.key
    return (form.name or form.key or "").strip() or form.key


def _form_motion_tokens(
    form: InlineForm | MotionInlineForm | CustomMotionInlineForm,
) -> list[str]:
    if isinstance(form, MotionInlineForm):
        tokens = [form.default_motion_type or "", form.key, form.display_name or ""]
        tokens.extend(motion.motion_type or "" for motion in form.motions)
        return tokens
    if isinstance(form, CustomMotionInlineForm):
        return [form.key, form.name or "", form.display_text or ""]
    return [form.key, form.name or ""]


def _form_is_lin(
    form: InlineForm | MotionInlineForm | CustomMotionInlineForm,
) -> bool:
    if not isinstance(form, (MotionInlineForm, CustomMotionInlineForm)):
        return False
    return any(
        is_lin_action_name(token) or token.casefold() == "lin"
        for token in _form_motion_tokens(form)
    )


def _form_is_circ(
    form: InlineForm | MotionInlineForm | CustomMotionInlineForm,
) -> bool:
    if not isinstance(form, (MotionInlineForm, CustomMotionInlineForm)):
        return False
    return any(
        is_circ_action_name(token) or token.casefold() in {"circ", "scirc"}
        for token in _form_motion_tokens(form)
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
    parts = (command.name, command.command_key, command.inline_form or "")
    circ = move and any(is_circ_action_name(part) for part in parts)
    lin = move and not circ and any(is_lin_action_name(part) for part in parts)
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
        is_circ_motion=circ,
    )


def is_lin_action_name(name: str) -> bool:
    """True when ``name`` is a LIN motion (token ``LIN`` or suffix such as WeldLIN)."""
    text = (name or "").strip()
    if not text:
        return False
    if _LIN_TOKEN.search(text) is not None:
        return True
    return _LIN_SUFFIX.search(text) is not None


def is_circ_action_name(name: str) -> bool:
    """True when ``name`` is a CIRC motion (token ``CIRC``/``SCIRC`` or suffix)."""
    text = (name or "").strip()
    if not text:
        return False
    if _CIRC_TOKEN.search(text) is not None:
        return True
    return _CIRC_SUFFIX.search(text) is not None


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
