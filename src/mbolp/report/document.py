"""Step 5: document extracted UserTech XML and generated ERTC technology XML."""

from __future__ import annotations

import logging
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

from mbolp.config import iter_nonprocess_xmls, load_master_config, load_sort_rules
from mbolp.paths import Layout, default_layout
from mbolp.report.summaries import (
    KIND_PROCESS,
    CommandRow,
    TechSummary,
    collect_nonprocess_summaries,
    collect_process_summaries,
)

logger = logging.getLogger(__name__)

_TEMPLATE_SUFFIXES = {".potx", ".pptx", ".pot", ".pptm", ".potm"}
_TITLE_LAYOUT_HINTS = ("title slide", "titelfolie", "title")
_CONTENT_LAYOUT_HINTS = ("title and content", "titel und inhalt", "content")
_TEMPLATE_CONTENT_TYPES = (
    (
        b"application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
        b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    ),
    (
        b"application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
        b"application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
    ),
)
_TABLE_PAGE_SIZE = 12
_HEADER_RGB = (31, 78, 121)
_HEADER_TEXT_RGB = (255, 255, 255)
_BODY_RGB = (0, 0, 0)
_ALT_FILL_RGB = (232, 240, 247)
_PLACEHOLDER_PROMPTS = (
    "click to add",
    "text hinzufügen",
    "mastertextformat",
    "klicken, um text",
    "add text",
)

_PROCESS_SUMMARY_TITLE = "Summary: UserTech packages with process mapping"
_NONPROCESS_SUMMARY_TITLE = "Summary: UserTech packages without process mapping"
_PROCESS_SUMMARY_HEADERS = (
    "UserTech",
    "Version",
    "Process Code",
    "Tech code",
    "Taggroup name",
    "Commands",
    "Technology file",
)
_NONPROCESS_SUMMARY_HEADERS = (
    "UserTech",
    "Version",
    "Commands",
    "KUKA UserTech xmls",
)
_PROCESS_HEADERS = (
    "Name",
    "Inline form",
)
_NONPROCESS_HEADERS = (
    "Name",
    "Application",
    "Key",
)


@dataclass(frozen=True, slots=True)
class NonprocessPackage:
    """One KUKA UserTech package, combining every XML file in that package."""

    package: str
    version: str
    bucket: str
    xmls: tuple[str, ...]
    paths: tuple[Path, ...]
    commands: tuple[CommandRow, ...]


@dataclass
class DocumentResult:
    markdown: Path | None = None
    powerpoint: Path | None = None
    template: Path | None = None
    process_xmls: tuple[Path, ...] = ()
    nonprocess_xmls: tuple[Path, ...] = ()
    process_summaries: tuple[TechSummary, ...] = ()
    nonprocess_summaries: tuple[TechSummary, ...] = ()
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def document_xmls(
    *,
    usertechs: Path | str | None = None,
    ertc: Path | str | None = None,
    output: Path | str | None = None,
    config: Path | str | None = None,
    template: Path | str | None = None,
    layout: Layout | None = None,
    write_powerpoint: bool = True,
) -> DocumentResult:
    """Write a markdown index and, when python-pptx is installed, a PowerPoint.

    ``template`` is a ``.potx`` or ``.pptx`` file. When omitted,
    ``config/MBOLP.potx`` is used if that file exists.
    """
    workspace = layout or default_layout()
    usertech_root = Path(usertechs) if usertechs is not None else workspace.usertechs
    ertc_root = Path(ertc) if ertc is not None else workspace.ertc
    docs = Path(output) if output is not None else workspace.docs
    mapping = Path(config) if config is not None else workspace.config
    template_path = resolve_pptx_template(template, workspace)
    docs.mkdir(parents=True, exist_ok=True)

    process_xmls = (
        tuple(sorted(ertc_root.rglob("Technology#*.xml"))) if ertc_root.is_dir() else ()
    )
    maps = load_master_config(mapping) if mapping.is_file() else None
    rules = load_sort_rules(mapping) if mapping.is_file() else None
    nonprocess = (
        tuple(iter_nonprocess_xmls(usertech_root, maps, rules=rules))
        if maps is not None and usertech_root.is_dir()
        else ()
    )
    process_summaries = collect_process_summaries(process_xmls, maps, rules)
    nonprocess_summaries = collect_nonprocess_summaries(nonprocess, maps, rules)

    result = DocumentResult(
        process_xmls=process_xmls,
        nonprocess_xmls=nonprocess,
        process_summaries=process_summaries,
        nonprocess_summaries=nonprocess_summaries,
        template=template_path,
    )
    result.markdown = _write_markdown(
        docs / "xml_index.md", process_summaries, nonprocess_summaries
    )
    logger.info("Wrote documentation index %s.", result.markdown)
    if write_powerpoint:
        try:
            import pptx  # noqa: F401
        except ImportError:
            logger.warning(
                "python-pptx is not installed; skipped PowerPoint (markdown only)."
            )
            return result
        try:
            result.powerpoint = _write_powerpoint(
                docs / "xml_index.pptx",
                process_summaries,
                nonprocess_summaries,
                template=template_path,
            )
            logger.info("Wrote PowerPoint %s.", result.powerpoint)
        except OSError as exc:
            message = f"Could not write PowerPoint: {exc}"
            logger.exception(message)
            result.errors.append(message)
    return result


