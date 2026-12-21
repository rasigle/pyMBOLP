"""Load ``MasterConfig.json`` (UserTech, tag-group, and technology mappings)."""

from __future__ import annotations

import logging
import shutil
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pykuka.usertech import (
    has_teachable_inline_forms,
    iter_extracted_package_folders,
    package_name_from_folder,
    package_version_from_folder,
)
from pymercedes.mb_olp import UserTechMaps, load_usertech_maps
from pymercedes.mb_olp.converter.converter import (
    DEFAULT_ICON,
    DEFAULT_POINT_GAP,
    DEFAULT_UDF_TYPE,
)
from pymercedes.mb_olp.sorting import (  # noqa: F401
    SORTED_BUCKETS,
    SortRules,
    classify_usertech_bucket,
    iter_nonprocess_xmls,
    mapping_rows_for,
    nonprocess_usertechs,
    process_usertechs,
)
from pymercedes.mb_olp.sorting import load_sort_rules as load_usertech_sort_rules

from mbolp.paths import (
    Layout,
    default_layout,
    read_config_dict,
    repo_root,
    settings_section,
)

DEFAULT_TECHNOLOGY_COMMENT_DATE_FORMAT = "%Y.%m.%d"
_BUILD_STEP_ORDER = (
    "extract",
    "convert",
    "source",
    "v5-process",
    "v5-nonprocess",
    "v5-download-process",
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
    "v5-download-process": (
        "V5DownloadProcess",
        "V5-Download-Process",
        "v5-download-process",
        "v5_download_process",
    ),
}
DEFAULT_PROCESS_TASK_NAME = "{TagGroupName}_{TechnologyCode}"
LAYOUT_OUTPUT_FIELDS = (
    "usertechs",
    "sorted_usertechs",
    "ertc",
    "sorted_ertc",
    "docs",
    "source",
    "xml_delivery",
    "v5_process_actions",
)
_STEP_OUTPUT_FIELDS = {
    "extract": ("usertechs", "sorted_usertechs"),
    "convert": ("ertc", "sorted_ertc"),
    "source": ("source",),
    "docs": ("docs",),
    "v5-process": (),
    "v5-nonprocess": (),
    "v5-download-process": ("v5_process_actions",),
}

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class KopExtractionSettings:
    """MasterConfig ``Settings.KopExtraction`` switches that apply across steps."""

    include_user_xml_without_inline_commands: bool = False


PipelineOptions = KopExtractionSettings


KfdxFolderSpec = str | dict[str, str] | None
KFDX_FOLDER_PACKAGE_TOKENS = frozenset({"package", "source", "parent", "inferred"})
KFDX_FOLDER_SORTED_TOKENS = frozenset({"sorted", "bucket"})


