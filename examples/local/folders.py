"""Shared folders for ``examples/local`` scripts.

JSON-driven copies live in ``examples/json/`` and read
``config/MasterConfig.json``. Edit this file to retarget the local scripts.
The required KOP input is ``InputData.KUKAUserTechKopPackagesRootPath``.
The assembled package is ``InputData.MBOLPTargetPath``. Intermediate work
folders come from ``Settings.DefaultFolders`` via
:func:`mbolp.paths.default_layout`.
"""

from __future__ import annotations

from pathlib import Path

from mbolp.paths import default_layout

LAYOUT = default_layout()
REPO = LAYOUT.root
CONFIG = LAYOUT.config

# Required KOP input. ``python -m mbolp build`` uses
# ``InputData.KUKAUserTechKopPackagesRootPath``.
KOP_FOLDER = LAYOUT.kops or Path(
    r"D:\Work\03_Technologie\Mercedes DailyBundle\20261207"
)

# 01 extract: versioned UserTech tree.
# 01 extract: flat Kuka / MB / NoProcCode / NoDelivery.
USERTECHS = LAYOUT.usertechs
SORTED_USERTECHS = LAYOUT.sorted_usertechs

# 02 convert: ERTC tree (directory mode).
# 02 convert: flat Technology#*.xml.
TECHNOLOGY_XML = LAYOUT.ertc
SORTED_TECHNOLOGY_XML = LAYOUT.sorted_ertc

# 03 assemble: snapshot of UserTech, Technology XML, and MasterConfig.
SOURCE = LAYOUT.source

# 04 docs.
DOCS = LAYOUT.docs

# 07 download: one folder per V5 process RobotTask.
V5_PROCESS_ACTIONS = LAYOUT.v5_process_actions

# PowerPoint template for step 4. None uses config/MBOLP.potx if present.
# TEMPLATE = LAYOUT.pptx_template
TEMPLATE = Path(
    r"C:\Users\Rainer\OneDrive - EngRoTec GmbH & Co. KG\Dokumente"
    r"\Benutzerdefinierte Office-Vorlagen"
    r"\EngRoTec Consulting - PP Template.potx"
)
