"""Run MBOLP steps one at a time or as a build.

Each name in :data:`STEPS` is also a ``python -m mbolp`` subcommand and a
numbered example under ``examples/local`` and ``examples/json``.
:func:`build` is the combined script (extract, convert, source, docs;
V5 steps opt-in).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from mbolp.config import Settings, load_settings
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
    "docs",
    "v5-process",
    "v5-nonprocess",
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
    existing_task: str | None = None,
    pptx_template: Path | str | None = None,
    skip_v5: bool = False,
    write_powerpoint: bool | None = None,
) -> BuildResult:
    """Run named steps in order. Unknown names are errors.

    Omitted ``kops`` comes from ``InputData.KUKAUserTechKopPackagesRootPath``.
    The assemble step writes ``InputData.MBOLPTargetPath``. Omitted
    ``existing_task``, ``pptx_template``, and ``write_powerpoint`` come
    from ``Settings.V5Actions``, ``Settings.Documentation``, and
    ``Settings.DefaultFolders``.
    """
    workspace = layout or default_layout()
    settings = load_settings(workspace.config)
    task = settings.v5_actions.existing_task if existing_task is None else existing_task
    write = (
        settings.documentation.write_powerpoint
        if write_powerpoint is None
        else write_powerpoint
    )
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
                existing_task=task,
                pptx_template=pptx_template,
                write_powerpoint=write,
            )
            result.steps.append(name)
        except (RuntimeError, TypeError, ValueError, OSError) as exc:
            message = f"Step {name}: {exc}"
            logger.exception(message)
            result.errors.append(message)
            break
    return result


def build(
    *,
    kops: Path | str | None = None,
    layout: Layout | None = None,
    include_v5: bool | None = None,
    existing_task: str | None = None,
    pptx_template: Path | str | None = None,
    steps: Sequence[str] | None = None,
    write_powerpoint: bool | None = None,
) -> BuildResult:
    """Build from MasterConfig. V5 steps follow ``Settings.V5Actions`` unless overridden."""
    workspace = layout or default_layout()
    settings = load_settings(workspace.config)
    chosen = _resolve_build_steps(settings, steps=steps, include_v5=include_v5)
    return run_steps(
        chosen,
        kops=kops,
        layout=workspace,
        existing_task=existing_task,
        pptx_template=pptx_template,
        write_powerpoint=write_powerpoint,
    )


def _resolve_build_steps(
    settings: Settings,
    *,
    steps: Sequence[str] | None,
    include_v5: bool | None,
) -> tuple[str, ...]:
    explicit = steps is not None
    if explicit:
        chosen = tuple(str(item).strip() for item in steps if str(item).strip())
    elif settings.build.steps:
        chosen = settings.build.steps
    else:
        chosen = DEFAULT_BUILD_STEPS
    add_v5 = include_v5
    if add_v5 is None:
        add_v5 = False if explicit else settings.v5_actions.include_v5
    if add_v5:
        return _with_v5_steps(chosen)
    if include_v5 is False:
        return tuple(name for name in chosen if not name.startswith("v5-"))
    return chosen


def _with_v5_steps(steps: Sequence[str]) -> tuple[str, ...]:
    chosen = list(steps)
    for name in STEPS:
        if name.startswith("v5-") and name not in chosen:
            if "docs" in chosen:
                chosen.insert(chosen.index("docs"), name)
            else:
                chosen.append(name)
    return tuple(chosen)


def _run_one(
    name: str,
    layout: Layout,
    *,
    kops: Path | str | None,
    existing_task: str,
    pptx_template: Path | str | None,
    write_powerpoint: bool,
) -> object:
    if name == "extract":
        return extract_usertech(
            kops,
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
        return document_xmls(
            layout=layout,
            template=pptx_template,
            write_powerpoint=write_powerpoint,
        )
    raise ValueError(name)