@dataclass(frozen=True, slots=True)
class ConversionSettings:
    """MasterConfig ``Settings.TechnologyConversion`` knobs.

    ``default_udf_type`` comes from ``Point.UdfType`` (fallback
    ``DefaultUdfType``). ``default_point_gap`` comes from ``Curve.PointGap``
    (fallback ``DefaultPointGap``). ``cgr_folder`` is the directory GeoFile
    paths are resolved against (``CGRFolder``, fallback ``Pathtofasteners``).
    ``kfdx_folder`` is the parent folder written on ``ActionCommand.kfdxFile``:
    omitted / ``package`` keeps the versioned package folder, ``sorted`` uses
    the ``Kuka`` / ``MB`` sort buckets, a string is a global prefix, and an
    object maps those buckets to prefixes.
    ``comment`` is the XML comment written as the first child of ``<Root>``.
    Placeholders such as ``{Date}`` and ``{DailyBundle}`` are filled at
    convert time. Omit or leave empty to write no comment.
    ``comment_date_format`` is strftime for ``{Date}`` (default ``%Y.%m.%d``).
    ``comment_values`` overlays extra placeholder names.
    """

    require_process_code: bool = True
    kfdx_folder: KfdxFolderSpec = None
    cgr_folder: str | None = None
    default_point_gap: str = DEFAULT_POINT_GAP
    default_icon: str | None = DEFAULT_ICON
    default_udf_type: str = DEFAULT_UDF_TYPE
    comment: str | None = None
    comment_date_format: str = DEFAULT_TECHNOLOGY_COMMENT_DATE_FORMAT
    comment_values: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BuildSettings:
    """MasterConfig ``Settings.Build`` step switches for ``python -m mbolp build``."""

    extract: bool = True
    convert: bool = True
    source: bool = True
    docs: bool = True
    v5_process: bool = False
    v5_nonprocess: bool = False
    v5_download_process: bool = False
    clean: bool = False

    @property
    def steps(self) -> tuple[str, ...]:
        """Enabled steps in pipeline order."""
        flags = {
            "extract": self.extract,
            "convert": self.convert,
            "source": self.source,
            "v5-process": self.v5_process,
            "v5-nonprocess": self.v5_nonprocess,
            "v5-download-process": self.v5_download_process,
            "docs": self.docs,
        }
        return tuple(name for name in _BUILD_STEP_ORDER if flags[name])


DEFAULT_BUILD_STEPS = BuildSettings().steps


@dataclass(frozen=True, slots=True)
class V5ActionSettings:
    """MasterConfig ``Settings.V5Actions`` knobs for optional DELMIA steps."""

    include_v5: bool = False
    existing_task: str = "keep"
    task_name: str = DEFAULT_PROCESS_TASK_NAME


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


def _config_path(path: Path | str | None = None) -> Path:
    """Resolve MasterConfig, falling back to the checkout for a relative path."""
    if path is None:
        return default_layout().config
    config_path = Path(path)
    if config_path.is_file():
        return config_path
    if config_path.is_absolute():
        return config_path
    cwd_path = Path.cwd() / config_path
    if cwd_path.is_file():
        return cwd_path
    checkout = repo_root() / config_path
    if checkout.is_file():
        return checkout
    return cwd_path


def load_master_config(path: Path | str | None = None) -> UserTechMaps:
    """Load mapping rows from ``MasterConfig.json``."""
    config_path = _config_path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"MasterConfig not found: {config_path}")
    return load_usertech_maps(config_path)


