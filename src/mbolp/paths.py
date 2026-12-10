"""Default folders for an MBOLP conversion workspace."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

MASTER_CONFIG_NAME = "MasterConfig.json"
PPTX_TEMPLATE_NAME = "MBOLP.potx"


def repo_root() -> Path:
    """Return the checkout root that holds ``config/MasterConfig.json``."""
    source_dir = Path(__file__).resolve().parents[1]
    package_parent = source_dir.parent if source_dir.name == "src" else source_dir
    if (package_parent / "config" / MASTER_CONFIG_NAME).is_file():
        return package_parent
    cwd = Path.cwd()
    if (cwd / "config" / MASTER_CONFIG_NAME).is_file():
        return cwd
    return package_parent


@dataclass(frozen=True, slots=True)
class Layout:
    """Folders used by the five MBOLP steps.

    Numbered ``work/`` defaults match examples 01-05:

    * ``01_UserTechs``: versioned KOP extract
    * ``02_SortedUserTechs``: flat Kuka / MB / NoProcCode / NoDelivery
    * ``03_TechnologyXML``: ERTC tree (directory mode)
    * ``04_SortedTechnologyXML``: flat ``Technology#*.xml``
    * ``05_docs``: markdown and PowerPoint
    * ``06_Source``: snapshot of all project source files
    """

    root: Path
    config: Path
    kops: Path
    usertechs: Path
    sorted_usertechs: Path
    ertc: Path
    sorted_ertc: Path
    docs: Path
    source: Path
    xml_delivery: Path
    pptx_template: Path

    @classmethod
    def from_root(cls, root: Path | str | None = None) -> Layout:
        base = Path(root) if root is not None else repo_root()
        work = base / "work"
        return cls(
            root=base,
            config=base / "config" / MASTER_CONFIG_NAME,
            kops=work / "kops",
            usertechs=work / "01_UserTechs",
            sorted_usertechs=work / "02_SortedUserTechs",
            ertc=work / "03_TechnologyXML",
            sorted_ertc=work / "04_SortedTechnologyXML",
            docs=work / "05_docs",
            source=work / "06_Source",
            xml_delivery=work / "xml",
            pptx_template=base / "config" / PPTX_TEMPLATE_NAME,
        )


def default_layout() -> Layout:
    return Layout.from_root()
