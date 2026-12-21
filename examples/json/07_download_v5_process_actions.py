"""Optional: download created V5 process tasks using ``config/MasterConfig.json``.

Not part of the default pipeline. Reads ``Settings.DefaultFolders`` and
``Settings.V5Actions.TaskName``. Same step: ``python -m mbolp v5-download-process``.
Needs an open DELMIA CATProcess with the process tasks already created.
Each RobotTask is written as OLP XML into its own subfolder.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mbolp import download_process_actions
from mbolp.paths import Layout

MASTER_CONFIG = Path(__file__).resolve().parents[2] / "config" / "MasterConfig.json"


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    layout = Layout.from_root(config=MASTER_CONFIG)
    try:
        result = download_process_actions(layout=layout)
    except (FileNotFoundError, RuntimeError, TypeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Downloaded {len(result.files)} task(s) into {result.output}.")
    if result.errors:
        for error in result.errors:
            print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
