"""Default folders for an MBOLP conversion workspace."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

MASTER_CONFIG_NAME = "MasterConfig.json"
PPTX_TEMPLATE_NAME = "MBOLP.potx"
MBOLP_WORK_PREFIX = "MBOLP_V"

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

_WORK_FOLDER_RELATIVE = {
    "usertechs": "01_UserTechs",
    "sorted_usertechs": "02_SortedUserTechs",
    "ertc": "03_TechnologyXML",
    "sorted_ertc": "04_SortedTechnologyXML",
    "docs": "05_docs",
    "source": "06_Source",
    "xml_delivery": "xml",
    "v5_process_actions": "07_V5ProcessActions",
}
UNVERSIONED_WORK_ROOT = "work"
DEFAULT_FOLDERS = {
    **{
        field: f"{UNVERSIONED_WORK_ROOT}/{relative}"
        for field, relative in _WORK_FOLDER_RELATIVE.items()
    },
    "pptx_template": f"config/{PPTX_TEMPLATE_NAME}",
}
_FOLDER_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")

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
_VERSION_JSON_KEYS = (
    "MbolpVersion",
    "MBOLPVersion",
    "MB_OLP_Version",
    "MbolpVer",
)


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
    (``InputData.KUKAUserTechKopPackagesRootPath``). ``mbolp_version`` is
    ``InputData.MbolpVersion``. When that is set, omitted work folders land
    under ``MBOLP_V{version}/`` instead of ``work/``. ``source`` is the
    assembled MBOLP package (``InputData.MBOLPTargetPath``, default
    ``work/06_Source`` or ``MBOLP_V{version}/06_Source``). Intermediate work
    folders come from ``Settings.DefaultFolders``. Folder strings may use
    ``{MbolpVersion}`` and ``{MbolpFolder}``. The PowerPoint template comes
    from ``Settings.Documentation.PptxTemplate``. Numbered defaults:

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
    mbolp_version: str | None
    usertechs: Path
    sorted_usertechs: Path
    ertc: Path
    sorted_ertc: Path
    docs: Path
    source: Path
    xml_delivery: Path
    v5_process_actions: Path
    pptx_template: Path

    @property
    def mbolp_folder(self) -> str | None:
        """Work-folder parent name, ``MBOLP_V{version}``, when a version is set."""
        if not self.mbolp_version:
            return None
        return mbolp_work_folder(self.mbolp_version)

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
        version = _resolve_mbolp_version(raw, inputs)
        defaults = default_folders(version)
        folders = {
            field: _resolve_folder(
                base,
                _expand_folder_value(
                    _first_key(folders_section, *_FOLDER_JSON_KEYS[field]),
                    version,
                ),
                default,
            )
            for field, default in defaults.items()
            if field not in {"pptx_template", "source"}
        }
        pptx_value = _first_key(docs_section, "PptxTemplate", "pptx_template")
        if pptx_value is None:
            pptx_value = _first_key(folders_section, "PptxTemplate", "pptx_template")
        folders["pptx_template"] = _resolve_folder(
            base,
            _expand_folder_value(pptx_value, version),
            defaults["pptx_template"],
        )
        folders["source"] = _resolve_source(base, inputs, folders_section, version)
        return cls(
            root=base,
            config=config_path,
            kops=_resolve_kops(base, raw, inputs, folders_section),
            mbolp_version=version,
            **folders,
        )


def default_layout() -> Layout:
    """Layout for the current working directory and the default MasterConfig."""
    return Layout.from_root()


def default_folders(version: str | None = None) -> dict[str, str]:
    """Return relative work-folder defaults, versioned when ``version`` is set."""
    root = mbolp_work_folder(version) if version else UNVERSIONED_WORK_ROOT
    folders = {
        field: f"{root}/{relative}" for field, relative in _WORK_FOLDER_RELATIVE.items()
    }
    folders["pptx_template"] = f"config/{PPTX_TEMPLATE_NAME}"
    return folders


def mbolp_work_folder(version: str) -> str:
    """Parent folder for versioned output, ``MBOLP_V4.2`` for version ``4.2``."""
    return f"{MBOLP_WORK_PREFIX}{version}"


def normalize_mbolp_version(value: object) -> str | None:
    """Return a canonical MBOLP version (``4.2``), or ``None`` when empty."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        text = format(value, "g")
    elif isinstance(value, int):
        text = str(value)
    else:
        text = str(value).strip()
    if not text:
        return None
    if len(text) >= 2 and text[0] in {"V", "v"} and text[1].isdigit():
        text = text[1:]
    return text or None


def expand_folder_placeholders(text: str, version: str | None) -> str:
    """Replace ``{MbolpVersion}`` / ``{MbolpFolder}`` in a folder string."""
    if not version or "{" not in text:
        return text
    folder = mbolp_work_folder(version)
    values = {
        "mbolpversion": version or "",
        "mbolpfolder": folder,
        "mbolproot": folder,
        "packageversion": version or "",
    }

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1).strip().casefold().replace("_", "").replace("-", "")
        if key in values:
            return values[key]
        return match.group(0)

    return _FOLDER_PLACEHOLDER.sub(_replace, text)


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


def _resolve_mbolp_version(
    raw: Mapping[str, object], inputs: Mapping[str, object]
) -> str | None:
    settings = settings_root(raw)
    for source in (inputs, settings, raw):
        value = _first_nonempty(source, *_VERSION_JSON_KEYS)
        if value is not None:
            return normalize_mbolp_version(value)
    return None


def _resolve_source(
    root: Path,
    inputs: Mapping[str, object],
    folders: Mapping[str, object],
    version: str | None,
) -> Path:
    value = _first_nonempty(inputs, *_SOURCE_JSON_KEYS)
    if value is None:
        value = _first_key(folders, *_SOURCE_JSON_KEYS)
    return _resolve_folder(
        root,
        _expand_folder_value(value, version),
        default_folders(version)["source"],
    )


def _expand_folder_value(value: object, version: str | None) -> object:
    if not isinstance(value, str):
        return value
    return expand_folder_placeholders(value, version)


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
