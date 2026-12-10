"""Shared folders for examples 01-05 and ``build_mbolp.py``.

Edit this file to retarget the pipeline. Step scripts import paths from here.
Numbered work folders come from :func:`mbolp.paths.default_layout`.
"""

from __future__ import annotations

from pathlib import Path

from mbolp.paths import default_layout

LAYOUT = default_layout()
REPO = LAYOUT.root
CONFIG = LAYOUT.config

# DailyBundle or ``work/kops``.
KOP_FOLDER = Path(r"D:\Work\03_Technologie\Mercedes DailyBundle\20261207")
# KOP_FOLDER = LAYOUT.kops

# 01 extract: versioned UserTech tree.
USERTECHS = LAYOUT.usertechs
# 01 extract: flat Kuka / MB / NoProcCode / NoDelivery.
SORTED_USERTECHS = LAYOUT.sorted_usertechs
# 02 convert: ERTC tree (directory mode).
TECHNOLOGY_XML = LAYOUT.ertc
# 02 convert: flat Technology#*.xml.
SORTED_TECHNOLOGY_XML = LAYOUT.sorted_ertc
# 05 docs.
DOCS = LAYOUT.docs
# Source snapshot of UserTech, Technology XML, and MasterConfig.
SOURCE = LAYOUT.source

# PowerPoint template for step 5. None uses config/MBOLP.potx if present.
TEMPLATE = Path(
    r"C:\Users\Rainer\OneDrive - EngRoTec GmbH & Co. KG\Dokumente"
    r"\Benutzerdefinierte Office-Vorlagen"
    r"\EngRoTec Consulting - PP Template.potx"
)
# TEMPLATE = LAYOUT.pptx_template
