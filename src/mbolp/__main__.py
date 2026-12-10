"""CLI: ``python -m mbolp <step>`` or ``python -m mbolp build``."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from mbolp.actions import ExistingTaskAction
from mbolp.paths import Layout, default_layout
from mbolp.pipeline import STEPS, build, run_steps
from mbolp.report.document import document_xmls
from mbolp.steps.convert import convert_usertech_to_ertc
from mbolp.steps.extract import extract_usertech
from mbolp.steps.source import assemble_source_folder
from mbolp.steps.v5 import create_nonprocess_actions, create_process_actions


def _add_root(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Checkout root (default: this repo).",
    )


def _add_existing_task(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--existing-task",
        choices=[item.value for item in ExistingTaskAction],
        default=ExistingTaskAction.KEEP.value,
        help="How to treat an existing RobotTask in V5 steps.",
    )


def _add_template(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--template",
        type=Path,
        default=None,
        help=(
            "PowerPoint template (.potx or .pptx) for the docs step. "
            "Default: config/MBOLP.potx if that file exists."
        ),
    )


def _layout(args: argparse.Namespace) -> Layout:
    if getattr(args, "root", None) is not None:
        return Layout.from_root(args.root)
    return default_layout()


def _print_errors(errors: list[str]) -> None:
    for error in errors:
        print(error, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "MBOLP: extract UserTech from KOP files, convert to ERTC XML, "
            "write V5 actions, assemble source files, and document the result. "
            "Each step runs on its own. ``build`` runs extract, convert, source, "
            "and docs together."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    extract_parser = sub.add_parser(
        "extract", help="Step 1: extract UserTech XML from .kop files."
    )
    _add_root(extract_parser)
    extract_parser.add_argument(
        "--kops",
        type=Path,
        default=None,
        help="Folder of .kop files (default: work/kops).",
    )
    extract_parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="UserTech output folder (default: work/01_UserTechs).",
    )
    extract_parser.add_argument(
        "--sorted-output",
        type=Path,
        default=None,
        help=(
            "Flat SortedUserTechs folder (default: work/02_SortedUserTechs, or "
            "a SortedUserTechs sibling of --output)."
        ),
    )
    extract_parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="MasterConfig.json (default: config/MasterConfig.json).",
    )

    convert_parser = sub.add_parser(
        "convert", help="Step 2: create ERTC Technology#*.xml from UserTech."
    )
    _add_root(convert_parser)
    convert_parser.add_argument(
        "--usertechs",
        type=Path,
        default=None,
        help="Extracted UserTech tree (default: work/01_UserTechs).",
    )
    convert_parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="ERTC output folder (default: work/03_TechnologyXML).",
    )
    convert_parser.add_argument(
        "--sorted-output",
        type=Path,
        default=None,
        help=(
            "Flat Technology XML folder (default: work/04_SortedTechnologyXML, "
            "or a SortedTechnologyXML sibling of --output)."
        ),
    )
    convert_parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="MasterConfig.json (default: config/MasterConfig.json).",
    )

    source_parser = sub.add_parser(
        "source",
        help="Copy UserTech XML, Technology XML, and MasterConfig into work/06_Source.",
    )
    _add_root(source_parser)
    source_parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Source snapshot folder (default: work/06_Source).",
    )

    process_parser = sub.add_parser(
        "v5-process", help="Step 3: create V5 actions from Technology XML."
    )
    _add_root(process_parser)
    _add_existing_task(process_parser)
    process_parser.add_argument(
        "--folder",
        type=Path,
        default=None,
        help="Folder of Technology#*.xml (default: work/03_TechnologyXML).",
    )

    nonprocess_parser = sub.add_parser(
        "v5-nonprocess",
        help="Step 4: create V5 actions for non-process UserTech XML.",
    )
    _add_root(nonprocess_parser)
    _add_existing_task(nonprocess_parser)
    nonprocess_parser.add_argument(
        "--usertechs",
        type=Path,
        default=None,
        help="Extracted UserTech tree (default: work/01_UserTechs).",
    )
    nonprocess_parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="MasterConfig.json (default: config/MasterConfig.json).",
    )

    docs_parser = sub.add_parser("docs", help="Step 5: write XML documentation.")
    _add_root(docs_parser)
    docs_parser.add_argument(
        "--usertechs",
        type=Path,
        default=None,
        help="Extracted UserTech tree (default: work/01_UserTechs).",
    )
    docs_parser.add_argument(
        "--ertc",
        type=Path,
        default=None,
        help="ERTC Technology XML folder (default: work/03_TechnologyXML).",
    )
    docs_parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Documentation folder (default: work/05_docs).",
    )
    docs_parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="MasterConfig.json (default: config/MasterConfig.json).",
    )
    docs_parser.add_argument(
        "--no-pptx",
        action="store_true",
        help="Write markdown only.",
    )
    _add_template(docs_parser)

    build_parser = sub.add_parser(
        "build",
        help="Run extract, convert, source, and docs. Add --v5 to include V5 steps.",
    )
    _add_root(build_parser)
    _add_existing_task(build_parser)
    build_parser.add_argument(
        "--kops",
        type=Path,
        default=None,
        help="Folder of .kop files (default: work/kops).",
    )
    build_parser.add_argument(
        "--v5",
        action="store_true",
        help="Also run V5 process and non-process steps (needs an open DELMIA).",
    )
    _add_template(build_parser)

    run_parser = sub.add_parser(
        "run",
        help="Run selected steps in order, e.g. --steps extract convert.",
    )
    _add_root(run_parser)
    _add_existing_task(run_parser)
    run_parser.add_argument(
        "--kops",
        type=Path,
        default=None,
        help="Folder of .kop files for the extract step (default: work/kops).",
    )
    run_parser.add_argument(
        "--steps",
        nargs="+",
        metavar="STEP",
        required=True,
        choices=list(STEPS),
        help=f"One or more of: {', '.join(STEPS)}.",
    )
    _add_template(run_parser)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    layout = _layout(args)
    try:
        return _dispatch(args, layout)
    except (FileNotFoundError, RuntimeError, TypeError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1


def _dispatch(args: argparse.Namespace, layout: Layout) -> int:
    command = args.command
    if command == "extract":
        source = args.kops if args.kops is not None else layout.kops
        target = args.output if args.output is not None else None
        extracted = extract_usertech(
            source,
            target,
            sorted_output=args.sorted_output,
            config=args.config,
            layout=layout,
        )
        written = getattr(extracted, "usertechs", None) or target
        print(
            f"Extracted {extracted.extracted_packages} package(s), "
            f"{extracted.extracted_xml_files} XML file(s) into {written}."
        )
        counts = getattr(extracted, "sorted_counts", None) or {}
        if counts or getattr(extracted, "sorted_usertechs", None) is not None:
            summary = ", ".join(
                f"{name}={counts.get(name, 0)}"
                for name in ("Kuka", "MB", "NoProcCode", "NoDelivery")
            )
            print(f"Sorted UserTech ({summary}) into {extracted.sorted_usertechs}.")
        if extracted.errors:
            for error in extracted.errors:
                print(f"{error.kop_file}: {error.error}", file=sys.stderr)
            return 2
        return 0
    if command == "convert":
        converted = convert_usertech_to_ertc(
            args.usertechs,
            args.output,
            sorted_output=args.sorted_output,
            config=args.config,
            layout=layout,
        )
        print(converted)
        return 2 if converted.failures else 0
    if command == "source":
        assembled = assemble_source_folder(output=args.output, layout=layout)
        print(
            f"Copied {assembled.copied_files} source file(s) into {assembled.output}."
        )
        _print_errors(assembled.errors)
        return 0 if assembled.ok else 2
    if command == "v5-process":
        process = create_process_actions(
            args.folder,
            existing_task=args.existing_task,
            layout=layout,
        )
        print(
            f"Created {process.tasks} task(s), {process.operations} operation(s), "
            f"{process.actions} action(s), {process.motions} motion(s)."
        )
        _print_errors(process.errors)
        return 2 if process.errors else 0
    if command == "v5-nonprocess":
        nonprocess = create_nonprocess_actions(
            args.usertechs,
            config=args.config,
            layout=layout,
            existing_task=args.existing_task,
        )
        print(nonprocess.message)
        if nonprocess.apply is not None:
            print(
                f"Created {nonprocess.apply.tasks} task(s), "
                f"{nonprocess.apply.operations} operation(s), "
                f"{nonprocess.apply.actions} action(s), "
                f"{nonprocess.apply.motions} motion(s)."
            )
            _print_errors(nonprocess.apply.errors)
            return 2 if nonprocess.apply.errors else 0
        for path in nonprocess.xml_files:
            print(path)
        return 0
    if command == "docs":
        docs = document_xmls(
            usertechs=args.usertechs,
            ertc=args.ertc,
            output=args.output,
            config=args.config,
            template=args.template,
            layout=layout,
            write_powerpoint=not args.no_pptx,
        )
        if docs.markdown is not None:
            print(f"Markdown: {docs.markdown}")
        if docs.powerpoint is not None:
            print(f"PowerPoint: {docs.powerpoint}")
        _print_errors(docs.errors)
        return 0 if docs.ok else 2
    if command == "build":
        built = build(
            kops=args.kops,
            layout=layout,
            include_v5=args.v5,
            existing_task=args.existing_task,
            pptx_template=args.template,
        )
        print("Ran: " + ", ".join(built.steps))
        _print_errors(built.errors)
        return 0 if built.ok else 2
    if command == "run":
        ran = run_steps(
            args.steps,
            kops=args.kops,
            layout=layout,
            existing_task=args.existing_task,
            pptx_template=args.template,
        )
        print("Ran: " + ", ".join(ran.steps))
        _print_errors(ran.errors)
        return 0 if ran.ok else 2
    raise ValueError(command)


if __name__ == "__main__":
    raise SystemExit(main())
