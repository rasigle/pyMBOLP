"""Step 1: extract KUKA UserTech XML from a folder of ``.kop`` files.

Folders: ``examples/local/folders.py``. Same step: ``python -m mbolp extract --kops PATH``
or set ``InputData.KUKAUserTechKopPackagesRootPath``.
"""

from __future__ import annotations

import logging
import sys

from folders import KOP_FOLDER, LAYOUT, SORTED_USERTECHS, USERTECHS

from mbolp import extract_usertech


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = extract_usertech(
            KOP_FOLDER,
            USERTECHS,
            sorted_output=SORTED_USERTECHS,
            layout=LAYOUT,
        )
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(
        f"Extracted {result.extracted_packages} package(s), "
        f"{result.extracted_xml_files} XML file(s) into {USERTECHS}."
    )
    counts = result.sorted_counts
    summary = ", ".join(
        f"{name}={counts.get(name, 0)}"
        for name in ("Kuka", "MB", "NoProcCode", "NoDelivery")
    )
    print(f"Sorted UserTech ({summary}) into {SORTED_USERTECHS}.")
    if result.errors:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
