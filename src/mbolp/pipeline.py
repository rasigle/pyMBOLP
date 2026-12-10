"""Run MBOLP steps one at a time or as a build.

Each name in :data:`STEPS` is also a ``python -m mbolp`` subcommand and a
numbered example under ``examples/``. :func:`build` is the combined script
(extract, convert, source, docs; V5 steps opt-in).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from mbolp.paths import Layout, default_layout
from mbolp.report.document import document_xmls
from mbolp.steps.convert import convert_usertech_to_ertc
from mbolp.steps.extract import extract_usertech
from mbolp.steps.source import assemble_source_folder
from mbolp.steps.v5 import create_nonprocess_actions, create_process_actions

logger = logging.getLogger(__name__)

STEPS = (
    "extract",
    "convert",
    "source",
    "v5-process",
    "v5-nonprocess",
    "docs",
)

DEFAULT_BUILD_STEPS = ("extract", "convert", "source", "docs")


@dataclass
class BuildResult:
    steps: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    details: dict[str, object] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def run_steps(
    steps: Sequence[str],
    *,
    kops: Path | str | None = None,
    layout: Layout | None = None,
    existing_task: str = "keep",
    pptx_template: Path | str | None = None,
    skip_v5: bool = False,
) -> BuildResult:
    """Run named steps in order. Unknown names are errors."""
    workspace = layout or default_layout()
    result = BuildResult()
    for step in steps:
        name = step.strip().casefold()
        if name not in STEPS:
            result.errors.append(
                f"Unknown step {step!r}. Choose from: {', '.join(STEPS)}."
            )
            continue
        if skip_v5 and name.startswith("v5-"):
            logger.info("Skipping %s.", name)
            continue
        try:
            result.details[name] = _run_one(
                name,
                workspace,
                kops=kops,
                existing_task=existing_task,
                pptx_template=pptx_template,
            )
            result.steps.append(name)
        except (FileNotFoundError, RuntimeError, TypeError, ValueError, OSError) as exc:
            message = f"Step {name}: {exc}"
            logger.exception(message)
            result.errors.append(message)
            break
    return result


def build(
    *,
    kops: Path | str | None = None,
    layout: Layout | None = None,
    include_v5: bool = False,
    existing_task: str = "keep",
    pptx_template: Path | str | None = None,
) -> BuildResult:
    """Build script: extract, convert, source, document. V5 steps are opt-in."""
    steps: tuple[str, ...] = STEPS if include_v5 else DEFAULT_BUILD_STEPS
    return run_steps(
        steps,
        kops=kops,
        layout=layout,
        existing_task=existing_task,
        pptx_template=pptx_template,
        skip_v5=not include_v5,
    )


def _run_one(
    name: str,
    layout: Layout,
    *,
    kops: Path | str | None,
    existing_task: str,
    pptx_template: Path | str | None,
) -> object:
    if name == "extract":
        source = Path(kops) if kops is not None else layout.kops
        return extract_usertech(
            source,
            layout.usertechs,
            sorted_output=layout.sorted_usertechs,
            layout=layout,
        )
    if name == "convert":
        return convert_usertech_to_ertc(
            layout=layout,
            sorted_output=layout.sorted_ertc,
        )
    if name == "source":
        return assemble_source_folder(layout=layout)
    if name == "v5-process":
        return create_process_actions(layout=layout, existing_task=existing_task)
    if name == "v5-nonprocess":
        return create_nonprocess_actions(layout=layout, existing_task=existing_task)
    if name == "docs":
        return document_xmls(layout=layout, template=pptx_template)
    raise ValueError(name)
