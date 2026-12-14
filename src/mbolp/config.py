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
from pymercedes.mb_olp.converter.converter import (
    DEFAULT_ICON,
    DEFAULT_POINT_GAP,
    DEFAULT_UDF_TYPE,
)

from mbolp.paths import Layout, default_layout, read_config_dict, settings_section

_VERSION_SUFFIX = re.compile(r"_\d+(?:\.\d+)*$")
_BUILD_STEP_ORDER = (
    "extract",
    "convert",
    "source",
    "v5-process",
    "v5-nonprocess",
    "docs",
)
_BUILD_STEP_KEYS = {
    "extract": ("Extract", "extract"),
    "convert": ("Convert", "convert"),
    "source": ("Source", "source"),
    "docs": ("Docs", "docs"),
    "v5-process": ("V5Process", "V5-Process", "v5-process", "v5_process"),
    "v5-nonprocess": (
        "V5Nonprocess",
        "V5NonProcess",
        "V5-Nonprocess",
        "v5-nonprocess",
        "v5_nonprocess",
    ),
}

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
class KopExtractionSettings:
    """MasterConfig ``Settings.KopExtraction`` switches that apply across steps."""

    include_user_xml_without_inline_commands: bool = False


PipelineOptions = KopExtractionSettings


@dataclass(frozen=True, slots=True)
class ConversionSettings:
    """MasterConfig ``Settings.TechnologyConversion`` knobs.

    ``default_udf_type`` comes from ``Point.UdfType`` (fallback
    ``DefaultUdfType``). ``default_point_gap`` comes from ``Curve.PointGap``
    (fallback ``DefaultPointGap``). ``cgr_folder`` is the directory GeoFile
    paths are resolved against (``CGRFolder``, fallback ``Pathtofasteners``).
    """

    require_process_code: bool = True
    kfdx_folder: str | None = None
    cgr_folder: str | None = None
    default_point_gap: str = DEFAULT_POINT_GAP
    default_icon: str | None = DEFAULT_ICON
    default_udf_type: str = DEFAULT_UDF_TYPE


@dataclass(frozen=True, slots=True)
class BuildSettings:
    """MasterConfig ``Settings.Build`` step switches for ``python -m mbolp build``."""

    extract: bool = True
    convert: bool = True
    source: bool = True
    docs: bool = True
    v5_process: bool = False
    v5_nonprocess: bool = False

    @property
    def steps(self) -> tuple[str, ...]:
        """Enabled steps in pipeline order."""
        flags = {
            "extract": self.extract,
            "convert": self.convert,
            "source": self.source,
            "v5-process": self.v5_process,
            "v5-nonprocess": self.v5_nonprocess,
            "docs": self.docs,
        }
        return tuple(name for name in _BUILD_STEP_ORDER if flags[name])


DEFAULT_BUILD_STEPS = BuildSettings().steps


@dataclass(frozen=True, slots=True)
class V5ActionSettings:
    """MasterConfig ``Settings.V5Actions`` knobs for optional DELMIA steps."""

    include_v5: bool = False
    existing_task: str = "keep"


@dataclass(frozen=True, slots=True)
class DocumentationSettings:
    """MasterConfig ``Settings.Documentation`` knobs for the docs step."""

    write_powerpoint: bool = True


@dataclass(frozen=True, slots=True)
class Settings:
    """MasterConfig ``Settings`` object (folders stay on :class:`Layout`)."""

    kop_extraction: KopExtractionSettings = field(default_factory=KopExtractionSettings)
    technology_conversion: ConversionSettings = field(
        default_factory=ConversionSettings
    )
    build: BuildSettings = field(default_factory=BuildSettings)
    v5_actions: V5ActionSettings = field(default_factory=V5ActionSettings)
    documentation: DocumentationSettings = field(default_factory=DocumentationSettings)


def load_master_config(path: Path | str | None = None) -> UserTechMaps:
    """Load mapping rows from ``MasterConfig.json``."""
    config_path = Path(path) if path is not None else default_layout().config
    if not config_path.is_file():
        raise FileNotFoundError(f"MasterConfig not found: {config_path}")
    return load_usertech_maps(config_path)


