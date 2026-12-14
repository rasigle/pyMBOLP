"""Optional: V5 non-process actions using ``config/MasterConfig.json``.

Not part of the default pipeline. Reads ``Settings.DefaultFolders`` and
``Settings.V5Actions.ExistingTask``. Same step: ``python -m mbolp v5-nonprocess``.
Needs an open DELMIA CATProcess.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mbolp import create_nonprocess_actions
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
        result = create_nonprocess_actions(
            layout=layout,
            existing_task=settings.v5_actions.existing_task,
        )
    except (RuntimeError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(result.message)
    if result.apply is not None:
        for error in result.apply.errors:
            print(error, file=sys.stderr)
        return 2 if result.apply.errors else 0
    for path in result.xml_files:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
