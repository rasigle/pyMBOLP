"""Step 3: assemble a source folder with the project XML and mapping files."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from mbolp.paths import Layout, default_layout

logger = logging.getLogger(__name__)


@dataclass
class SourceResult:
    """Files copied into the source snapshot folder."""

    output: Path | None = None
    copied_files: int = 0
    parts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def assemble_source_folder(
    *,
    output: Path | str | None = None,
    layout: Layout | None = None,
) -> SourceResult:
    """Copy UserTech XML, Technology XML, and MasterConfig into one folder.

    Default destination is ``InputData.MBOLPTargetPath`` (``work/06_Source``):

    * ``MasterConfig.json``
    * ``UserTechs/`` (versioned extract)
    * ``SortedUserTechs/``
    * ``TechnologyXML/`` (directory-mode ERTC tree)
    * ``SortedTechnologyXML/`` (flat ``Technology#*.xml``)
    """
    workspace = layout or default_layout()
    dest = Path(output) if output is not None else workspace.source
    _assert_safe_output(dest, workspace)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    result = SourceResult(output=dest)
    result.parts["MasterConfig"] = _copy_file(
        workspace.config, dest / "MasterConfig.json"
    )
    result.parts["UserTechs"] = _copy_tree(workspace.usertechs, dest / "UserTechs")
    result.parts["SortedUserTechs"] = _copy_tree(
        workspace.sorted_usertechs, dest / "SortedUserTechs"
    )
    result.parts["TechnologyXML"] = _copy_tree(workspace.ertc, dest / "TechnologyXML")
    result.parts["SortedTechnologyXML"] = _copy_tree(
        workspace.sorted_ertc, dest / "SortedTechnologyXML"
    )
    result.copied_files = sum(result.parts.values())
    logger.info(
        "Assembled %s source file(s) into %s (%s).",
        result.copied_files,
        dest,
        ", ".join(f"{name}={count}" for name, count in result.parts.items()),
    )
    return result


def _assert_safe_output(dest: Path, layout: Layout) -> None:
    resolved = dest.resolve()
    blocked = (
        layout.root,
        layout.usertechs,
        layout.sorted_usertechs,
        layout.ertc,
        layout.sorted_ertc,
        layout.docs,
        layout.config.parent,
        layout.kops,
    )
    for path in blocked:
        if path is None or not path.exists():
            continue
        if resolved == path.resolve():
            raise ValueError(f"Refusing to replace {path} with the source snapshot.")


def _copy_file(source: Path, dest: Path) -> int:
    if not source.is_file():
        logger.info("Source file missing, skipped: %s", source)
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)
    return 1


def _copy_tree(source: Path, dest: Path) -> int:
    if not source.is_dir():
        logger.info("Source folder missing, skipped: %s", source)
        return 0
    count = 0
    dest.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        target = dest / item.name
        if item.is_dir():
            count += _copy_tree(item, target)
        elif item.is_file():
            shutil.copy2(item, target)
            count += 1
    return count
