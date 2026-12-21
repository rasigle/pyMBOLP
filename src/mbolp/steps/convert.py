"""Step 2: create ERTC ``Technology#*.xml`` files from UserTech XML."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pymercedes.mb_olp import ConvertResult, KukaToErtcConverter

from mbolp.config import (
    DEFAULT_TECHNOLOGY_COMMENT_DATE_FORMAT,
    ConversionSettings,
    converter_kfdx_folder,
    kfdx_folder_is_per_package,
    load_conversion_settings,
    load_master_config,
    load_pipeline_options,
    load_sort_rules,
    resolve_kfdx_folder_for_package,
)
from mbolp.paths import Layout, default_layout
from mbolp.steps.extract import copy_flat_xml
from mbolp.version import __version__

logger = logging.getLogger(__name__)

SORTED_ERTC_DIR_NAME = "SortedTechnologyXML"
_PLACEHOLDER = re.compile(r"\{([^{}:]+)(?::([^{}]+))?\}")
_ROOT_OPEN = re.compile(r"<Root\b[^>]*>")
_LEADING_COMMENT = re.compile(r"\s*<!--.*?-->", re.DOTALL)
_YYYYMMDD = re.compile(r"\d{8}")
_MBOLP_FOLDER_PREFIXES = (
    "MBOLP_V",
    "MB_OLP_V",
    "MBOLP-",
    "MB-OLP-",
    "MBOLP_",
    "MB_OLP_",
)
_COMMENT_FIELD_ALIASES = {
    "date": "date",
    "today": "date",
    "datetime": "datetime",
    "year": "year",
    "month": "month",
    "day": "day",
    "kopfolder": "kop_folder",
    "kopsfolder": "kop_folder",
    "kops": "kop_folder",
    "kopname": "kop_folder",
    "dailybundle": "daily_bundle",
    "kopparent": "kop_parent",
    "koppath": "kop_path",
    "targetfolder": "target_folder",
    "sourcefolder": "target_folder",
    "mbolpfolder": "mbolp_folder",
    "targetparent": "mbolp_folder",
    "sourceparent": "mbolp_folder",
    "mbolpversion": "mbolp_version",
    "packageversion": "mbolp_version",
    "version": "tool_version",
    "toolversion": "tool_version",
    "toolname": "tool_name",
    "processcode": "process_code",
    "proc": "process_code",
    "technologycode": "technology_code",
    "tk": "technology_code",
    "taggroupname": "tag_group_name",
    "taggroup": "tag_group_name",
    "filename": "file_name",
    "package": "package",
}


@dataclass(slots=True)
class ConvertStepResult:
    """Directory-mode convert plus the flat ``SortedTechnologyXML`` copy."""

    converted: int = 0
    written: int = 0
    skipped: int = 0
    failures: list[Any] = field(default_factory=list)
    ertc: Path | None = None
    sorted_ertc: Path | None = None
    sorted_count: int = 0
    result: ConvertResult | None = None

    @property
    def ok(self) -> bool:
        return not self.failures

    def __str__(self) -> str:
        text = (
            f"{self.converted} converted, {self.written} written, "
            f"{self.skipped} skipped, {len(self.failures)} failed"
        )
        if self.ertc is not None:
            text += f" under {self.ertc}"
        if self.sorted_ertc is not None:
            text += f"; sorted {self.sorted_count} into {self.sorted_ertc}"
        return text


def convert_usertech_to_ertc(
    usertechs: Path | str | None = None,
    output: Path | str | None = None,
    *,
    sorted_output: Path | str | None = None,
    config: Path | str | None = None,
    layout: Layout | None = None,
    require_process_code: bool | None = None,
    require_inline_forms: bool | None = None,
) -> ConvertStepResult:
    """Convert a UserTech tree with ``KukaToErtcConverter.convert_directory``.

    ``MasterConfig.json`` is the mapping and
    ``Settings.TechnologyConversion``. ``KfdxFolder`` selects the parent
    folder written on ``ActionCommand.kfdxFile`` (package folder, ``sorted``
    buckets, a global prefix, or a bucket map). ``CGRFolder`` is the fastener
    directory GeoFile paths are resolved against. ``Comment`` is a template
    written as the first child of ``<Root>`` (placeholders such as
    ``{Date}``, ``{DailyBundle}``, ``{MbolpVersion}``, ``{ToolVersion}``).
    Process packages write ``Technology#{proc}.xml`` under the same relative
    path. A second folder holds the same files flat (filename only). Packages
    without a process code are skipped here and handled by the non-process V5
    step. UserTech files without inline commands are skipped unless
    ``IncludeUserXmlWithoutInlineCommands`` is true in MasterConfig
    ``Settings.KopExtraction``.
    """
    workspace = layout or default_layout()
    source = Path(usertechs) if usertechs is not None else workspace.usertechs
    target = Path(output) if output is not None else workspace.ertc
    sorted_target = _resolve_sorted_ertc(output, sorted_output, workspace)
    mapping = Path(config) if config is not None else workspace.config
    if not source.is_dir():
        raise FileNotFoundError(f"UserTech folder not found: {source}")
    if not mapping.is_file():
        raise FileNotFoundError(f"MasterConfig not found: {mapping}")
    options = load_pipeline_options(mapping)
    settings = load_conversion_settings(mapping)
    skip_without_inline = (
        not options.include_user_xml_without_inline_commands
        if require_inline_forms is None
        else require_inline_forms
    )
    process_code = (
        settings.require_process_code
        if require_process_code is None
        else require_process_code
    )
    target.mkdir(parents=True, exist_ok=True)
    kfdx_folder = converter_kfdx_folder(settings.kfdx_folder)
    converter = KukaToErtcConverter(
        kfdx_folder=kfdx_folder,
        default_point_gap=settings.default_point_gap,
        default_icon=settings.default_icon,
        default_udf_type=settings.default_udf_type,
        cgr_folder=_resolve_cgr_folder(settings.cgr_folder, workspace.root),
    )
    _attach_kfdx_resolver(converter, settings, mapping)
    inner = converter.convert_directory(
        source,
        output_dir=target,
        mapping=mapping,
        kfdx_folder=kfdx_folder,
        require_process_code=process_code,
        require_inline_forms=skip_without_inline,
    )
    logger.info("Converted UserTech under %s: %s", source, inner)
    for failure in getattr(inner, "failures", []) or []:
        logger.error("Convert %s: %s", failure.path, failure.error)
    written = [Path(path) for path in (getattr(inner, "written", None) or [])]
    stamp_technology_xml_comments(
        written,
        getattr(inner, "configs", None) or [],
        settings,
        workspace,
    )
    sorted_count = flatten_technology_xmls(target, sorted_target, written)
    return ConvertStepResult(
        converted=len(getattr(inner, "configs", []) or []),
        written=len(written),
        skipped=len(getattr(inner, "skipped", []) or []),
        failures=list(getattr(inner, "failures", []) or []),
        ertc=target,
        sorted_ertc=sorted_target,
        sorted_count=sorted_count,
        result=inner if isinstance(inner, ConvertResult) else None,
    )


def flatten_technology_xmls(
    source: Path | str,
    output: Path | str,
    written: Sequence[Path] | None = None,
) -> int:
    """Copy ``Technology#*.xml`` files into ``output`` with no subfolders."""
    root = Path(source)
    dest = Path(output)
    dest.mkdir(parents=True, exist_ok=True)
    for old in dest.glob("*.xml"):
        old.unlink()
    files = [Path(path) for path in written] if written else []
    files = [path for path in files if path.is_file()]
    if not files and root.is_dir():
        files = sorted(root.rglob("Technology#*.xml"))
    for xml in files:
        copy_flat_xml(xml, dest / xml.name)
    count = len(list(dest.glob("*.xml")))
    logger.info("Sorted %s Technology XML file(s) into %s.", count, dest)
    return count


