"""Optional: create V5 process actions using ``config/MasterConfig.json``.

Not part of the default pipeline. Reads ``Settings.DefaultFolders`` and
``Settings.V5Actions.ExistingTask``. Same step: ``python -m mbolp v5-process``.
Needs an open DELMIA CATProcess.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mbolp import create_process_actions
from mbolp.config import load_settings
from mbolp.paths import Layout

MASTER_CONFIG = Path(__file__).resolve().parents[2] / "config" / "MasterConfig.json"
# Motion operations use these controller profiles, not Default.
# Missing Tool[1] / Base[1] are created with a zero pose.
TOOL_NUMBER = 1
BASE_NUMBER = 1


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    layout = Layout.from_root(config=MASTER_CONFIG)
    settings = load_settings(MASTER_CONFIG)
    try:
        result = create_process_actions(
            layout=layout,
            existing_task=settings.v5_actions.existing_task,
            tool_number=TOOL_NUMBER,
            base_number=BASE_NUMBER,
        )
    except (FileNotFoundError, RuntimeError, TypeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(
        f"Created {result.tasks} task(s), {result.operations} operation(s), "
        f"{result.actions} action(s), {result.motions} motion(s)."
    )
    if result.errors:
        for error in result.errors:
            print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
