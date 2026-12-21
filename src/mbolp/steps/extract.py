"""Step 1: extract KUKA UserTech XML from ``.kop`` packages."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pykuka.usertech import KopExtractResult, KopScanner, UserTechExtractor
from pymercedes.mb_olp import UserTechMaps

from mbolp.config import (
    SORTED_BUCKETS,
    SortRules,
    classify_usertech_bucket,
    iter_package_folders,
    load_master_config,
    load_pipeline_options,
    load_sort_rules,
    usertech_has_inline_commands,
)
from mbolp.paths import Layout, default_layout, require_kops

logger = logging.getLogger(__name__)

SORTED_DIR_NAME = "SortedUserTechs"


@dataclass(slots=True)
class ExtractResult:
    """Versioned extract plus the flat ``SortedUserTechs`` copy."""

    scanned_packages: int = 0
    extracted_packages: int = 0
    extracted_xml_files: int = 0
    skipped_packages: int = 0
    errors: list[Any] = field(default_factory=list)
    usertechs: Path | None = None
    sorted_usertechs: Path | None = None
    sorted_counts: dict[str, int] = field(default_factory=dict)


def extract_usertech(
    kops: Path | str | None = None,
    output: Path | str | None = None,
    *,
    sorted_output: Path | str | None = None,
    config: Path | str | None = None,
    layout: Layout | None = None,
) -> ExtractResult:
    """Scan ``kops`` recursively and write UserTech XML under ``output``.

    ``kops`` is required. Pass it here, or set top-level MasterConfig ``Kops``.

    Two trees are written:

    1. The versioned extract: bundle folder (``KSS9-MercedesPackages``) and
       package folder (``MB_Clinching_9.0.2.83``), matching convert directory
       mode.
    2. ``SortedUserTechs`` with flat ``Kuka`` / ``MB`` / ``NoProcCode`` /
       ``NoDelivery`` buckets (XML files only, no versioned package folders).
    """
    workspace = layout or default_layout()
    source = require_kops(kops, layout=workspace)
    target = Path(output) if output is not None else workspace.usertechs
    sorted_target = _resolve_sorted_output(output, sorted_output, workspace)
    mapping = Path(config) if config is not None else workspace.config
    if not source.is_dir():
        raise FileNotFoundError(f"KOP folder not found: {source}")
    target.mkdir(parents=True, exist_ok=True)
    found = KopScanner.scan_folder(source)
    logger.info("Found %s .kop package(s) under %s.", len(found), source)
    kop_result = UserTechExtractor.extract_usertech_files(found, target)
    logger.info(
        "Extracted %s package(s), %s XML file(s) into %s (skipped %s).",
        kop_result.extracted_packages,
        kop_result.extracted_xml_files,
        target,
        kop_result.skipped_packages,
    )
    for error in kop_result.errors:
        logger.error("KOP %s: %s", error.kop_file, error.error)
    counts = sort_usertechs(target, sorted_target, config=mapping, layout=workspace)
    return _extract_result(kop_result, target, sorted_target, counts)


def sort_usertechs(
    usertechs: Path | str,
    output: Path | str,
    *,
    config: Path | str | None = None,
    layout: Layout | None = None,
    maps: UserTechMaps | None = None,
    rules: SortRules | None = None,
) -> dict[str, int]:
    """Copy extracted package XML files into flat ``SortedUserTechs`` buckets."""
    workspace = layout or default_layout()
    source = Path(usertechs)
    target = Path(output)
    mapping = Path(config) if config is not None else workspace.config
    loaded_maps = maps if maps is not None else _load_maps(mapping)
    loaded_rules = rules if rules is not None else load_sort_rules(mapping)
    options = load_pipeline_options(mapping)
    include_without_inline = options.include_user_xml_without_inline_commands
    _reset_sorted_buckets(target)
    for folder in iter_package_folders(source):
        for xml in sorted(folder.glob("*.xml")):
            if not include_without_inline and not usertech_has_inline_commands(xml):
                logger.debug("Skipping %s (no inline commands).", xml)
                continue
            bucket = classify_usertech_bucket(
                folder.name, loaded_maps, loaded_rules, xml_name=xml.name
            )
            copy_flat_xml(xml, target / bucket / xml.name)
    counts = {
        bucket: len(list((target / bucket).glob("*.xml"))) for bucket in SORTED_BUCKETS
    }
    logger.info(
        "Sorted UserTech into %s: %s.",
        target,
        ", ".join(f"{name}={counts[name]}" for name in SORTED_BUCKETS),
    )
    return counts


def _resolve_sorted_output(
    output: Path | str | None,
    sorted_output: Path | str | None,
    workspace: Layout,
) -> Path:
    if sorted_output is not None:
        return Path(sorted_output)
    if output is not None:
        return Path(output).parent / SORTED_DIR_NAME
    return workspace.sorted_usertechs


def _load_maps(mapping: Path) -> UserTechMaps:
    if mapping.is_file():
        return load_master_config(mapping)
    logger.warning(
        "MasterConfig not found (%s); sorting with empty process maps.", mapping
    )
    return UserTechMaps()


def _reset_sorted_buckets(target: Path) -> None:
    for bucket in SORTED_BUCKETS:
        dest = target / bucket
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True, exist_ok=True)


def copy_flat_xml(source: Path, dest: Path) -> None:
    """Copy ``source`` to ``dest.name`` in ``dest``'s folder. Warn on overwrite."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if dest.read_bytes() == source.read_bytes():
            return
        logger.warning(
            "Overwriting %s with %s (same file name in %s).",
            dest,
            source,
            dest.parent.name,
        )
    shutil.copy2(source, dest)


def _extract_result(
    kop_result: KopExtractResult,
    usertechs: Path,
    sorted_usertechs: Path,
    counts: dict[str, int],
) -> ExtractResult:
    return ExtractResult(
        scanned_packages=kop_result.scanned_packages,
        extracted_packages=kop_result.extracted_packages,
        extracted_xml_files=kop_result.extracted_xml_files,
        skipped_packages=kop_result.skipped_packages,
        errors=list(kop_result.errors),
        usertechs=usertechs,
        sorted_usertechs=sorted_usertechs,
        sorted_counts=counts,
    )