def stamp_technology_xml_comments(
    written: Sequence[Path],
    configs: Sequence[Any],
    settings: ConversionSettings,
    layout: Layout | None = None,
    *,
    now: datetime | None = None,
) -> int:
    """Write the configured ``<Root>`` comment into converted Technology XML."""
    template = (settings.comment or "").strip()
    if not template:
        return 0
    by_path: dict[Path, Any] = {}
    for cfg in configs:
        output = getattr(cfg, "output_path", None)
        if output is not None:
            by_path[Path(output).resolve()] = cfg
    stamped = 0
    for raw in written:
        path = Path(raw)
        if not path.is_file():
            continue
        comment = format_technology_comment(
            template,
            settings=settings,
            layout=layout,
            config=by_path.get(path.resolve()),
            path=path,
            now=now,
        )
        if not comment:
            continue
        original = path.read_text(encoding="utf-8")
        updated = insert_root_comment(original, comment)
        if updated == original:
            continue
        path.write_text(updated, encoding="utf-8", newline="\r\n")
        stamped += 1
    if stamped:
        logger.info("Wrote Root comment into %s Technology XML file(s).", stamped)
    return stamped


def format_technology_comment(
    template: str,
    *,
    settings: ConversionSettings | None = None,
    layout: Layout | None = None,
    config: Any | None = None,
    path: Path | str | None = None,
    values: Mapping[str, str] | None = None,
    date_format: str | None = None,
    now: datetime | date | None = None,
) -> str:
    """Fill ``Settings.TechnologyConversion.Comment`` placeholders.

    Built-in names: ``Date`` / ``Today``, ``DateTime``, ``Year``, ``Month``,
    ``Day``, ``KopFolder`` / ``Kops``, ``DailyBundle``, ``KopParent``,
    ``KopPath``, ``TargetFolder``, ``MbolpFolder`` / ``TargetParent``,
    ``MbolpVersion``, ``Version`` / ``ToolVersion``, ``ToolName``,
    ``ProcessCode`` / ``Proc``, ``TechnologyCode`` / ``TK``,
    ``TagGroupName`` / ``TagGroup``, ``FileName``, ``Package``.
    ``{Date:%d.%m.%Y}`` uses an inline strftime format. Unknown placeholders
    stay as written. ``CommentValues`` overlay the built-in names.
    """
    text = (template or "").strip()
    if not text:
        return ""
    moment = _as_datetime(now)
    fmt = (
        date_format
        or (settings.comment_date_format if settings is not None else None)
        or DEFAULT_TECHNOLOGY_COMMENT_DATE_FORMAT
    )
    filled = _comment_values(
        layout=layout,
        config=config,
        path=Path(path) if path is not None else None,
        now=moment,
        date_format=fmt,
    )
    if settings is not None:
        _overlay_comment_values(filled, settings.comment_values)
    if values:
        _overlay_comment_values(filled, values)

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1).strip()
        extra = match.group(2)
        key = _comment_field_key(name)
        if extra is not None and key in {"date", "datetime"}:
            try:
                return moment.strftime(extra)
            except ValueError:
                return match.group(0)
        if name in filled:
            return filled[name]
        if key is not None and key in filled:
            return filled[key]
        folded = _fold_placeholder(name)
        for candidate, value in filled.items():
            if _fold_placeholder(candidate) == folded:
                return value
        return match.group(0)

    return _PLACEHOLDER.sub(_replace, text).strip()


