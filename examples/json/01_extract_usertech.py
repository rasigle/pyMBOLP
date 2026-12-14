"""Step 1: extract KUKA UserTech XML using ``config/MasterConfig.json``.

Reads ``InputData.KUKAUserTechKopPackagesRootPath`` and
``Settings.DefaultFolders``. Same step: ``python -m mbolp extract``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mbolp import extract_usertech
from mbolp.paths import Layout

MASTER_CONFIG = Path(__file__).resolve().parents[2] / "config" / "MasterConfig.json"


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    layout = Layout.from_root(config=MASTER_CONFIG)
    try:
        result = extract_usertech(layout=layout)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(
        f"Extracted {result.extracted_packages} package(s), "
        f"{result.extracted_xml_files} XML file(s) into {layout.usertechs}."
    )
    counts = result.sorted_counts
    summary = ", ".join(
        f"{name}={counts.get(name, 0)}"
        for name in ("Kuka", "MB", "NoProcCode", "NoDelivery")
    )
    print(f"Sorted UserTech ({summary}) into {layout.sorted_usertechs}.")
    if result.errors:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