def resolve_pptx_template(
    template: Path | str | None, layout: Layout | None = None
) -> Path | None:
    """Return the PowerPoint template path, or ``None`` to use the blank default."""
    if template is not None:
        path = Path(template)
        if not path.is_file():
            raise FileNotFoundError(f"PowerPoint template not found: {path}")
        _require_template_suffix(path)
        return path
    workspace = layout or default_layout()
    default = workspace.pptx_template
    if default.is_file():
        _require_template_suffix(default)
        return default
    return None


def _require_template_suffix(path: Path) -> None:
    suffix = path.suffix.lower()
    if suffix not in _TEMPLATE_SUFFIXES:
        raise ValueError(
            f"PowerPoint template must be .potx or .pptx; got {path.suffix or path.name}."
        )


def _write_markdown(
    path: Path,
    process: tuple[TechSummary, ...],
    nonprocess: tuple[TechSummary, ...],
) -> Path:
    lines = [
        "# MBOLP XML documentation",
        "",
        f"Process ERTC files: {len(process)}",
        f"Non-process UserTech files: {len(nonprocess)}",
        "",
        "## Summary",
        "",
    ]
    lines.extend(["### Process", ""])
    lines.extend(
        _markdown_table(_PROCESS_SUMMARY_HEADERS, _process_summary_rows(process))
    )
    lines.extend(["", "### Non-process", ""])
    lines.extend(
        _markdown_table(
            _NONPROCESS_SUMMARY_HEADERS, _nonprocess_summary_rows(nonprocess)
        )
    )
    lines.extend(["", "## Process technologies", ""])
    if process:
        for summary in process:
            lines.extend(_markdown_tech_section(summary))
    else:
        lines.extend(["(none)", ""])
    lines.extend(["## Non-process UserTech", ""])
    packages = _nonprocess_packages(nonprocess)
    if packages:
        for package in packages:
            lines.extend(_markdown_nonprocess_package_section(package))
    else:
        lines.extend(["(none)", ""])
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _markdown_tech_section(summary: TechSummary) -> list[str]:
    heading = f"### {summary.proc_text or summary.title} — {summary.title}"
    if summary.source_name:
        heading += f" (`{summary.source_name}`)"
    lines = [
        heading,
        "",
        (
            f"- UserTech package: `{summary.package}`"
            if summary.package
            else "- UserTech package: (unknown)"
        ),
    ]
    if summary.package_version:
        lines.append(f"- Version: {summary.package_version}")
    lines.extend(
        [
            f"- Process Code: {summary.proc_text or '(none)'}",
            f"- Tech code: {summary.tk or '(none)'}",
            f"- Taggroup name: {summary.tag_group_text or '(none)'}",
        ]
    )
    if summary.bucket:
        lines.append(f"- Sort bucket: {summary.bucket}")
    lines.append(f"- File: `{summary.source_path.as_posix()}`")
    lines.append("")
    headers = _PROCESS_HEADERS if summary.kind == KIND_PROCESS else _NONPROCESS_HEADERS
    lines.extend(_markdown_table(headers, _command_rows(summary)))
    lines.append("")
    return lines


