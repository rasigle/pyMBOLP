"""Summaries of process Technology XML and non-process UserTech XML."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from pykuka.usertech import TechPackageError, TechPackageLoader
from pykuka.usertech.model import (
    CustomMotionInlineForm,
    InlineForm,
    MotionInlineForm,
    ScopeInlineForm,
)
from pymercedes.mb_olp import UserTechMaps
from pymercedes.mb_olp.ertc_proc_xml import (
    ErtcTechnologyConfig,
    ErtcTechnologyError,
)

from mbolp.config import (
    SortRules,
    classify_usertech_bucket,
    mapping_rows_for,
    usertech_key,
    usertech_version,
)

logger = logging.getLogger(__name__)

KIND_PROCESS = "process"
KIND_NONPROCESS = "nonprocess"


@dataclass(frozen=True, slots=True)
class CommandRow:
    """One ActionCommand (process) or teachable inline form (non-process)."""

    name: str
    inline_form: str = ""
    form_kind: str = ""
    action_type: str = ""
    olp_info: str = ""
    icon: str = ""
    direction: str = ""
    time: str = ""
    process: str = ""
    application: str = ""
    motion_type: str = ""
    key: str = ""


@dataclass(frozen=True, slots=True)
class TechSummary:
    """One process Technology XML file or one non-process UserTech XML file."""

    title: str
    package: str
    kind: str
    source_path: Path
    procs: tuple[str, ...] = ()
    tk: str = ""
    icon: str = ""
    tag_groups: tuple[str, ...] = ()
    bucket: str = ""
    package_folder: str = ""
    package_version: str = ""
    commands: tuple[CommandRow, ...] = ()

    @property
    def source_name(self) -> str:
        return self.source_path.name

    @property
    def proc_text(self) -> str:
        return ", ".join(self.procs)

    @property
    def tag_group_text(self) -> str:
        return ", ".join(self.tag_groups)


def summarize_process_xml(
    path: Path,
    maps: UserTechMaps | None = None,
    rules: SortRules | None = None,
) -> TechSummary:
    """Build a summary of one ERTC ``Technology#*.xml`` file."""
    rules = rules or SortRules()
    folder_name = path.parent.name
    package = usertech_key(folder_name)
    version = usertech_version(folder_name)
    try:
        config = ErtcTechnologyConfig.read_from_file(path)
    except (OSError, ValueError, ET.ParseError, ErtcTechnologyError) as exc:
        logger.warning("Could not read process XML %s: %s", path, exc)
        return TechSummary(
            title=path.stem,
            package=package,
            kind=KIND_PROCESS,
            source_path=path,
            bucket=_bucket(package, maps, rules, xml_name=path.name),
            package_folder=folder_name,
            package_version=version,
        )
    procs = tuple(proc for proc in config.procs() if proc)
    tk = (config.tk or "").strip()
    display = (config.display_name or "").strip() or (procs[0] if procs else path.stem)
    tag_groups = tuple(
        (group.display_name or group.name or "").strip()
        for group in config.tag_groups
        if (group.display_name or group.name or "").strip()
    )
    commands: list[CommandRow] = []
    icons: list[str] = []
    for action in config.actions:
        action_tk = (action.tk or "").strip()
        if action_tk and not tk:
            tk = action_tk
        for command in action.commands:
            icon = (command.icon or "").strip()
            if icon:
                icons.append(icon)
            commands.append(
                CommandRow(
                    name=command.name,
                    inline_form=(command.inline_form or "").strip(),
                    form_kind="ActionCommand",
                    action_type=(command.action_type or "").strip(),
                    olp_info=(command.olp_info or "").strip(),
                    icon=icon,
                    direction=(command.direction or "").strip(),
                    time=(command.time or "").strip(),
                    process=(command.process or "").strip(),
                    key=command.command_key,
                )
            )
    mapped_package, mapped_tk, mapped_icon, mapped_tags = _mapping_meta(
        package, maps, rules, procs
    )
    if mapped_package:
        package = mapped_package
    return TechSummary(
        title=display,
        package=package,
        kind=KIND_PROCESS,
        source_path=path,
        procs=procs,
        tk=tk or mapped_tk,
        icon=(icons[0] if icons else mapped_icon),
        tag_groups=tag_groups or mapped_tags,
        bucket=_bucket(package, maps, rules, xml_name=path.name),
        package_folder=folder_name,
        package_version=version,
        commands=tuple(commands),
    )


