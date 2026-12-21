"""Default folders for an MBOLP conversion workspace."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

MASTER_CONFIG_NAME = "MasterConfig.json"
PPTX_TEMPLATE_NAME = "MBOLP.potx"

KOPS_REQUIRED_MESSAGE = (
    "KOP folder is required. Set InputData.KUKAUserTechKopPackagesRootPath "
    "in MasterConfig.json or pass --kops."
)

_SETTINGS_CHILDREN = (
    "KopExtraction",
    "TechnologyConversion",
    "DefaultFolders",
    "Build",
    "V5Actions",
    "Documentation",
)

DEFAULT_FOLDERS = {
    "usertechs": "work/01_UserTechs",
    "sorted_usertechs": "work/02_SortedUserTechs",
    "ertc": "work/03_TechnologyXML",
    "sorted_ertc": "work/04_SortedTechnologyXML",
    "docs": "work/05_docs",
    "source": "work/06_Source",
    "xml_delivery": "work/xml",
    "v5_process_actions": "work/07_V5ProcessActions",
    "pptx_template": f"config/{PPTX_TEMPLATE_NAME}",
}

_FOLDER_JSON_KEYS = {
    "usertechs": ("UserTechs", "usertechs"),
    "sorted_usertechs": ("SortedUserTechs", "sorted_usertechs"),
    "ertc": ("TechnologyXML", "Ertc", "ertc"),
    "sorted_ertc": ("SortedTechnologyXML", "sorted_ertc"),
    "docs": ("Docs", "docs"),
    "source": ("Source", "source"),
    "xml_delivery": ("XmlDelivery", "xml_delivery"),
    "v5_process_actions": (
        "V5ProcessActions",
        "V5Downloads",
        "v5_process_actions",
    ),
    "pptx_template": ("PptxTemplate", "pptx_template"),
}

_KOPS_JSON_KEYS = (
    "KUKAUserTechKopPackagesRootPath",
    "KukaUserTechKopPackagesRootPath",
    "Kops",
    "KopFolder",
    "KopInput",
    "kops",
)
_SOURCE_JSON_KEYS = ("MBOLPTargetPath", "MbolpTargetPath", "Source", "source")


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
    """Folders used by the default MBOLP steps.

    ``kops`` is the required extract input
    (``InputData.KUKAUserTechKopPackagesRootPath``). ``source`` is the
    assembled MBOLP package (``InputData.MBOLPTargetPath``, default
    ``work/06_Source``). Intermediate work folders come from
    ``Settings.DefaultFolders``. The PowerPoint template comes from
    ``Settings.Documentation.PptxTemplate``. Numbered ``work/`` defaults:

    * ``01_UserTechs``: versioned KOP extract
    * ``02_SortedUserTechs``: flat Kuka / MB / NoProcCode / NoDelivery
    * ``03_TechnologyXML``: ERTC tree (directory mode)
    * ``04_SortedTechnologyXML``: flat ``Technology#*.xml``
    * ``05_docs``: markdown and PowerPoint
    * ``06_Source``: assembled MBOLP package (``xml/`` + ``Config-Files/``)
    * ``07_V5ProcessActions``: one folder per downloaded V5 process task
    """

    root: Path
    config: Path
    kops: Path | None
    usertechs: Path
    sorted_usertechs: Path
    ertc: Path
    sorted_ertc: Path
    docs: Path
    source: Path
    xml_delivery: Path
    v5_process_actions: Path
    pptx_template: Path

    @classmethod
    def from_root(
        cls, root: Path | str | None = None, *, config: Path | str | None = None
    ) -> Layout:
        """Build a layout from ``root`` (default: the current working directory).

        Relative folder paths in MasterConfig join that base. Absolute paths
        are used as written. ``config`` locates ``MasterConfig.json`` and does
        not change where relative folders land.
        """
        config_path = Path(config) if config is not None else None
        if root is not None:
            base = Path(root)
            if not base.is_absolute():
                base = Path.cwd() / base
        else:
            base = Path.cwd()

        if config_path is None:
            config_path = _default_config_path(base, root_given=root is not None)
        elif not config_path.is_absolute():
            config_path = (Path.cwd() / config_path).resolve()

        raw = read_config_dict(config_path)
        folders_section = settings_section(
            raw, "DefaultFolders", "FolderSettings", "Folders", "WorkFolders"
        )
        docs_section = settings_section(raw, "Documentation")
        inputs = input_data_section(raw)
        folders = {
            field: _resolve_folder(
                base, _first_key(folders_section, *_FOLDER_JSON_KEYS[field]), default
            )
            for field, default in DEFAULT_FOLDERS.items()
            if field not in {"pptx_template", "source"}
        }
        pptx_value = _first_key(docs_section, "PptxTemplate", "pptx_template")
        if pptx_value is None:
            pptx_value = _first_key(folders_section, "PptxTemplate", "pptx_template")
        folders["pptx_template"] = _resolve_folder(
            base, pptx_value, DEFAULT_FOLDERS["pptx_template"]
        )
        folders["source"] = _resolve_source(base, inputs, folders_section)
        return cls(
            root=base,
            config=config_path,
            kops=_resolve_kops(base, raw, inputs, folders_section),
            **folders,
        )


def default_layout() -> Layout:
    """Layout for the current working directory and the default MasterConfig."""
    return Layout.from_root()


def _default_config_path(base: Path, *, root_given: bool) -> Path:
    """Return ``<base>/config/MasterConfig.json``, or the checkout copy.

    An explicit ``root`` always uses that tree, even when the file is missing
    (tests and ``--root``). With no ``root``, a missing cwd copy falls back to
    the checkout so ``python -m mbolp`` can run from another directory.
    """
    candidate = base / "config" / MASTER_CONFIG_NAME
    if root_given or candidate.is_file():
        return candidate
    return repo_root() / "config" / MASTER_CONFIG_NAME


def require_kops(
    kops: Path | str | None = None, *, layout: Layout | None = None
) -> Path:
    """Return the KOP input folder from ``kops`` or ``InputData.KUKAUserTechKopPackagesRootPath``."""
    if kops is not None:
        return Path(kops)
    if layout is not None and layout.kops is not None:
        return layout.kops
    raise ValueError(KOPS_REQUIRED_MESSAGE)


def read_config_dict(config: Path) -> dict[str, object]:
    """Load MasterConfig JSON, or ``{}`` when the file is missing or invalid."""
    if not config.is_file():
        return {}
    try:
        raw = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def settings_root(raw: Mapping[str, object]) -> Mapping[str, object]:
    """Return the MasterConfig ``Settings`` object when it has known children."""
    section = raw.get("Settings")
    if isinstance(section, Mapping) and any(
        key in section for key in _SETTINGS_CHILDREN
    ):
        return section
    return {}


def settings_section(raw: Mapping[str, object], *names: str) -> Mapping[str, object]:
    """Return ``Settings.<name>``, then a top-level object of the same name."""
    root = settings_root(raw)
    for name in names:
        value = root.get(name)
        if isinstance(value, Mapping):
            return value
    for name in names:
        value = raw.get(name)
        if isinstance(value, Mapping):
            return value
    return {}


def input_data_section(raw: Mapping[str, object]) -> Mapping[str, object]:
    """Return top-level ``InputData``, then ``Settings.InputData``."""
    for name in ("InputData", "Inputs"):
        value = raw.get(name)
        if isinstance(value, Mapping):
            return value
    nested = settings_root(raw).get("InputData")
    return nested if isinstance(nested, Mapping) else {}


def _resolve_kops(
    root: Path,
    raw: Mapping[str, object],
    inputs: Mapping[str, object],
    folders: Mapping[str, object],
) -> Path | None:
    extraction = settings_section(
        raw, "KopExtraction", "KopExtractionSettings", "GlobalSettings"
    )
    value = _first_nonempty(inputs, *_KOPS_JSON_KEYS)
    if value is None:
        value = _first_nonempty(extraction, *_KOPS_JSON_KEYS)
    if value is None:
        value = _first_nonempty(raw, *_KOPS_JSON_KEYS)
    if value is None:
        value = _first_nonempty(folders, *_KOPS_JSON_KEYS)
    return _optional_folder(root, value)


def _resolve_source(
    root: Path, inputs: Mapping[str, object], folders: Mapping[str, object]
) -> Path:
    value = _first_nonempty(inputs, *_SOURCE_JSON_KEYS)
    if value is None:
        value = _first_key(folders, *_SOURCE_JSON_KEYS)
    return _resolve_folder(root, value, DEFAULT_FOLDERS["source"])


def _first_key(source: Mapping[str, object], *keys: str) -> object:
    for key in keys:
        if key in source:
            return source[key]
    return None


def _first_nonempty(source: Mapping[str, object], *keys: str) -> object:
    for key in keys:
        if key not in source:
            continue
        value = source[key]
        if value is None:
            continue
        if str(value).strip():
            return value
    return None


def _optional_folder(root: Path, value: object) -> Path | None:
    """Return ``value`` as a path. Relative paths join ``root`` (cwd or ``--root``)."""
    text = str(value).strip() if value is not None else ""
    if not text:
        return None
    path = Path(text)
    if path.is_absolute():
        return path
    return root / path


def _resolve_folder(root: Path, value: object, default: str) -> Path:
    path = _optional_folder(root, value)
    if path is not None:
        return path
    return root / default
