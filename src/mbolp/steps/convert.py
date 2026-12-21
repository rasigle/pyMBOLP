"""Step 2: create ERTC ``Technology#*.xml`` files from UserTech XML."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pymercedes.mb_olp import ConvertResult, KukaToErtcConverter

from mbolp.config import (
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

logger = logging.getLogger(__name__)

SORTED_ERTC_DIR_NAME = "SortedTechnologyXML"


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
    directory GeoFile paths are resolved against. Process packages write
    ``Technology#{proc}.xml`` under the same relative path. A
    second folder holds the same files flat (filename only). Packages without
    a process code are skipped here and handled by the non-process V5 step.
    UserTech files without inline commands are skipped unless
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