def summarize_usertech_xml(
    path: Path,
    maps: UserTechMaps | None = None,
    rules: SortRules | None = None,
) -> TechSummary:
    """Build a summary of one KUKA UserTech XML file."""
    rules = rules or SortRules()
    folder_name = path.parent.name
    package = usertech_key(folder_name)
    version = usertech_version(folder_name)
    proc = path.stem.strip() or package
    mapped_package, mapped_tk, mapped_icon, mapped_tags = _mapping_meta(
        package, maps, rules, ()
    )
    if mapped_package:
        package = mapped_package
    bucket = _bucket(package, maps, rules, xml_name=path.name)
    loader = TechPackageLoader()
    if not loader.is_tech_package(path):
        return TechSummary(
            title=path.stem,
            package=package,
            kind=KIND_NONPROCESS,
            source_path=path,
            procs=(proc,),
            tk=mapped_tk,
            icon=mapped_icon,
            tag_groups=mapped_tags,
            bucket=bucket,
            package_folder=folder_name,
            package_version=version,
        )
    try:
        package_xml = loader.load_file(path)
    except (TechPackageError, OSError, ValueError) as exc:
        logger.warning("Could not read UserTech XML %s: %s", path, exc)
        return TechSummary(
            title=path.stem,
            package=package,
            kind=KIND_NONPROCESS,
            source_path=path,
            procs=(proc,),
            tk=mapped_tk,
            icon=mapped_icon,
            tag_groups=mapped_tags,
            bucket=bucket,
            package_folder=folder_name,
            package_version=version,
        )
    commands: list[CommandRow] = []
    for app in package_xml.applications:
        for form in app.inline_forms:
            if isinstance(form, ScopeInlineForm):
                continue
            if isinstance(form, MotionInlineForm):
                teach = (form.display_name or form.key or "").strip() or form.key
                motion = (form.default_motion_type or "").strip()
                if not motion and form.motions:
                    motion = ", ".join(
                        (item.motion_type or "").strip()
                        for item in form.motions
                        if (item.motion_type or "").strip()
                    )
                name = f"{app.key}.{teach}" if app.key else teach
                commands.append(
                    CommandRow(
                        name=name,
                        inline_form=teach,
                        form_kind="MotionInlineForm",
                        action_type="DoubleMoveMechanism",
                        olp_info="OLPMoveAction",
                        icon=(form.inline_form_icon or "").strip(),
                        application=app.key,
                        motion_type=motion,
                        key=form.key,
                    )
                )
            elif isinstance(form, CustomMotionInlineForm):
                teach = (form.name or form.key or "").strip() or form.key
                name = f"{app.key}.{teach}" if app.key else teach
                commands.append(
                    CommandRow(
                        name=name,
                        inline_form=teach,
                        form_kind="CustomMotionInlineForm",
                        action_type="DoubleMoveMechanism",
                        olp_info="OLPMoveAction",
                        icon=(form.inline_form_icon or "").strip(),
                        application=app.key,
                        key=form.key,
                    )
                )
            elif isinstance(form, InlineForm):
                teach = (form.name or form.key or "").strip() or form.key
                name = f"{app.key}.{teach}" if app.key else teach
                commands.append(
                    CommandRow(
                        name=name,
                        inline_form=teach,
                        form_kind="InlineForm",
                        action_type="Delay",
                        olp_info="OLPAction",
                        icon=(form.inline_form_icon or "").strip(),
                        application=app.key,
                        key=form.key,
                    )
                )
    title = (package_xml.name or "").strip() or path.stem
    return TechSummary(
        title=title,
        package=package,
        kind=KIND_NONPROCESS,
        source_path=path,
        procs=(proc,),
        tk=mapped_tk,
        icon=mapped_icon or _first_icon(commands),
        tag_groups=mapped_tags,
        bucket=bucket,
        package_folder=folder_name,
        package_version=version,
        commands=tuple(commands),
    )


def collect_process_summaries(
    paths: tuple[Path, ...] | list[Path],
    maps: UserTechMaps | None = None,
    rules: SortRules | None = None,
) -> tuple[TechSummary, ...]:
    rules = rules or SortRules()
    return tuple(summarize_process_xml(path, maps, rules) for path in paths)


def collect_nonprocess_summaries(
    paths: tuple[Path, ...] | list[Path],
    maps: UserTechMaps | None = None,
    rules: SortRules | None = None,
) -> tuple[TechSummary, ...]:
    rules = rules or SortRules()
    return tuple(summarize_usertech_xml(path, maps, rules) for path in paths)


def _bucket(
    package: str,
    maps: UserTechMaps | None,
    rules: SortRules,
    xml_name: str | None = None,
) -> str:
    if maps is None or not package:
        return ""
    return classify_usertech_bucket(package, maps, rules, xml_name=xml_name)


def _mapping_meta(
    package: str,
    maps: UserTechMaps | None,
    rules: SortRules,
    procs: tuple[str, ...],
) -> tuple[str, str, str, tuple[str, ...]]:
    if maps is None:
        return "", "", "", ()
    rows = mapping_rows_for(maps, package, rules)
    if not rows and procs:
        for row in maps.rows:
            if any(proc in row.procs for proc in procs):
                rows = (row,)
                break
    if not rows:
        return "", "", "", ()
    mapped_package = rows[0].usertech
    tk = next((row.tk or "" for row in rows if row.tk), "")
    icon = next((row.icon or "" for row in rows if row.icon), "")
    tags = tuple(
        dict.fromkeys(
            (row.tag_group_name or "").strip()
            for row in rows
            if (row.tag_group_name or "").strip()
        )
    )
    return mapped_package, tk, icon, tags


def _first_icon(commands: list[CommandRow]) -> str:
    for command in commands:
        if command.icon:
            return command.icon
    return ""
