"""Step 5: document created UserTech and ERTC XML (markdown + PowerPoint).

Writes a summary table plus per-technology tables of ActionCommands
(process) and inline forms (non-process), including Process Code, Tech
code, and taggroup name. Folders: ``examples/folders.py``. Same step:
``python -m mbolp docs``.
"""

from __future__ import annotations

import logging
import sys

from folders import CONFIG, DOCS, LAYOUT, TECHNOLOGY_XML, TEMPLATE, USERTECHS

from mbolp import document_xmls


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    try:
        result = document_xmls(
            usertechs=USERTECHS,
            ertc=TECHNOLOGY_XML,
            output=DOCS,
            config=CONFIG,
            template=TEMPLATE,
            layout=LAYOUT,
        )
    except (FileNotFoundError, OSError) as exc:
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
