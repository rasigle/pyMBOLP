"""Build the pipeline from ``config/MasterConfig.json``.

``InputData`` supplies the KOP folder and assembled package path.
``Settings`` supplies work folders, conversion, steps, V5, and docs.
Same run: ``python -m mbolp build``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mbolp import build
from mbolp.paths import Layout

MASTER_CONFIG = Path(__file__).resolve().parents[2] / "config" / "MasterConfig.json"


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = build(layout=Layout.from_root(config=MASTER_CONFIG))
    except (RuntimeError, TypeError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print("Ran: " + ", ".join(result.steps))
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