def _markdown_nonprocess_package_section(package: NonprocessPackage) -> list[str]:
    lines = [
        f"### {package.package}",
        "",
        (
            f"- UserTech package: `{package.package}`"
            if package.package
            else "- UserTech package: (unknown)"
        ),
    ]
    if package.version:
        lines.append(f"- Version: {package.version}")
    if package.bucket:
        lines.append(f"- Sort bucket: {package.bucket}")
    xmls = ", ".join(f"`{name}`" for name in package.xmls) or "(none)"
    lines.append(f"- KUKA UserTech xmls: {xmls}")
    lines.append("")
    lines.extend(
        _markdown_table(_NONPROCESS_HEADERS, _nonprocess_command_rows(package.commands))
    )
    lines.append("")
    return lines


def _process_summary_rows(summaries: tuple[TechSummary, ...]) -> list[tuple[str, ...]]:
    if not summaries:
        return [("(none)", "", "", "", "", "", "")]
    return [
        (
            item.package or item.title,
            item.package_version,
            item.proc_text,
            item.tk,
            item.tag_group_text,
            str(len(item.commands)),
            item.source_name,
        )
        for item in summaries
    ]


def _nonprocess_packages(
    summaries: tuple[TechSummary, ...],
) -> tuple[NonprocessPackage, ...]:
    grouped: dict[tuple[str, str], list[TechSummary]] = {}
    order: list[tuple[str, str]] = []
    for item in summaries:
        key = (item.package or item.title, item.package_version)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(item)
    packages: list[NonprocessPackage] = []
    for key in order:
        items = grouped[key]
        packages.append(
            NonprocessPackage(
                package=key[0],
                version=key[1],
                bucket=next((item.bucket for item in items if item.bucket), ""),
                xmls=tuple(item.source_name for item in items),
                paths=tuple(item.source_path for item in items),
                commands=tuple(command for item in items for command in item.commands),
            )
        )
    return tuple(packages)


def _nonprocess_summary_rows(
    summaries: tuple[TechSummary, ...],
) -> list[tuple[str, ...]]:
    packages = _nonprocess_packages(summaries)
    if not packages:
        return [("(none)", "", "", "")]
    return [
        (
            package.package,
            package.version,
            str(len(package.commands)),
            ", ".join(package.xmls),
        )
        for package in packages
    ]


def _package_line(summary: TechSummary) -> str:
    parts: list[str] = []
    if summary.package:
        parts.append(f"UserTech package: {summary.package}")
    if summary.package_version:
        parts.append(f"Version: {summary.package_version}")
    return "    ".join(parts)


def _command_rows(summary: TechSummary) -> list[tuple[str, ...]]:
    if not summary.commands:
        width = len(
            _PROCESS_HEADERS if summary.kind == KIND_PROCESS else _NONPROCESS_HEADERS
        )
        empty = ("(none)",) + ("",) * (width - 1)
        return [empty]
    if summary.kind == KIND_PROCESS:
        return [_process_command_row(row) for row in summary.commands]
    return _nonprocess_command_rows(summary.commands)


def _nonprocess_command_rows(
    commands: tuple[CommandRow, ...],
) -> list[tuple[str, ...]]:
    if not commands:
        return [("(none)", "", "")]
    return [_nonprocess_command_row(row) for row in commands]