def insert_root_comment(xml_text: str, comment: str) -> str:
    """Insert ``comment`` as the first child of ``<Root>``.

    Replaces an existing comment that already sits directly under ``<Root>``.
    """
    safe = _xml_comment_body(comment)
    if not safe:
        return xml_text
    match = _ROOT_OPEN.search(xml_text)
    if match is None:
        return xml_text
    rest = xml_text[match.end() :]
    leading = _LEADING_COMMENT.match(rest)
    injection = f"\n\t<!-- {safe} -->"
    if leading is not None:
        return xml_text[: match.end()] + injection + rest[leading.end() :]
    return xml_text[: match.end()] + injection + rest


def _comment_values(
    *,
    layout: Layout | None,
    config: Any | None,
    path: Path | None,
    now: datetime,
    date_format: str,
) -> dict[str, str]:
    kops = layout.kops if layout is not None else None
    source = layout.source if layout is not None else None
    kop_folder = kops.name if kops is not None else ""
    kop_parent = kops.parent.name if kops is not None else ""
    configured_version = (
        (layout.mbolp_version or "").strip() if layout is not None else ""
    )
    configured_folder = (
        (layout.mbolp_folder or "").strip() if layout is not None else ""
    )
    mbolp_folder = configured_folder or _mbolp_folder_name(source)
    output = path
    if output is None and config is not None:
        raw = getattr(config, "output_path", None)
        if raw is not None:
            output = Path(raw)
    source_xml = None
    if config is not None:
        raw_source = getattr(config, "source_path", None)
        if raw_source is not None:
            source_xml = Path(raw_source)
    proc = _optional_attr(config, "proc")
    values = {
        "date": _strftime(now, date_format),
        "datetime": now.strftime("%Y.%m.%d %H:%M:%S"),
        "year": now.strftime("%Y"),
        "month": now.strftime("%m"),
        "day": now.strftime("%d"),
        "kop_folder": kop_folder,
        "daily_bundle": _daily_bundle_name(kops),
        "kop_parent": kop_parent,
        "kop_path": str(kops) if kops is not None else "",
        "target_folder": source.name if source is not None else "",
        "mbolp_folder": mbolp_folder,
        "mbolp_version": configured_version or _mbolp_version_label(source),
        "tool_version": __version__,
        "tool_name": "MB_Tech_Tool",
        "process_code": proc or _proc_from_filename(output),
        "technology_code": _optional_attr(config, "tk"),
        "tag_group_name": _optional_attr(config, "display_name"),
        "file_name": output.name if output is not None else "",
        "package": (
            source_xml.parent.name
            if source_xml is not None
            else _optional_attr(config, "name")
        ),
    }
    return values


