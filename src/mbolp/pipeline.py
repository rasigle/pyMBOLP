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

from mbolp.config import (
    Settings,
    clean_layout_dirs,
    load_settings,
    output_fields_for_steps,
)
from mbolp.paths import Layout, default_layout
from mbolp.report.document import document_xmls
from mbolp.steps.convert import convert_usertech_to_ertc
from mbolp.steps.extract import extract_usertech
from mbolp.steps.source import assemble_source_folder
from mbolp.steps.v5 import (
    create_nonprocess_actions,
    create_process_actions,
    download_process_actions,
)

logger = logging.getLogger(__name__)

STEPS = (
    "extract",
    "convert",
    "source",
    "docs",
    "v5-process",
    "v5-nonprocess",
    "v5-download-process",
)


@dataclass
class BuildResult:
    steps: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    details: dict[str, object] = field(default_factory=dict)
    cleaned: list[Path] = field(default_factory=list)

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
    clean: bool | None = None,
) -> BuildResult:
    """Run named steps in order. Unknown names are errors.

    Omitted ``kops`` comes from ``InputData.KUKAUserTechKopPackagesRootPath``.
    The assemble step writes ``xml/`` and ``Config-Files/`` under
    ``InputData.MBOLPTargetPath``. Omitted
    ``existing_task``, ``pptx_template``, and ``write_powerpoint`` come
    from ``Settings.V5Actions``, ``Settings.Documentation``, and
    ``Settings.DefaultFolders``. ``clean`` defaults to
    ``Settings.Build.Clean`` and removes the output folders of the
    named steps before they run.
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
    if _should_clean(clean, settings):
        result.cleaned = clean_layout_dirs(workspace, *output_fields_for_steps(steps))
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
    clean: bool | None = None,
) -> BuildResult:
    """Build from MasterConfig. V5 steps follow ``Settings.V5Actions`` unless overridden.

    ``clean`` defaults to ``Settings.Build.Clean``. When true, every
    intermediate work folder and ``InputData.MBOLPTargetPath`` is removed
    before the enabled steps run.
    """
    workspace = layout or default_layout()
    settings = load_settings(workspace.config)
    chosen = _resolve_build_steps(settings, steps=steps, include_v5=include_v5)
    do_clean = _should_clean(clean, settings)
    cleaned = clean_layout_dirs(workspace) if do_clean else []
    result = run_steps(
        chosen,
        kops=kops,
        layout=workspace,
        existing_task=existing_task,
        pptx_template=pptx_template,
        write_powerpoint=write_powerpoint,
        clean=False,
    )
    result.cleaned = cleaned
    return result


def _should_clean(clean: bool | None, settings: Settings) -> bool:
    return settings.build.clean if clean is None else clean


def _resolve_build_steps(
    settings: Settings,
    *,
    steps: Sequence[str] | None,
    include_v5: bool | None,
) -> tuple[str, ...]:
    if steps is not None:
        chosen = tuple(str(item).strip() for item in steps if str(item).strip())
    else:
        chosen = settings.build.steps
    if include_v5 is True:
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
    if name == "v5-download-process":
        return download_process_actions(layout=layout)
    if name == "docs":
        return document_xmls(
            layout=layout,
            template=pptx_template,
            write_powerpoint=write_powerpoint,
        )
    raise ValueError(name)