def _process_command_row(row: CommandRow) -> tuple[str, ...]:
    return (row.name, row.inline_form)


def _nonprocess_command_row(row: CommandRow) -> tuple[str, ...]:
    return (row.name, row.application, row.key)


def _markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    head = "| " + " | ".join(_md_cell(item) for item in headers) + " |"
    sep = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(_md_cell(item) for item in row) + " |" for row in rows]
    return [head, sep, *body]


def _md_cell(value: str) -> str:
    return (value or "").replace("|", "\\|").replace("\n", " ")


def _write_powerpoint(
    path: Path,
    process: tuple[TechSummary, ...],
    nonprocess: tuple[TechSummary, ...],
    *,
    template: Path | None,
) -> Path:
    from pptx.util import Inches

    deck = _load_presentation(template)
    if template is None:
        deck.slide_width = Inches(13.333)
        deck.slide_height = Inches(7.5)
    else:
        _clear_slides(deck)
        logger.info("Using PowerPoint template %s.", template)

    styled = template is None
    summary = (
        f"{len(process)} process Technology XML file(s), "
        f"{len(nonprocess)} non-process UserTech XML file(s)."
    )
    title_slide = deck.slides.add_slide(_title_layout(deck))
    _set_placeholder_text(
        title_slide, "MBOLP XML documentation", "center_title", "title"
    )
    _set_placeholder_text(title_slide, summary, "subtitle", "body")
    if process:
        _add_paged_table_slides(
            deck,
            _PROCESS_SUMMARY_TITLE,
            _PROCESS_SUMMARY_HEADERS,
            _process_summary_rows(process),
            styled=styled,
        )
    if nonprocess:
        _add_paged_table_slides(
            deck,
            _NONPROCESS_SUMMARY_TITLE,
            _NONPROCESS_SUMMARY_HEADERS,
            _nonprocess_summary_rows(nonprocess),
            styled=styled,
        )
    for item in process:
        _add_tech_table_slides(deck, item, styled=styled)
    for package in _nonprocess_packages(nonprocess):
        _add_nonprocess_package_slides(deck, package, styled=styled)
    deck.save(str(path))
    return path


def _add_tech_table_slides(deck: Any, summary: TechSummary, *, styled: bool) -> None:
    kind_label = "Process Code" if summary.kind == KIND_PROCESS else "Non-process"
    proc = summary.proc_text or summary.title
    heading = f"{kind_label}: {proc} — {summary.title}"
    headers = _PROCESS_HEADERS if summary.kind == KIND_PROCESS else _NONPROCESS_HEADERS
    info = _package_line(summary) if summary.kind == KIND_PROCESS else ""
    _add_paged_table_slides(
        deck,
        heading,
        headers,
        _command_rows(summary),
        styled=styled,
        info=info,
    )


def _add_nonprocess_package_slides(
    deck: Any, package: NonprocessPackage, *, styled: bool
) -> None:
    heading = f"Non-process: {package.package}"
    info = _package_line_from_parts(package.package, package.version)
    _add_paged_table_slides(
        deck,
        heading,
        _NONPROCESS_HEADERS,
        _nonprocess_command_rows(package.commands),
        styled=styled,
        info=info,
    )


def _package_line_from_parts(package: str, version: str) -> str:
    parts: list[str] = []
    if package:
        parts.append(f"UserTech package: {package}")
    if version:
        parts.append(f"Version: {version}")
    return "    ".join(parts)


def _add_paged_table_slides(
    deck: Any,
    heading: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    styled: bool,
    info: str = "",
) -> None:
    packed = [tuple(row) for row in rows]
    width, available = _estimate_table_metrics(deck, info=info)
    pages = _chunk_rows_to_fit(headers, packed, width, available)
    total = len(pages)
    for index, page in enumerate(pages, start=1):
        title = heading if total == 1 else f"{heading} ({index}/{total})"
        _add_table_slide(deck, title, headers, page, styled=styled, info=info)


