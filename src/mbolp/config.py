"""Load ``MasterConfig.json`` (UserTech, tag-group, and technology mappings)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pykuka.usertech import TechPackageError, TechPackageLoader
from pykuka.usertech.model import InlineForm, MotionInlineForm
from pymercedes.mb_olp import UserTechMaps, UserTechRow, load_usertech_maps

from mbolp.paths import Layout, default_layout

_VERSION_SUFFIX = re.compile(r"_\d+(?:\.\d+)*$")

SORTED_BUCKETS = ("Kuka", "MB", "NoProcCode", "NoDelivery")
DEFAULT_KUKA_MATCH = ("iiQKA", "iiQa")
DEFAULT_MB_MATCH = ("MB_",)
DEFAULT_NO_DELIVERY = ("MB_BaseProject",)
DEFAULT_ALIASES = {
    "MB_SPRiveting": "MB_SelfPierceRiveting",
    "MB_BlindRivetWeber": "MB_BlindRivetingWeber",
    "MB_FlowDrillFasten": "MB_FlowDrillFastening",
}


@dataclass(frozen=True, slots=True)
class SortRules:
    """How extract flattens UserTech packages into ``SortedUserTechs`` buckets."""

    kuka_match: tuple[str, ...] = DEFAULT_KUKA_MATCH
    mb_match: tuple[str, ...] = DEFAULT_MB_MATCH
    no_delivery: tuple[str, ...] = DEFAULT_NO_DELIVERY
    aliases: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ALIASES))

    def mapped_key(self, folder_key: str) -> str:
        """KOP folder name → MasterConfig ``UserTech`` key."""
        return self.aliases.get(folder_key, folder_key)


@dataclass(frozen=True, slots=True)
class PipelineOptions:
    """MasterConfig ``GlobalSettings`` switches that apply across steps."""

    include_user_xml_without_inline_commands: bool = False


def load_master_config(path: Path | str | None = None) -> UserTechMaps:
    """Load mapping rows from ``MasterConfig.json``."""
    config_path = Path(path) if path is not None else default_layout().config
    if not config_path.is_file():
        raise FileNotFoundError(f"MasterConfig not found: {config_path}")
    return load_usertech_maps(config_path)


def load_pipeline_options(path: Path | str | None = None) -> PipelineOptions:
    """Load MasterConfig global settings, or the built-in defaults."""
    config_path = Path(path) if path is not None else default_layout().config
    if not config_path.is_file():
        return PipelineOptions()
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return PipelineOptions()
    settings = raw.get("GlobalSettings") or raw.get("Settings")
    sources: list[Mapping[str, object]] = []
    if isinstance(settings, Mapping):
        sources.append(settings)
    sources.append(raw)
    value: object = None
    for source in sources:
        value = source.get("IncludeUserXmlWithoutInlineCommands")
        if value is None:
            value = source.get("include_user_xml_without_inline_commands")
        if value is not None:
            break
    return PipelineOptions(
        include_user_xml_without_inline_commands=_as_bool(value, False),
    )


def usertech_has_inline_commands(path: Path | str) -> bool:
    """True when the UserTech XML defines at least one teachable inline form."""
    xml = Path(path)
    loader = TechPackageLoader()
    if not loader.is_tech_package(xml):
        return False
    try:
        package = loader.load_file(xml)
    except (TechPackageError, OSError, ValueError):
        return False
    return any(
        isinstance(form, (InlineForm, MotionInlineForm))
        for form in package.iter_inline_forms()
    )


def load_sort_rules(path: Path | str | None = None) -> SortRules:
    """Load ``SortedUserTechs`` rules from MasterConfig, or the built-in defaults."""
    config_path = Path(path) if path is not None else default_layout().config
    if not config_path.is_file():
        return SortRules()
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return SortRules()
    section = raw.get("SortedUserTechs") or raw.get("SortRules") or {}
    if not isinstance(section, dict):
        return SortRules()
    aliases = dict(DEFAULT_ALIASES)
    raw_aliases = section.get("Aliases") or section.get("aliases") or {}
    if isinstance(raw_aliases, Mapping):
        for source, target in raw_aliases.items():
            key = str(source).strip()
            value = str(target).strip()
            if key and value:
                aliases[key] = value
    return SortRules(
        kuka_match=_string_tuple(
            section.get("KukaMatch") or section.get("kuka_match"),
            DEFAULT_KUKA_MATCH,
        ),
        mb_match=_string_tuple(
            section.get("MBMatch") or section.get("mb_match"),
            DEFAULT_MB_MATCH,
        ),
        no_delivery=_string_tuple(
            section.get("NoDelivery") or section.get("no_delivery"),
            DEFAULT_NO_DELIVERY,
        ),
        aliases=aliases,
    )


def usertech_key(folder_name: str) -> str:
    """Strip the trailing ``_x.y.z.w`` version from a KOP/UserTech folder name."""
    return _VERSION_SUFFIX.sub("", (folder_name or "").strip())


def usertech_version(folder_name: str) -> str:
    """Return the trailing ``x.y.z.w`` version, or empty when the name has none."""
    match = _VERSION_SUFFIX.search((folder_name or "").strip())
    if match is None:
        return ""
    return match.group(0).lstrip("_")


def process_usertechs(maps: UserTechMaps) -> set[str]:
    """UserTech keys that have at least one process code."""
    return {row.usertech for row in maps.rows if row.procs}


def nonprocess_usertechs(maps: UserTechMaps) -> set[str]:
    """UserTech keys listed in MasterConfig with no process code."""
    process = process_usertechs(maps)
    return {row.usertech for row in maps.rows if row.usertech not in process}


def package_has_process_code(
    folder_name: str,
    maps: UserTechMaps,
    rules: SortRules | None = None,
) -> bool:
    """True when the package (or its alias) has a process code in MasterConfig."""
    rules = rules or SortRules()
    key = usertech_key(folder_name)
    process = process_usertechs(maps)
    return key in process or rules.mapped_key(key) in process


def classify_usertech_bucket(
    folder_name: str,
    maps: UserTechMaps,
    rules: SortRules | None = None,
) -> str:
    """Return ``Kuka``, ``MB``, ``NoProcCode``, or ``NoDelivery`` for a package folder."""
    rules = rules or SortRules()
    key = usertech_key(folder_name)
    if _name_equals_any(key, rules.no_delivery):
        return "NoDelivery"
    has_proc = package_has_process_code(key, maps, rules)
    if has_proc and _contains_any(key, rules.kuka_match):
        return "Kuka"
    if has_proc and _contains_any(key, rules.mb_match):
        return "MB"
    return "NoProcCode"


def iter_package_folders(usertechs: Path) -> list[Path]:
    """Directories under ``usertechs`` that contain UserTech XML files."""
    if not usertechs.is_dir():
        return []
    folders: list[Path] = []
    for path in sorted(item for item in usertechs.rglob("*") if item.is_dir()):
        if any(
            child.is_file() and child.suffix.lower() == ".xml"
            for child in path.iterdir()
        ):
            folders.append(path)
    return folders


def iter_nonprocess_xmls(
    usertechs: Path,
    maps: UserTechMaps,
    *,
    include_unmapped: bool = True,
    rules: SortRules | None = None,
) -> list[Path]:
    """UserTech XML files that do not produce an ERTC ``Technology#*.xml``."""
    rules = rules or SortRules()
    listed_nonprocess = nonprocess_usertechs(maps)
    xmls: list[Path] = []
    for folder in iter_package_folders(usertechs):
        key = usertech_key(folder.name)
        if package_has_process_code(key, maps, rules):
            continue
        mapped = rules.mapped_key(key)
        listed = key in listed_nonprocess or mapped in listed_nonprocess
        if not listed and not include_unmapped:
            continue
        xmls.extend(sorted(folder.glob("*.xml")))
    return xmls