def load_settings(path: Path | str | None = None) -> Settings:
    """Load MasterConfig ``Settings``, or the built-in defaults."""
    defaults = Settings()
    config_path = Path(path) if path is not None else default_layout().config
    if not config_path.is_file():
        return defaults
    raw = read_config_dict(config_path)
    if not raw:
        return defaults
    extraction = settings_section(
        raw, "KopExtraction", "KopExtractionSettings", "GlobalSettings"
    )
    if not extraction:
        legacy = raw.get("Settings")
        if isinstance(legacy, Mapping) and (
            "IncludeUserXmlWithoutInlineCommands" in legacy
            or "include_user_xml_without_inline_commands" in legacy
        ):
            extraction = legacy
    conversion = settings_section(
        raw, "TechnologyConversion", "ConversionSettings", "ConvertSettings"
    )
    build = settings_section(raw, "Build", "BuildSettings")
    v5 = settings_section(raw, "V5Actions")
    docs = settings_section(raw, "Documentation")
    include_xml = _first_mapping_value(
        extraction,
        "IncludeUserXmlWithoutInlineCommands",
        "include_user_xml_without_inline_commands",
    )
    if include_xml is None:
        include_xml = _first_mapping_value(
            raw,
            "IncludeUserXmlWithoutInlineCommands",
            "include_user_xml_without_inline_commands",
        )
    existing = _optional_str(
        _first_mapping_value(v5, "ExistingTask", "existing_task") if v5 else None,
        None,
    )
    if existing is None:
        existing = _optional_str(
            _first_mapping_value(build, "ExistingTask", "existing_task"),
            defaults.v5_actions.existing_task,
        )
    write_ppt = _first_mapping_value(docs, "WritePowerPoint", "write_powerpoint")
    if write_ppt is None:
        write_ppt = _first_mapping_value(build, "WritePowerPoint", "write_powerpoint")
    include_v5 = _first_mapping_value(v5, "IncludeV5", "include_v5")
    if include_v5 is None:
        include_v5 = _first_mapping_value(build, "IncludeV5", "include_v5")
    icon = _optional_str(
        _first_mapping_value(conversion, "DefaultIcon", "default_icon"),
        defaults.technology_conversion.default_icon,
    )
    point = _mapping_child(conversion, "Point", "point")
    curve = _mapping_child(conversion, "Curve", "curve")
    udf = _optional_str(_first_mapping_value(point, "UdfType", "udf_type"))
    if udf is None:
        udf = _string_value(
            _first_mapping_value(conversion, "DefaultUdfType", "default_udf_type"),
            defaults.technology_conversion.default_udf_type,
        )
    gap = _optional_str(
        _first_mapping_value(curve, "PointGap", "point_gap", "DefaultPointGap")
    )
    if gap is None:
        gap = _string_value(
            _first_mapping_value(conversion, "DefaultPointGap", "default_point_gap"),
            defaults.technology_conversion.default_point_gap,
        )
    return Settings(
        kop_extraction=KopExtractionSettings(
            include_user_xml_without_inline_commands=_as_bool(include_xml, False),
        ),
        technology_conversion=ConversionSettings(
            require_process_code=_as_bool(
                _first_mapping_value(
                    conversion, "RequireProcessCode", "require_process_code"
                ),
                defaults.technology_conversion.require_process_code,
            ),
            kfdx_folder=_optional_str(
                _first_mapping_value(conversion, "KfdxFolder", "kfdx_folder")
            ),
            cgr_folder=_optional_str(
                _first_mapping_value(
                    conversion,
                    "CGRFolder",
                    "CgrFolder",
                    "cgr_folder",
                    "PathToFasteners",
                    "Pathtofasteners",
                )
            ),
            default_point_gap=gap,
            default_icon=(
                icon
                if icon is not None
                else defaults.technology_conversion.default_icon
            ),
            default_udf_type=udf,
        ),
        build=_parse_build_settings(build, include_v5=_as_bool(include_v5, False)),
        v5_actions=V5ActionSettings(
            include_v5=_as_bool(include_v5, defaults.v5_actions.include_v5),
            existing_task=existing or defaults.v5_actions.existing_task,
        ),
        documentation=DocumentationSettings(
            write_powerpoint=_as_bool(
                write_ppt, defaults.documentation.write_powerpoint
            ),
        ),
    )


def load_pipeline_options(path: Path | str | None = None) -> KopExtractionSettings:
    """Load ``Settings.KopExtraction``, or the built-in defaults."""
    return load_settings(path).kop_extraction


def load_conversion_settings(
    path: Path | str | None = None,
) -> ConversionSettings:
    """Load ``Settings.TechnologyConversion``, or the built-in defaults."""
    return load_settings(path).technology_conversion


def load_build_settings(path: Path | str | None = None) -> BuildSettings:
    """Load ``Settings.Build``, or the built-in defaults."""
    return load_settings(path).build


def _parse_build_settings(
    build: Mapping[str, object], *, include_v5: bool
) -> BuildSettings:
    defaults = BuildSettings()
    return BuildSettings(
        extract=_step_flag(build, "extract", defaults.extract),
        convert=_step_flag(build, "convert", defaults.convert),
        source=_step_flag(build, "source", defaults.source),
        docs=_step_flag(build, "docs", defaults.docs),
        v5_process=_step_flag(
            build, "v5-process", defaults.v5_process, include_v5=include_v5
        ),
        v5_nonprocess=_step_flag(
            build, "v5-nonprocess", defaults.v5_nonprocess, include_v5=include_v5
        ),
    )


def _step_flag(
    build: Mapping[str, object],
    step: str,
    default: bool,
    *,
    include_v5: bool = False,
) -> bool:
    raw = _first_mapping_value(build, *_BUILD_STEP_KEYS[step])
    if raw is None:
        return True if include_v5 and step.startswith("v5-") else default
    return _as_bool(raw, default)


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
    """Load ``KukaUserTechSorting`` rules from MasterConfig, or the built-in defaults."""
    config_path = Path(path) if path is not None else default_layout().config
    if not config_path.is_file():
        return SortRules()
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return SortRules()
    section = (
        raw.get("KukaUserTechSorting")
        or raw.get("SortedUserTechs")
        or raw.get("SortRules")
        or {}
    )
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


def _mapping_child(source: Mapping[str, object], *keys: str) -> Mapping[str, object]:
    for key in keys:
        value = source.get(key)
        if isinstance(value, Mapping):
            return value
    return {}


def _first_mapping_value(source: Mapping[str, object], *keys: str) -> object:
    for key in keys:
        if key in source:
            return source[key]
    return None


def _optional_str(value: object, default: str | None = None) -> str | None:
    if value is None:
        return default
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, int):
        text = str(value)
    elif isinstance(value, float):
        text = str(int(value)) if value.is_integer() else format(value, "g")
    else:
        text = str(value).strip()
    return text or default


def _string_value(value: object, default: str) -> str:
    text = _optional_str(value)
    return text if text is not None else default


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