def _chunk_rows_to_fit(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    width: Any,
    available: Any,
) -> list[list[tuple[str, ...]]]:

    if not rows:
        return [[]]
    header_h = _row_height_emu(tuple(headers), headers, width)
    pages: list[list[tuple[str, ...]]] = []
    current: list[tuple[str, ...]] = []
    used = header_h
    for row in rows:
        item = tuple(row)
        height = _row_height_emu(item, headers, width)
        overflow = current and int(used) + height > int(available)
        too_many = len(current) >= _TABLE_PAGE_SIZE
        if overflow or too_many:
            pages.append(current)
            current = [item]
            used = header_h + height
        else:
            current.append(item)
            used += height
    pages.append(current)
    return pages


def _column_weights(headers: Sequence[str]) -> list[float]:
    weights: list[float] = []
    for header in headers:
        key = header.casefold()
        if key in {"version", "commands"}:
            weights.append(0.9)
        elif key == "tech code":
            weights.append(0.95)
        elif key == "process code":
            weights.append(1.15)
        elif key == "usertech":
            weights.append(2.4)
        elif key in {"taggroup name", "technology file"}:
            weights.append(1.9)
        elif key == "kuka usertech xmls":
            weights.append(3.8)
        else:
            weights.append(1.3)
    return weights


