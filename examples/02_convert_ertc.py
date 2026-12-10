"""Step 2: create ERTC Technology#*.xml from extracted UserTech XML.

Folders: ``examples/folders.py``. Same step: ``python -m mbolp convert``.
"""

from __future__ import annotations

import logging
import sys

from folders import CONFIG, LAYOUT, SORTED_TECHNOLOGY_XML, TECHNOLOGY_XML, USERTECHS

from mbolp import convert_usertech_to_ertc


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = convert_usertech_to_ertc(
            USERTECHS,
            TECHNOLOGY_XML,
            sorted_output=SORTED_TECHNOLOGY_XML,
            config=CONFIG,
            layout=LAYOUT,
        )
    except (FileNotFoundError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(result)
    if result.failures:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