def mapping_rows_for(
    maps: UserTechMaps,
    usertech: str,
    rules: SortRules | None = None,
) -> tuple[UserTechRow, ...]:
    """Rows whose ``UserTech`` key matches ``usertech`` or its folder alias."""
    rules = rules or SortRules()
    keys = {usertech, rules.mapped_key(usertech)}
    return tuple(row for row in maps.rows if row.usertech in keys)


def ensure_layout_dirs(layout: Layout, *names: str) -> None:
    """Create selected layout folders. ``names`` are Layout field names."""
    fields: Iterable[str] = names or (
        "kops",
        "usertechs",
        "sorted_usertechs",
        "ertc",
        "sorted_ertc",
        "docs",
        "source",
        "xml_delivery",
    )
    for name in fields:
        path = getattr(layout, name)
        if isinstance(path, Path):
            path.mkdir(parents=True, exist_ok=True)


def _as_bool(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        folded = value.strip().casefold()
        if folded in {"1", "true", "yes", "on"}:
            return True
        if folded in {"0", "false", "no", "off"}:
            return False
    return default


def _string_tuple(value: object, default: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(value, list):
        return default
    items = tuple(str(item).strip() for item in value if str(item).strip())
    return items or default


def _contains_any(name: str, tokens: Iterable[str]) -> bool:
    folded = name.casefold()
    return any(token.casefold() in folded for token in tokens if token)


def _name_equals_any(name: str, tokens: Iterable[str]) -> bool:
    folded = name.casefold()
    return any(token.casefold() == folded for token in tokens if token)