def _row_height_emu(row: Sequence[str], headers: Sequence[str], width: Any) -> int:
    from pptx.util import Inches

    weights = _column_weights(headers)
    total = sum(weights) or 1.0
    width_in = int(width) / 914400
    lines = 1
    for value, weight in zip(row, weights, strict=True):
        col_in = width_in * (weight / total)
        chars_per_line = max(8, int(col_in * 9.5))
        text_len = len(value or "")
        lines = max(lines, max(1, (text_len + chars_per_line - 1) // chars_per_line))
    return max(int(Inches(0.28)), int(Inches(0.18)) * lines + int(Inches(0.06)))


def _estimate_table_metrics(deck: Any, *, info: str) -> tuple[Any, Any]:
    from pptx.util import Emu, Inches

    width = Emu(max(int(Inches(8.0)), int(deck.slide_width) - int(Inches(1.2))))
    available = Emu(max(int(Inches(3.5)), int(deck.slide_height) - int(Inches(2.6))))
    if info:
        available = Emu(max(int(Inches(1.0)), int(available) - int(Inches(0.38))))
    return width, available


def _add_table_slide(
    deck: Any,
    heading: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    styled: bool,
    info: str = "",
) -> None:
    from pptx.util import Emu, Inches, Pt

    slide = deck.slides.add_slide(_content_layout(deck))
    _set_placeholder_text(slide, heading, "title", "center_title")
    _drop_content_placeholders(slide)
    left, top, width, available = _table_box(slide, deck)
    if info:
        info_height = Inches(0.32)
        _add_info_line(slide, info, left=left, top=top, width=width, height=info_height)
        top = Emu(int(top) + int(info_height) + int(Inches(0.06)))
        available = Emu(
            max(int(Inches(1.0)), int(available) - int(info_height) - int(Inches(0.06)))
        )
    table_rows = [tuple(headers), *[tuple(row) for row in rows]]
    if len(table_rows) == 1:
        table_rows.append(("(none)",) + ("",) * (len(headers) - 1))
    row_heights = [_row_height_emu(row, headers, width) for row in table_rows]
    needed = sum(row_heights) + int(Inches(0.04))
    height = Emu(min(int(available), max(int(Inches(0.7)), needed)))
    shape = slide.shapes.add_table(
        len(table_rows),
        len(headers),
        left,
        top,
        width,
        height,
    )
    table = shape.table
    table.autofit = False
    weights = _column_weights(headers)
    total_weight = sum(weights) or 1.0
    raw_widths = [int(int(width) * weight / total_weight) for weight in weights]
    raw_widths[-1] = int(width) - sum(raw_widths[:-1])
    for index, col_width in enumerate(raw_widths):
        table.columns[index].width = max(col_width, 1)
    for index, row_height in enumerate(row_heights):
        table.rows[index].height = row_height
    font_size = Pt(12 if styled else 11)
    for row_index, row in enumerate(table_rows):
        for col_index, value in enumerate(row):
            cell = table.cell(row_index, col_index)
            cell.text = value
            _format_cell(
                cell,
                header=row_index == 0,
                alt=row_index % 2 == 0,
                size=font_size,
                styled=styled,
            )


def _format_cell(
    cell: Any, *, header: bool, alt: bool, size: Any, styled: bool
) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN

    try:
        cell.fill.solid()
        if header:
            cell.fill.fore_color.rgb = RGBColor(*_HEADER_RGB)
        elif alt:
            cell.fill.fore_color.rgb = RGBColor(*_ALT_FILL_RGB)
        else:
            cell.fill.fore_color.rgb = RGBColor(255, 255, 255)
    except (AttributeError, TypeError, ValueError):
        pass
    try:
        cell.text_frame.word_wrap = True
    except (AttributeError, TypeError, ValueError):
        pass
    text_rgb = RGBColor(*(_HEADER_TEXT_RGB if header else _BODY_RGB))
    for paragraph in cell.text_frame.paragraphs:
        paragraph.alignment = PP_ALIGN.LEFT
        paragraph.font.size = size
        paragraph.font.bold = header
        try:
            paragraph.font.color.rgb = text_rgb
        except (AttributeError, TypeError, ValueError):
            pass
        if styled:
            paragraph.font.name = "Calibri"


def _drop_content_placeholders(slide: Any) -> None:
    """Remove body/object placeholders so leftover 'Click to add text' is gone."""
    from pptx.enum.shapes import PP_PLACEHOLDER

    keep = {
        PP_PLACEHOLDER.TITLE,
        PP_PLACEHOLDER.CENTER_TITLE,
        PP_PLACEHOLDER.SUBTITLE,
        PP_PLACEHOLDER.DATE,
        PP_PLACEHOLDER.FOOTER,
        PP_PLACEHOLDER.SLIDE_NUMBER,
    }
    drop = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}
    for shape in list(slide.shapes):
        if not getattr(shape, "is_placeholder", False):
            continue
        try:
            kind = shape.placeholder_format.type
        except (AttributeError, KeyError, ValueError):
            continue
        if kind in keep:
            continue
        if kind in drop or _is_placeholder_prompt(shape):
            _remove_shape(shape)


def _is_placeholder_prompt(shape: Any) -> bool:
    if not getattr(shape, "has_text_frame", False):
        return False
    text = (shape.text or "").strip().casefold()
    if not text:
        return False
    return any(prompt in text for prompt in _PLACEHOLDER_PROMPTS)


def _remove_shape(shape: Any) -> None:
    element = getattr(shape, "_element", None)
    if element is None:
        return
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


def _table_box(slide: Any, deck: Any) -> tuple[Any, Any, Any, Any]:
    """Left, top, width, available height for a table below the title and above the footer."""
    from pptx.util import Emu, Inches

    title = _placeholder(slide, "title", "center_title")
    if title is not None and title.left is not None and title.width is not None:
        left = int(title.left)
        width = int(title.width)
        top = int(title.top) + int(title.height) + int(Inches(0.12))
    else:
        left = int(Inches(0.5))
        width = int(deck.slide_width) - 2 * left
        top = int(Inches(1.7))
    footer_top = int(deck.slide_height) - int(Inches(0.65))
    for shape in slide.shapes:
        name = (getattr(shape, "name", "") or "").casefold()
        if (
            any(token in name for token in ("footer", "date", "slide number", "nr"))
            and shape.top is not None
            and int(shape.top) < footer_top
        ):
            footer_top = int(shape.top)
    available = max(int(Inches(1.0)), footer_top - int(Inches(0.12)) - top)
    return Emu(left), Emu(top), Emu(width), Emu(available)


def _add_info_line(
    slide: Any, text: str, *, left: Any, top: Any, width: Any, height: Any
) -> None:
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Pt

    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    paragraph = frame.paragraphs[0]
    paragraph.text = text
    paragraph.alignment = PP_ALIGN.LEFT
    paragraph.font.size = Pt(12)
    paragraph.font.bold = False


def _clear_body_placeholder(slide: Any) -> None:
    _drop_content_placeholders(slide)


def _load_presentation(template: Path | None) -> Any:
    from pptx import Presentation

    if template is None:
        return Presentation()
    suffix = template.suffix.lower()
    if suffix in {".pptx", ".pptm"}:
        return Presentation(str(template))
    return Presentation(_pptx_bytes_from_template(template))


def _pptx_bytes_from_template(template: Path) -> BytesIO:
    """Rewrite a ``.potx`` package so python-pptx treats it as a ``.pptx``."""
    converted = BytesIO()
    with (
        zipfile.ZipFile(template, "r") as source,
        zipfile.ZipFile(converted, "w") as dest,
    ):
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "[Content_Types].xml":
                for old, new in _TEMPLATE_CONTENT_TYPES:
                    data = data.replace(old, new)
            dest.writestr(item, data)
    converted.seek(0)
    return converted


def _clear_slides(deck: Any) -> None:
    sld_id_lst = deck.slides._sldIdLst
    for sld_id in list(sld_id_lst.sldId_lst):
        deck.part.drop_rel(sld_id.rId)
        sld_id_lst.remove(sld_id)


def _title_layout(deck: Any) -> Any:
    return _layout_matching(deck, _TITLE_LAYOUT_HINTS, fallback_index=0)


def _content_layout(deck: Any) -> Any:
    named = _layout_matching(deck, _CONTENT_LAYOUT_HINTS, fallback_index=None)
    if named is not None:
        return named
    for layout in deck.slide_layouts:
        if _placeholder(layout, "body", "object") is not None:
            return layout
    if len(deck.slide_layouts) > 1:
        return deck.slide_layouts[1]
    return deck.slide_layouts[0]


def _layout_matching(
    deck: Any, hints: tuple[str, ...], *, fallback_index: int | None
) -> Any | None:
    layouts = list(deck.slide_layouts)
    for hint in hints:
        for layout in layouts:
            name = (layout.name or "").casefold()
            if hint in name:
                return layout
    if fallback_index is None:
        return None
    if layouts:
        return layouts[min(fallback_index, len(layouts) - 1)]
    raise RuntimeError("PowerPoint template has no slide layouts.")


def _set_placeholder_text(slide: Any, text: str, *kinds: str) -> None:
    shape = _placeholder(slide, *kinds)
    if shape is None:
        return
    shape.text = text
    try:
        from pptx.enum.text import MSO_AUTO_SIZE

        shape.text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
    except (AttributeError, TypeError, ValueError):
        pass


def _placeholder(slide: Any, *kinds: str) -> Any | None:
    from pptx.enum.shapes import PP_PLACEHOLDER

    mapping = {
        "title": PP_PLACEHOLDER.TITLE,
        "center_title": PP_PLACEHOLDER.CENTER_TITLE,
        "subtitle": PP_PLACEHOLDER.SUBTITLE,
        "body": PP_PLACEHOLDER.BODY,
        "object": PP_PLACEHOLDER.OBJECT,
    }
    wanted = {mapping[kind] for kind in kinds}
    for shape in slide.placeholders:
        try:
            kind = shape.placeholder_format.type
        except (AttributeError, KeyError, ValueError):
            continue
        if kind in wanted:
            return shape
    return None