def _overlay_comment_values(filled: dict[str, str], values: Mapping[str, str]) -> None:
    for name, value in values.items():
        filled[name] = value
        key = _comment_field_key(name)
        if key is not None:
            filled[key] = value


def _comment_field_key(name: str) -> str | None:
    return _COMMENT_FIELD_ALIASES.get(_fold_placeholder(name))


def _fold_placeholder(name: str) -> str:
    return name.strip().casefold().replace("_", "").replace("-", "")


def _daily_bundle_name(kops: Path | None) -> str:
    if kops is None:
        return ""
    name = kops.name
    if _YYYYMMDD.fullmatch(name):
        return f"DailyBundle_{name[:4]}.{name[4:6]}.{name[6:8]}"
    return name


def _mbolp_folder_name(source: Path | None) -> str:
    if source is None:
        return ""
    parent = source.parent.name
    return parent or source.name


def _mbolp_version_label(source: Path | None) -> str:
    if source is None:
        return ""
    for folder in (source.parent.name, source.name):
        stripped = _strip_mbolp_prefix(folder)
        if stripped:
            return stripped
    return ""


def _strip_mbolp_prefix(folder: str) -> str:
    for prefix in _MBOLP_FOLDER_PREFIXES:
        if folder.casefold().startswith(prefix.casefold()):
            return folder[len(prefix) :]
    return ""


def _proc_from_filename(path: Path | None) -> str:
    if path is None:
        return ""
    stem = path.stem
    prefix = "Technology#"
    if stem.startswith(prefix):
        return stem[len(prefix) :]
    return stem


def _optional_attr(owner: Any | None, name: str) -> str:
    if owner is None:
        return ""
    value = getattr(owner, name, None)
    if value is None:
        return ""
    return str(value).strip()


def _as_datetime(value: datetime | date | None) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    return datetime.now()


def _strftime(moment: datetime, date_format: str) -> str:
    try:
        return moment.strftime(date_format)
    except ValueError:
        return moment.strftime(DEFAULT_TECHNOLOGY_COMMENT_DATE_FORMAT)


def _xml_comment_body(text: str) -> str:
    cleaned = re.sub(r"-{2,}", "-", (text or "").strip())
    return cleaned.replace("-->", "->")


def _attach_kfdx_resolver(
    converter: KukaToErtcConverter,
    settings: ConversionSettings,
    mapping: Path,
) -> None:
    """Resolve ``kfdxFile`` per package when ``KfdxFolder`` is sorted or a map."""
    spec = settings.kfdx_folder
    if not kfdx_folder_is_per_package(spec):
        return
    maps = load_master_config(mapping) if mapping.is_file() else None
    rules = load_sort_rules(mapping)
    original = getattr(converter, "convert_package", None)
    if not callable(original):
        return

    def convert_package(package: Any, **kwargs: Any) -> Any:
        if kwargs.get("kfdx_folder") is None:
            kwargs["kfdx_folder"] = resolve_kfdx_folder_for_package(
                package, spec, maps, rules
            )
        return original(package, **kwargs)

    converter.convert_package = convert_package


def _resolve_cgr_folder(value: str | None, root: Path) -> Path | None:
    text = (value or "").strip()
    if not text:
        return None
    path = Path(text)
    return path if path.is_absolute() else root / path


def _resolve_sorted_ertc(
    output: Path | str | None,
    sorted_output: Path | str | None,
    workspace: Layout,
) -> Path:
    if sorted_output is not None:
        return Path(sorted_output)
    if output is not None:
        return Path(output).parent / SORTED_ERTC_DIR_NAME
    return workspace.sorted_ertc
