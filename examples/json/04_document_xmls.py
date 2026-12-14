"""Step 4: document UserTech and ERTC XML using ``config/MasterConfig.json``.

Reads ``Settings.DefaultFolders`` and ``Settings.Documentation``
(``PptxTemplate``, ``WritePowerPoint``). Same step: ``python -m mbolp docs``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mbolp import document_xmls
from mbolp.config import load_settings
from mbolp.paths import Layout

MASTER_CONFIG = Path(__file__).resolve().parents[2] / "config" / "MasterConfig.json"


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    layout = Layout.from_root(config=MASTER_CONFIG)
    settings = load_settings(MASTER_CONFIG)
    try:
        result = document_xmls(
            layout=layout,
            write_powerpoint=settings.documentation.write_powerpoint,
        )
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1
    if result.markdown is not None:
        print(f"Markdown: {result.markdown}")
    if result.powerpoint is not None:
        print(f"PowerPoint: {result.powerpoint}")
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