def load_settings(path: Path | str | None = None) -> Settings:
    """Load MasterConfig ``Settings``, or the built-in defaults."""
    defaults = Settings()
    config_path = _config_path(path)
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
    comment, comment_date_format, comment_values = _parse_comment(conversion)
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
            kfdx_folder=_parse_kfdx_folder(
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
            comment=comment,
            comment_date_format=comment_date_format,
            comment_values=comment_values,
        ),
        build=_parse_build_settings(build, include_v5=_as_bool(include_v5, False)),
        v5_actions=V5ActionSettings(
            include_v5=_as_bool(include_v5, defaults.v5_actions.include_v5),
            existing_task=existing or defaults.v5_actions.existing_task,
            task_name=_string_value(
                (
                    _first_mapping_value(v5, "TaskName", "task_name", "ProcessTaskName")
                    if v5
                    else None
                ),
                defaults.v5_actions.task_name,
            ),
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


def kfdx_folder_is_per_package(spec: KfdxFolderSpec) -> bool:
    """True when ``kfdxFile`` must be resolved from the package sort bucket."""
    if isinstance(spec, Mapping):
        return True
    if spec is None:
        return False
    return spec.strip().casefold() in KFDX_FOLDER_SORTED_TOKENS


def converter_kfdx_folder(spec: KfdxFolderSpec) -> str | None:
    """Single prefix passed to ``KukaToErtcConverter``, or ``None``.

    ``None`` means infer from the package folder, or resolve per package when
    :func:`kfdx_folder_is_per_package` is true.
    """
    if spec is None or isinstance(spec, Mapping):
        return None
    folded = spec.strip().casefold()
    if folded in KFDX_FOLDER_PACKAGE_TOKENS or folded in KFDX_FOLDER_SORTED_TOKENS:
        return None
    return spec


def resolve_kfdx_folder(
    folder_name: str,
    spec: KfdxFolderSpec,
    maps: UserTechMaps | None = None,
    rules: SortRules | None = None,
    *,
    xml_name: str | None = None,
) -> str | None:
    """Return the ``kfdxFile`` parent folder, or ``None`` to infer it.

    ``None`` / ``package`` keeps the versioned package folder
    (``MB_BlindRivetWeber_9.0.2.21``). ``sorted`` uses the sort bucket
    (``MB``, ``Kuka``). A string is a global prefix. A mapping looks up the
    bucket; a missing key or ``package`` value falls back to the package
    folder.
    """
    if spec is None:
        return None
    if isinstance(spec, Mapping):
        bucket = classify_usertech_bucket(
            folder_name, maps or UserTechMaps(), rules, xml_name=xml_name
        )
        raw = _mapping_get_ci(spec, bucket)
        if raw is None:
            return None
        return _kfdx_token_or_folder(raw, bucket)
    return _kfdx_token_or_folder(
        spec,
        classify_usertech_bucket(
            folder_name, maps or UserTechMaps(), rules, xml_name=xml_name
        ),
    )


def resolve_kfdx_folder_for_package(
    package: Any,
    spec: KfdxFolderSpec,
    maps: UserTechMaps | None = None,
    rules: SortRules | None = None,
) -> str | None:
    """:func:`resolve_kfdx_folder` using a loaded KUKA ``TechPackage``."""
    folder_name, xml_name = _tech_package_location(package)
    return resolve_kfdx_folder(folder_name, spec, maps, rules, xml_name=xml_name)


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
        v5_download_process=_step_flag(
            build,
            "v5-download-process",
            defaults.v5_download_process,
            include_v5=include_v5,
        ),
        clean=_as_bool(_first_mapping_value(build, "Clean", "clean"), defaults.clean),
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


usertech_has_inline_commands = has_teachable_inline_forms
iter_package_folders = iter_extracted_package_folders
usertech_key = package_name_from_folder
usertech_version = package_version_from_folder


def load_sort_rules(path: Path | str | None = None) -> SortRules:
    """Load ``KukaUserTechSorting`` rules from MasterConfig, or the built-in defaults."""
    return load_usertech_sort_rules(_config_path(path))


def ensure_layout_dirs(layout: Layout, *names: str) -> None:
    """Create selected layout folders. ``names`` are Layout field names."""
    fields: Iterable[str] = names or LAYOUT_OUTPUT_FIELDS
    for name in fields:
        path = getattr(layout, name)
        if isinstance(path, Path):
            path.mkdir(parents=True, exist_ok=True)


def output_fields_for_steps(steps: Iterable[str]) -> tuple[str, ...]:
    """Layout field names written by ``steps``, in :data:`LAYOUT_OUTPUT_FIELDS` order."""
    wanted: set[str] = set()
    for step in steps:
        wanted.update(_STEP_OUTPUT_FIELDS.get(str(step).strip().casefold(), ()))
    return tuple(name for name in LAYOUT_OUTPUT_FIELDS if name in wanted)


def clean_layout_dirs(layout: Layout, *names: str) -> list[Path]:
    """Remove selected layout output folders. ``names`` are Layout field names.

    With no ``names``, every intermediate work folder and
    ``InputData.MBOLPTargetPath`` is removed. Input (``kops``), config,
    and the PowerPoint template are never removed.
    """
    fields: Iterable[str] = names or LAYOUT_OUTPUT_FIELDS
    removed: list[Path] = []
    for name in fields:
        if name not in LAYOUT_OUTPUT_FIELDS:
            raise ValueError(f"Cannot clean layout field {name!r}.")
        path = getattr(layout, name)
        if not isinstance(path, Path):
            continue
        _assert_safe_clean(path, layout)
        if not path.exists():
            continue
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        removed.append(path)
        logger.info("Cleaned %s.", path)
    return removed


def _assert_safe_clean(path: Path, layout: Layout) -> None:
    resolved = path.resolve()
    blocked: list[Path] = [layout.root, layout.config, layout.config.parent]
    if layout.kops is not None:
        blocked.append(layout.kops)
    blocked.append(layout.pptx_template)
    for item in blocked:
        try:
            item_resolved = item.resolve()
        except OSError:
            continue
        try:
            item_resolved.relative_to(resolved)
        except ValueError:
            continue
        if item_resolved == resolved:
            raise ValueError(f"Refusing to clean {path}.")
        raise ValueError(f"Refusing to clean {path} (contains {item}).")


def _parse_comment(
    conversion: Mapping[str, object],
) -> tuple[str | None, str, dict[str, str]]:
    """Return ``(template, date_format, values)`` from TechnologyConversion."""
    raw = _first_mapping_value(
        conversion, "Comment", "RootComment", "comment", "root_comment"
    )
    date_format = DEFAULT_TECHNOLOGY_COMMENT_DATE_FORMAT
    values: dict[str, str] = {}
    template: str | None = None
    if isinstance(raw, Mapping):
        if not _as_bool(
            _first_mapping_value(raw, "Enabled", "Enable", "enabled"), True
        ):
            template = None
        else:
            template = _optional_str(
                _first_mapping_value(
                    raw, "Template", "Text", "Value", "Comment", "template"
                )
            )
        nested_format = _optional_str(
            _first_mapping_value(raw, "DateFormat", "date_format")
        )
        if nested_format is not None:
            date_format = nested_format
        nested_values = _first_mapping_value(
            raw, "Values", "Placeholders", "values", "placeholders"
        )
        values.update(_string_map(nested_values))
    elif raw is False:
        template = None
    else:
        template = _optional_str(raw)
    extra_format = _optional_str(
        _first_mapping_value(conversion, "CommentDateFormat", "comment_date_format")
    )
    if extra_format is not None:
        date_format = extra_format
    values.update(
        _string_map(_first_mapping_value(conversion, "CommentValues", "comment_values"))
    )
    return template, date_format, values


def _string_map(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        return {}
    items: dict[str, str] = {}
    for key, item in value.items():
        name = str(key).strip()
        text = _optional_str(item, "")
        if name and text is not None:
            items[name] = text
    return items


def _parse_kfdx_folder(value: object) -> KfdxFolderSpec:
    if isinstance(value, Mapping):
        folders: dict[str, str] = {}
        for key, item in value.items():
            name = str(key).strip()
            text = _optional_str(item)
            if name and text is not None:
                folders[name] = text
        return folders or None
    return _optional_str(value)


def _kfdx_token_or_folder(raw: str, bucket: str) -> str | None:
    folded = raw.strip().casefold()
    if not folded or folded in KFDX_FOLDER_PACKAGE_TOKENS:
        return None
    if folded in KFDX_FOLDER_SORTED_TOKENS:
        return bucket
    return raw.strip()


def _mapping_get_ci(source: Mapping[str, str], key: str) -> str | None:
    if key in source:
        return source[key]
    folded = key.casefold()
    for name, value in source.items():
        if name.casefold() == folded:
            return value
    return None


def _tech_package_location(package: Any) -> tuple[str, str | None]:
    source = getattr(package, "source_path", None)
    xml_name: str | None = None
    folder_name = str(getattr(package, "name", "") or "")
    if isinstance(source, Path):
        xml_name = source.name
        if source.parent.name:
            folder_name = source.parent.name
    return folder_name, xml_name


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
