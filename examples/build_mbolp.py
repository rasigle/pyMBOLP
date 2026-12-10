"""Build script: run extract, convert, source, and docs in one go.

V5 steps need an open DELMIA session. Set ``INCLUDE_V5 = True`` to add them,
or run ``examples/03_create_v5_process_actions.py`` and
``examples/04_create_v5_nonprocess_actions.py`` yourself.

Folders: ``examples/folders.py``. Same combined run:
``python -m mbolp build`` / ``python -m mbolp build --v5``.
"""

from __future__ import annotations

import logging
import sys

from folders import KOP_FOLDER, LAYOUT, TEMPLATE

from mbolp import build

INCLUDE_V5 = False


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = build(
            kops=KOP_FOLDER,
            layout=LAYOUT,
            include_v5=INCLUDE_V5,
            pptx_template=TEMPLATE,
        )
    except (FileNotFoundError, RuntimeError, TypeError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print("Ran: " + ", ".join(result.steps))
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
