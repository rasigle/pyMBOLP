from __future__ import annotations

import zipfile
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mbolp.__main__ import main
from mbolp.config import clean_layout_dirs
from mbolp.paths import Layout
from mbolp.pipeline import STEPS, build, run_steps
from mbolp.report.document import document_xmls
from mbolp.steps.source import assemble_source_folder
from mbolp.steps.v5 import (
    create_nonprocess_actions,
    create_process_actions,
    download_process_actions,
    plan_nonprocess_actions,
)

_PRESENTATION_CONTENT_TYPE = b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
_TEMPLATE_CONTENT_TYPE = (
    b"application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
)
_REPO_ROOT = Path(__file__).resolve().parents[1]
_MASTER_CONFIG = _REPO_ROOT / "config" / "MasterConfig.json"


def _assert_tables_below_title(deck: Any) -> None:
    for slide in deck.slides:
        title = getattr(slide.shapes, "title", None)
        tables = [shape for shape in slide.shapes if shape.has_table]
        if title is None or title.top is None or not tables:
            continue
        title_bottom = int(title.top) + int(title.height)
        for table in tables:
            assert int(table.top) >= title_bottom


def _assert_no_content_placeholders(deck: Any) -> None:
    from pptx.enum.shapes import PP_PLACEHOLDER

    drop = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}
    for slide in deck.slides:
        for shape in slide.shapes:
            if not getattr(shape, "is_placeholder", False):
                continue
            try:
                kind = shape.placeholder_format.type
            except (AttributeError, KeyError, ValueError):
                continue
            assert kind not in drop


def _write_potx(path: Path, *, width: Any = None, height: Any = None) -> Path:
    from pptx import Presentation

    source = Presentation()
    if width is not None:
        source.slide_width = width
    if height is not None:
        source.slide_height = height
    source.slides.add_slide(source.slide_layouts[0])
    buffer = BytesIO()
    source.save(buffer)
    buffer.seek(0)
    converted = BytesIO()
    with zipfile.ZipFile(buffer, "r") as zin, zipfile.ZipFile(converted, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(_PRESENTATION_CONTENT_TYPE, _TEMPLATE_CONTENT_TYPE)
            zout.writestr(item, data)
    path.write_bytes(converted.getvalue())
    return path


class TestPipeline:
    def test_build_runs_extract_convert_docs(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        order: list[str] = []

        def _record(name: str) -> SimpleNamespace:
            order.append(name)
            return SimpleNamespace()

        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda *_args, **_kwargs: _record("extract"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: _record("convert"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.assemble_source_folder",
            lambda *_args, **_kwargs: _record("source"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.document_xmls",
            lambda *_args, **_kwargs: _record("docs"),
        )
        layout = Layout.from_root(tmp_path)
        result = build(kops=tmp_path / "kops", layout=layout)
        assert result.ok
        assert result.steps == ["extract", "convert", "source", "docs"]
        assert order == ["extract", "convert", "source", "docs"]

    def test_build_with_v5_runs_every_step(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        order: list[str] = []

        def _record(name: str) -> SimpleNamespace:
            order.append(name)
            return SimpleNamespace()

        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda *_args, **_kwargs: _record("extract"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: _record("convert"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.create_process_actions",
            lambda *_args, **_kwargs: _record("v5-process"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.create_nonprocess_actions",
            lambda *_args, **_kwargs: _record("v5-nonprocess"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.download_process_actions",
            lambda *_args, **_kwargs: _record("v5-download-process"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.assemble_source_folder",
            lambda *_args, **_kwargs: _record("source"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.document_xmls",
            lambda *_args, **_kwargs: _record("docs"),
        )
        result = build(
            kops=tmp_path / "kops", layout=Layout.from_root(tmp_path), include_v5=True
        )
        with_v5 = [
            "extract",
            "convert",
            "source",
            "v5-process",
            "v5-nonprocess",
            "v5-download-process",
            "docs",
        ]
        assert result.ok
        assert result.steps == with_v5
        assert order == with_v5

    def test_build_reads_steps_from_master_config(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        order: list[str] = []

        def _record(name: str) -> SimpleNamespace:
            order.append(name)
            return SimpleNamespace()

        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda *_args, **_kwargs: _record("extract"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: _record("convert"),
        )
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            '{"BuildSettings": {"Extract": true, "Convert": true, "Source": false, "Docs": false}}',
            encoding="utf-8",
        )
        result = build(layout=Layout.from_root(tmp_path))
        assert result.ok
        assert result.steps == ["extract", "convert"]
        assert order == ["extract", "convert"]

    def test_build_include_v5_from_master_config(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        order: list[str] = []

        def _record(name: str) -> SimpleNamespace:
            order.append(name)
            return SimpleNamespace()

        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda *_args, **_kwargs: _record("extract"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: _record("convert"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.create_process_actions",
            lambda *_args, **_kwargs: _record("v5-process"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.create_nonprocess_actions",
            lambda *_args, **_kwargs: _record("v5-nonprocess"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.download_process_actions",
            lambda *_args, **_kwargs: _record("v5-download-process"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.document_xmls",
            lambda *_args, **_kwargs: _record("docs"),
        )
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            '{"BuildSettings": {"Extract": true, "Convert": true, "Source": false,'
            ' "Docs": true, "IncludeV5": true}}',
            encoding="utf-8",
        )
        result = build(layout=Layout.from_root(tmp_path))
        assert result.ok
        assert result.steps == [
            "extract",
            "convert",
            "v5-process",
            "v5-nonprocess",
            "v5-download-process",
            "docs",
        ]
        assert order == result.steps

    def test_build_v5_process_switch_without_nonprocess(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        order: list[str] = []

        def _record(name: str) -> SimpleNamespace:
            order.append(name)
            return SimpleNamespace()

        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda *_args, **_kwargs: _record("extract"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: _record("convert"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.create_process_actions",
            lambda *_args, **_kwargs: _record("v5-process"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.create_nonprocess_actions",
            lambda *_args, **_kwargs: _record("v5-nonprocess"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.document_xmls",
            lambda *_args, **_kwargs: _record("docs"),
        )
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            '{"Settings": {"Build": {"Source": false, "V5Process": true}}}',
            encoding="utf-8",
        )
        result = build(layout=Layout.from_root(tmp_path))
        assert result.ok
        assert result.steps == ["extract", "convert", "v5-process", "docs"]
        assert order == result.steps

    def test_build_no_v5_strips_json_v5_steps(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        order: list[str] = []

        def _record(name: str) -> SimpleNamespace:
            order.append(name)
            return SimpleNamespace()

        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda *_args, **_kwargs: _record("extract"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: _record("convert"),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.document_xmls",
            lambda *_args, **_kwargs: _record("docs"),
        )
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            '{"BuildSettings": {"Extract": true, "Convert": true, "Source": false,'
            ' "Docs": true, "V5Process": true, "V5Nonprocess": true}}',
            encoding="utf-8",
        )
        result = build(layout=Layout.from_root(tmp_path), include_v5=False)
        assert result.ok
        assert result.steps == ["extract", "convert", "docs"]
        assert order == ["extract", "convert", "docs"]

    def test_run_steps_existing_task_from_json(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "mbolp.pipeline.create_process_actions",
            lambda **kwargs: captured.update(kwargs) or SimpleNamespace(),
        )
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            '{"BuildSettings": {"ExistingTask": "delete-task"}}',
            encoding="utf-8",
        )
        result = run_steps(("v5-process",), layout=Layout.from_root(tmp_path))
        assert result.ok
        assert captured["existing_task"] == "delete-task"

    def test_run_steps_download_process(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "mbolp.pipeline.download_process_actions",
            lambda **kwargs: captured.update(kwargs) or SimpleNamespace(),
        )
        result = run_steps(("v5-download-process",), layout=Layout.from_root(tmp_path))
        assert result.ok
        assert captured["layout"].root == tmp_path

    def test_run_steps_write_powerpoint_from_json(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "mbolp.pipeline.document_xmls",
            lambda **kwargs: captured.update(kwargs) or SimpleNamespace(),
        )
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            '{"BuildSettings": {"WritePowerPoint": false}}',
            encoding="utf-8",
        )
        result = run_steps(("docs",), layout=Layout.from_root(tmp_path))
        assert result.ok
        assert captured["write_powerpoint"] is False

    def test_run_steps_extract_requires_kops(self, tmp_path: Path) -> None:
        result = run_steps(("extract",), layout=Layout.from_root(tmp_path))
        assert result.ok is False
        assert "KOP folder is required" in result.errors[0]

    def test_run_steps_extract_only(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda kops, output, **kwargs: captured.update(kops=kops, output=output)
            or SimpleNamespace(),
        )
        kops = tmp_path / "bundle"
        layout = Layout.from_root(tmp_path)
        result = run_steps(("extract",), kops=kops, layout=layout)
        assert result.ok
        assert result.steps == ["extract"]
        assert captured["kops"] == kops
        assert captured["output"] == layout.usertechs

    def test_run_steps_nonprocess_forwards_existing_task(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "mbolp.pipeline.create_nonprocess_actions",
            lambda **kwargs: captured.update(kwargs) or SimpleNamespace(),
        )
        result = run_steps(
            ("v5-nonprocess",),
            layout=Layout.from_root(tmp_path),
            existing_task="delete-task",
        )
        assert result.ok
        assert captured["existing_task"] == "delete-task"

    def test_run_steps_docs_forwards_template(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "mbolp.pipeline.document_xmls",
            lambda **kwargs: captured.update(kwargs) or SimpleNamespace(),
        )
        template = tmp_path / "brand.potx"
        result = run_steps(
            ("docs",),
            layout=Layout.from_root(tmp_path),
            pptx_template=template,
        )
        assert result.ok
        assert captured["template"] == template

    def test_run_steps_stops_on_unknown(self, tmp_path: Path) -> None:
        result = run_steps(("nope",), layout=Layout.from_root(tmp_path))
        assert result.ok is False
        assert "Unknown step" in result.errors[0]

    def test_build_clean_removes_output_folders(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda *_args, **_kwargs: SimpleNamespace(),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: SimpleNamespace(),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.assemble_source_folder",
            lambda *_args, **_kwargs: SimpleNamespace(),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.document_xmls",
            lambda *_args, **_kwargs: SimpleNamespace(),
        )
        layout = Layout.from_root(tmp_path)
        stale = layout.usertechs / "old.xml"
        stale.parent.mkdir(parents=True)
        stale.write_text("stale", encoding="utf-8")
        docs = layout.docs / "old.md"
        docs.parent.mkdir(parents=True)
        docs.write_text("stale", encoding="utf-8")
        layout.source.mkdir(parents=True)
        (layout.source / "old.txt").write_text("stale", encoding="utf-8")
        result = build(kops=tmp_path / "kops", layout=layout, clean=True)
        assert result.ok
        assert not stale.exists()
        assert not docs.exists()
        assert not layout.source.exists()
        assert layout.usertechs in result.cleaned
        assert layout.docs in result.cleaned
        assert layout.source in result.cleaned

    def test_build_clean_from_master_config(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        monkeypatch.setattr(
            "mbolp.pipeline.extract_usertech",
            lambda *_args, **_kwargs: SimpleNamespace(),
        )
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: SimpleNamespace(),
        )
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            '{"Settings": {"Build": {"Source": false, "Docs": false, "Clean": true}}}',
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        stale = layout.ertc / "Technology#old.xml"
        stale.parent.mkdir(parents=True)
        stale.write_text("stale", encoding="utf-8")
        result = build(layout=layout)
        assert result.ok
        assert not stale.exists()
        assert layout.ertc in result.cleaned

    def test_run_steps_clean_only_named_step_outputs(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        monkeypatch.setattr(
            "mbolp.pipeline.convert_usertech_to_ertc",
            lambda *_args, **_kwargs: SimpleNamespace(),
        )
        layout = Layout.from_root(tmp_path)
        extract_stale = layout.usertechs / "keep.xml"
        extract_stale.parent.mkdir(parents=True)
        extract_stale.write_text("keep", encoding="utf-8")
        convert_stale = layout.ertc / "Technology#old.xml"
        convert_stale.parent.mkdir(parents=True)
        convert_stale.write_text("stale", encoding="utf-8")
        result = run_steps(("convert",), layout=layout, clean=True)
        assert result.ok
        assert extract_stale.is_file()
        assert not convert_stale.exists()
        assert layout.ertc in result.cleaned
        assert layout.usertechs not in result.cleaned

    def test_clean_refuses_workspace_root(self, tmp_path: Path) -> None:
        layout = Layout.from_root(tmp_path)
        replaced = replace(layout, usertechs=tmp_path)
        with pytest.raises(ValueError, match="Refusing to clean"):
            clean_layout_dirs(replaced, "usertechs")

    def test_all_step_names_are_known(self) -> None:
        assert STEPS == (
            "extract",
            "convert",
            "source",
            "docs",
            "v5-process",
            "v5-nonprocess",
            "v5-download-process",
        )


class TestCli:
    def test_each_step_has_its_own_command(self) -> None:
        for step in STEPS:
            with pytest.raises(SystemExit) as caught:
                main([step, "--help"])
            assert caught.value.code == 0

    def test_extract_command_forwards_kops(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        def fake_extract(
            kops: Path, output: Path | None = None, **kwargs: Any
        ) -> SimpleNamespace:
            captured["kops"] = kops
            captured["output"] = output
            captured["sorted_output"] = kwargs.get("sorted_output")
            captured["config"] = kwargs.get("config")
            return SimpleNamespace(
                extracted_packages=1, extracted_xml_files=2, errors=[]
            )

        monkeypatch.setattr("mbolp.__main__.extract_usertech", fake_extract)
        kops = tmp_path / "bundle"
        out = tmp_path / "UserTechs"
        sorted_out = tmp_path / "SortedUserTechs"
        config = tmp_path / "MasterConfig.json"
        assert (
            main(
                [
                    "extract",
                    "--kops",
                    str(kops),
                    "--output",
                    str(out),
                    "--sorted-output",
                    str(sorted_out),
                    "--config",
                    str(config),
                ]
            )
            == 0
        )
        assert captured["kops"] == kops
        assert captured["output"] == out
        assert captured["sorted_output"] == sorted_out
        assert captured["config"] == config

    def test_convert_command_forwards_paths(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        def fake_convert(
            usertechs: Path | None = None,
            output: Path | None = None,
            **kwargs: Any,
        ) -> SimpleNamespace:
            captured["usertechs"] = usertechs
            captured["output"] = output
            captured["config"] = kwargs.get("config")
            captured["sorted_output"] = kwargs.get("sorted_output")
            return SimpleNamespace(failures=[])

        monkeypatch.setattr("mbolp.__main__.convert_usertech_to_ertc", fake_convert)
        usertechs = tmp_path / "UserTechs"
        out = tmp_path / "ActionsOut"
        sorted_out = tmp_path / "SortedTechnologyXML"
        config = tmp_path / "MasterConfig.json"
        assert (
            main(
                [
                    "convert",
                    "--usertechs",
                    str(usertechs),
                    "--output",
                    str(out),
                    "--sorted-output",
                    str(sorted_out),
                    "--config",
                    str(config),
                ]
            )
            == 0
        )
        assert captured["usertechs"] == usertechs
        assert captured["output"] == out
        assert captured["sorted_output"] == sorted_out
        assert captured["config"] == config

    def test_docs_command_forwards_paths(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        def fake_docs(**kwargs: Any) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(
                markdown=tmp_path / "xml_index.md",
                powerpoint=None,
                errors=[],
                ok=True,
            )

        monkeypatch.setattr("mbolp.__main__.document_xmls", fake_docs)
        template = tmp_path / "brand.potx"
        assert (
            main(
                [
                    "docs",
                    "--no-pptx",
                    "--output",
                    str(tmp_path / "docs"),
                    "--template",
                    str(template),
                ]
            )
            == 0
        )
        assert captured["write_powerpoint"] is False
        assert captured["output"] == tmp_path / "docs"
        assert captured["template"] == template

    def test_source_command_forwards_output(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        def fake_source(**kwargs: Any) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(
                copied_files=3, output=tmp_path / "src", errors=[], ok=True
            )

        monkeypatch.setattr("mbolp.__main__.assemble_source_folder", fake_source)
        out = tmp_path / "06_Source"
        assert main(["source", "--output", str(out)]) == 0
        assert captured["output"] == out

    def test_nonprocess_command_forwards_existing_task(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        def fake_nonprocess(*args: Any, **kwargs: Any) -> SimpleNamespace:
            if args:
                captured["usertechs"] = args[0]
            captured.update(kwargs)
            return SimpleNamespace(
                message="ok",
                apply=None,
                xml_files=(),
                errors=[],
                ok=True,
            )

        monkeypatch.setattr("mbolp.__main__.create_nonprocess_actions", fake_nonprocess)
        assert (
            main(
                [
                    "v5-nonprocess",
                    "--usertechs",
                    str(tmp_path),
                    "--existing-task",
                    "delete-task",
                ]
            )
            == 0
        )
        assert captured["existing_task"] == "delete-task"
        assert captured["usertechs"] == tmp_path

    def test_download_command_forwards_paths(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        def fake_download(*args: Any, **kwargs: Any) -> SimpleNamespace:
            if args:
                captured["folder"] = args[0]
            captured.update(kwargs)
            return SimpleNamespace(
                files=(tmp_path / "Spotweld_SWP" / "Spotweld_SWP.xml",),
                output=kwargs.get("output") or tmp_path,
                errors=[],
            )

        monkeypatch.setattr("mbolp.__main__.download_process_actions", fake_download)
        out = tmp_path / "07_V5ProcessActions"
        assert (
            main(
                [
                    "v5-download-process",
                    "--folder",
                    str(tmp_path),
                    "--output",
                    str(out),
                ]
            )
            == 0
        )
        assert captured["folder"] == tmp_path
        assert captured["output"] == out

    def test_build_without_v5(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        def fake_build(**kwargs: Any) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(steps=["extract"], errors=[], ok=True, cleaned=[])

        monkeypatch.setattr("mbolp.__main__.build", fake_build)
        assert main(["build", "--root", str(tmp_path)]) == 0
        assert captured["include_v5"] is None

    def test_build_command_uses_config(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        def fake_build(**kwargs: Any) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(steps=["extract"], errors=[], ok=True, cleaned=[])

        monkeypatch.setattr("mbolp.__main__.build", fake_build)
        config = tmp_path / "recipe.json"
        config.write_text("{}", encoding="utf-8")
        assert main(["build", "--config", str(config)]) == 0
        layout = captured["layout"]
        assert layout.config == config.resolve()

    def test_build_command_v5_flag(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        def fake_build(**kwargs: Any) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(steps=["extract"], errors=[], ok=True, cleaned=[])

        monkeypatch.setattr("mbolp.__main__.build", fake_build)
        assert main(["build", "--root", str(tmp_path), "--v5"]) == 0
        assert captured["include_v5"] is True
        assert main(["build", "--root", str(tmp_path), "--no-v5"]) == 0
        assert captured["include_v5"] is False

    def test_build_command_clean_flag(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        def fake_build(**kwargs: Any) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(steps=["extract"], errors=[], ok=True, cleaned=[])

        monkeypatch.setattr("mbolp.__main__.build", fake_build)
        assert main(["build", "--root", str(tmp_path), "--clean"]) == 0
        assert captured["clean"] is True
        assert main(["build", "--root", str(tmp_path), "--no-clean"]) == 0
        assert captured["clean"] is False
        assert main(["build", "--root", str(tmp_path)]) == 0
        assert captured["clean"] is None

    def test_run_selected_steps(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        def fake_run(steps: Any, **kwargs: Any) -> SimpleNamespace:
            captured["steps"] = list(steps)
            captured["kops"] = kwargs.get("kops")
            return SimpleNamespace(steps=list(steps), errors=[], ok=True, cleaned=[])

        monkeypatch.setattr("mbolp.__main__.run_steps", fake_run)
        kops = tmp_path / "kops"
        assert main(["run", "--steps", "extract", "convert", "--kops", str(kops)]) == 0
        assert captured["steps"] == ["extract", "convert"]
        assert captured["kops"] == kops

    def test_run_command_clean_flag(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        def fake_run(steps: Any, **kwargs: Any) -> SimpleNamespace:
            captured["steps"] = list(steps)
            captured["clean"] = kwargs.get("clean")
            return SimpleNamespace(steps=list(steps), errors=[], ok=True, cleaned=[])

        monkeypatch.setattr("mbolp.__main__.run_steps", fake_run)
        assert main(["run", "--steps", "convert", "--clean"]) == 0
        assert captured["steps"] == ["convert"]
        assert captured["clean"] is True


USERTECH_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<KukaTechConfiguration Name="Demo" Version="1.0.0.0">
  <Application Key="App" Name="Demo App">
    <Inlineforms>
      <InlineForm Key="Init" Name="INIT" DisplayText="Init">
        <ParameterRef Key="P1" />
      </InlineForm>
      <MotionInlineForm Key="Move" DisplayName="Move" DefaultMotionType="LIN">
        <MotionLin Key="MbIlfLinKey" Name="LIN" MotionType="LIN">
          <ParameterRef Key="P2" />
        </MotionLin>
      </MotionInlineForm>
    </Inlineforms>
  </Application>
</KukaTechConfiguration>
"""

GLUE_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<Root>
	<TagGroupTechnolegies>
		<TagGroupTechnology Name="K410">MB_Gluing-1K</TagGroupTechnology>
	</TagGroupTechnolegies>
	<ActionConfiguration>
		<Action PROC="K410" TK="KLB">
			<ActionCommand Name="MB_GluingStatements.GlueInit" Time="0.0" Direction="Before" ActionType="Delay" icon="I_GbfPCA_ADH" OLPInfo="OLPAction" InlineForm="GlueInit"/>
		</Action>
	</ActionConfiguration>
</Root>
"""


class TestNonProcessAndDocs:
    def test_nonprocess_lists_xmls(self, tmp_path: Path) -> None:
        config = _MASTER_CONFIG
        usertechs = tmp_path / "KSS9-MercedesPackages" / "MB_ToolChange_9.0.0.23"
        usertechs.mkdir(parents=True)
        xml = usertechs / "MB_ToolChange.xml"
        xml.write_text("<a/>", encoding="utf-8")
        plan = create_nonprocess_actions(tmp_path, config=config)
        assert plan.implemented is True
        assert xml in plan.xml_files
        assert plan.tasks == ()
        assert plan.apply is None

    def test_nonprocess_plans_inline_forms(self, tmp_path: Path) -> None:
        config = _MASTER_CONFIG
        folder = tmp_path / "KSS9-MercedesPackages" / "MB_ToolChange_9.0.0.23"
        folder.mkdir(parents=True)
        xml = folder / "MB_ToolChange.xml"
        xml.write_text(USERTECH_XML, encoding="utf-8")
        plan = plan_nonprocess_actions(tmp_path, config=config)
        assert len(plan.tasks) == 1
        task = plan.tasks[0]
        assert task.proc == "MB_ToolChange"
        assert [op.name for op in task.operations] == ["App.INIT", "App.Move"]
        assert plan.apply is None

    def test_nonprocess_skips_no_delivery(self, tmp_path: Path) -> None:
        config = _MASTER_CONFIG
        folder = tmp_path / "KSS9-MercedesPackages" / "MB_BaseProject_90.0.15.170"
        folder.mkdir(parents=True)
        (folder / "MB_BASEPROJECT_MAINOV.xml").write_text(
            USERTECH_XML, encoding="utf-8"
        )
        plan = plan_nonprocess_actions(tmp_path, config=config)
        assert plan.xml_files == ()
        assert plan.tasks == ()

    def test_nonprocess_skips_no_delivery_timestamped_package(
        self, tmp_path: Path
    ) -> None:
        config = _MASTER_CONFIG
        folder = (
            tmp_path
            / "KSS9-MercedesPackages"
            / "MB_BaseProject_20261208_125945_90.0.17.200"
        )
        folder.mkdir(parents=True)
        (folder / "MB_BASEPROJECT_MAINOV.xml").write_text(
            USERTECH_XML, encoding="utf-8"
        )
        plan = plan_nonprocess_actions(tmp_path, config=config)
        assert plan.xml_files == ()
        assert plan.tasks == ()

    def test_nonprocess_skips_no_delivery_xml_name(self, tmp_path: Path) -> None:
        config = _MASTER_CONFIG
        folder = tmp_path / "KSS9-MercedesPackages" / "MB_ToolChange_9.0.0.23"
        folder.mkdir(parents=True)
        (folder / "StateControl.xml").write_text(USERTECH_XML, encoding="utf-8")
        plan = plan_nonprocess_actions(tmp_path, config=config)
        assert plan.xml_files == ()
        assert plan.tasks == ()

    def test_create_nonprocess_writes_planned_tasks(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        config = _MASTER_CONFIG
        folder = tmp_path / "KSS9-MercedesPackages" / "MB_ToolChange_9.0.0.23"
        folder.mkdir(parents=True)
        (folder / "MB_ToolChange.xml").write_text(USERTECH_XML, encoding="utf-8")
        captured: dict[str, Any] = {}

        def fake_write(tasks: Any, **kwargs: Any) -> SimpleNamespace:
            captured["tasks"] = tasks
            captured["existing_task"] = kwargs.get("existing_task")
            return SimpleNamespace(
                tasks=len(tasks),
                operations=2,
                actions=2,
                motions=1,
                errors=[],
                ok=True,
            )

        monkeypatch.setattr("mbolp.steps.v5.actions_for_planned_tasks", fake_write)
        result = create_nonprocess_actions(
            tmp_path, config=config, existing_task="delete-task"
        )
        assert result.ok
        assert result.apply is not None
        assert result.apply.tasks == 1
        assert captured["existing_task"] == "delete-task"
        assert len(captured["tasks"]) == 1

    def test_create_nonprocess_empty_does_not_attach(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        config = _MASTER_CONFIG
        folder = tmp_path / "KSS9-MercedesPackages" / "MB_ToolChange_9.0.0.23"
        folder.mkdir(parents=True)
        (folder / "MB_ToolChange.xml").write_text("<a/>", encoding="utf-8")
        called: list[str] = []
        monkeypatch.setattr(
            "mbolp.steps.v5.actions_for_planned_tasks",
            lambda *_args, **_kwargs: called.append("write"),
        )
        result = create_nonprocess_actions(tmp_path, config=config)
        assert called == []
        assert result.apply is None

    def test_create_process_actions_forwards(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "mbolp.steps.v5.actions_for_technology_xmls",
            lambda folder, **kwargs: captured.update({"folder": folder, **kwargs})
            or SimpleNamespace(tasks=0, operations=0, actions=0, motions=0, errors=[]),
        )
        create_process_actions(
            tmp_path, existing_task="delete-task", tool_number=1, base_number=1
        )
        assert captured["folder"] == tmp_path
        assert captured["existing_task"] == "delete-task"
        assert "{TagGroupName}" in captured["task_name"]
        assert captured["maps"] is not None
        assert captured["tool_number"] == 1
        assert captured["base_number"] == 1

    def test_download_process_actions_forwards(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}
        xml = tmp_path / "Technology#K410.xml"
        xml.write_text(GLUE_XML, encoding="utf-8")
        monkeypatch.setattr(
            "mbolp.steps.v5.download_planned_tasks",
            lambda tasks, output, **kwargs: captured.update(
                {"tasks": tasks, "output": output, **kwargs}
            )
            or SimpleNamespace(
                output=output, tasks=tuple(t.name for t in tasks), files=(), errors=[]
            ),
        )
        result = download_process_actions(tmp_path, output=tmp_path / "out")
        assert captured["output"] == tmp_path / "out"
        assert [task.proc for task in captured["tasks"]] == ["K410"]
        assert result.output == tmp_path / "out"

    def test_document_writes_markdown(self, tmp_path: Path) -> None:
        ertc = tmp_path / "ActionsOut"
        ertc.mkdir()
        (ertc / "Technology#C110.xml").write_text("<Root/>", encoding="utf-8")
        docs = tmp_path / "docs"
        result = document_xmls(
            usertechs=tmp_path / "missing",
            ertc=ertc,
            output=docs,
            config=_MASTER_CONFIG,
            write_powerpoint=False,
        )
        assert result.markdown is not None
        text = result.markdown.read_text(encoding="utf-8")
        assert "Technology#C110.xml" in text
        assert "## Summary" in text
        assert "### Process" in text
        assert result.ok

    def test_document_writes_powerpoint(self, tmp_path: Path) -> None:
        ertc = tmp_path / "ActionsOut"
        ertc.mkdir()
        (ertc / "Technology#C110.xml").write_text("<Root/>", encoding="utf-8")
        docs = tmp_path / "docs"
        result = document_xmls(
            usertechs=tmp_path / "missing",
            ertc=ertc,
            output=docs,
            config=_MASTER_CONFIG,
            write_powerpoint=True,
        )
        assert result.powerpoint is not None
        assert result.powerpoint.is_file()
        assert result.ok
        assert result.template is None

    def test_document_uses_potx_template(self, tmp_path: Path) -> None:
        from pptx import Presentation
        from pptx.util import Inches

        ertc = tmp_path / "ActionsOut"
        ertc.mkdir()
        (ertc / "Technology#C110.xml").write_text("<Root/>", encoding="utf-8")
        template = _write_potx(
            tmp_path / "brand.potx", width=Inches(10), height=Inches(7.5)
        )
        result = document_xmls(
            usertechs=tmp_path / "missing",
            ertc=ertc,
            output=tmp_path / "docs",
            config=_MASTER_CONFIG,
            template=template,
        )
        assert result.ok
        assert result.template == template
        assert result.powerpoint is not None
        deck = Presentation(str(result.powerpoint))
        assert deck.slide_width == Inches(10)
        assert deck.slide_height == Inches(7.5)
        assert len(deck.slides) == 3
        assert deck.slides[0].shapes.title.text == "MBOLP XML documentation"

    def test_document_summarizes_commands_and_inline_forms(
        self, tmp_path: Path
    ) -> None:
        from pptx import Presentation

        ertc = tmp_path / "KSS9-MercedesPackages" / "MB_Gluing_9.0.1.70"
        ertc.mkdir(parents=True)
        (ertc / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        usertechs = tmp_path / "KSS9-MercedesPackages" / "MB_ToolChange_9.0.0.23"
        usertechs.mkdir(parents=True)
        (usertechs / "MB_ToolChange.xml").write_text(USERTECH_XML, encoding="utf-8")
        result = document_xmls(
            usertechs=tmp_path,
            ertc=ertc,
            output=tmp_path / "docs",
            config=_MASTER_CONFIG,
            write_powerpoint=True,
        )
        assert result.ok
        assert result.markdown is not None
        assert result.powerpoint is not None
        text = result.markdown.read_text(encoding="utf-8")
        assert "MB_GluingStatements.GlueInit" in text
        assert "K410" in text
        assert "KLB" in text
        assert "App.INIT" in text
        assert "Process Code" in text
        assert "Tech code" in text
        assert "Taggroup name" in text
        assert "Technology file" in text
        assert "KUKA UserTech xmls" in text
        assert "UserTech package: `MB_Gluing`" in text
        assert "Version: 9.0.1.70" in text
        assert "### Process" in text
        assert "### Non-process" in text
        assert "| Kind |" not in text
        assert "OLPInfo" not in text
        assert "Direction" not in text
        deck = Presentation(str(result.powerpoint))
        titles = [
            shape.text
            for slide in deck.slides
            for shape in slide.shapes
            if shape.has_text_frame and shape.text
        ]
        folded = " ".join(titles).casefold()
        assert "click to add" not in folded
        assert "text hinzufügen" not in folded
        assert any(
            "UserTech packages with process mapping" in title for title in titles
        )
        assert any(
            "UserTech packages without process mapping" in title for title in titles
        )
        assert any("K410" in title for title in titles)
        assert any("UserTech package: MB_Gluing" in title for title in titles)
        _assert_tables_below_title(deck)
        _assert_no_content_placeholders(deck)

    def test_nonprocess_summary_groups_package_xmls(self, tmp_path: Path) -> None:
        folder = tmp_path / "KSS9-MercedesPackages" / "MB_ArcTechAddOn_9.0.1.21"
        folder.mkdir(parents=True)
        (folder / "MB_ArcTechAddOnStatements.xml").write_text(
            USERTECH_XML, encoding="utf-8"
        )
        (folder / "MB_ArcTechAddOnStatKeys.xml").write_text("<a/>", encoding="utf-8")
        ertc = tmp_path / "ActionsOut"
        ertc.mkdir()
        result = document_xmls(
            usertechs=tmp_path,
            ertc=ertc,
            output=tmp_path / "docs",
            config=_MASTER_CONFIG,
            write_powerpoint=True,
        )
        assert result.ok
        assert result.markdown is not None
        text = result.markdown.read_text(encoding="utf-8")
        package_rows = [
            line for line in text.splitlines() if line.startswith("| MB_ArcTechAddOn |")
        ]
        assert len(package_rows) == 1
        assert "MB_ArcTechAddOnStatements.xml" in package_rows[0]
        assert "MB_ArcTechAddOnStatKeys.xml" in package_rows[0]
        assert "KUKA UserTech xmls" in text
        assert text.count("### MB_ArcTechAddOn") == 1
        assert "### MB_ArcTechAddOnStatements" not in text
        from pptx import Presentation

        deck = Presentation(str(result.powerpoint))
        titles = [
            shape.text
            for slide in deck.slides
            for shape in slide.shapes
            if shape.has_text_frame and shape.text
        ]
        detail = [title for title in titles if title.startswith("Non-process:")]
        assert detail
        assert all("Statements" not in title for title in detail)
        assert all("StatKeys" not in title for title in detail)
        assert any(title.startswith("Non-process: MB_ArcTechAddOn") for title in detail)

    def test_document_uses_layout_default_potx(self, tmp_path: Path) -> None:
        from pptx import Presentation
        from pptx.util import Inches

        (tmp_path / "config").mkdir()
        template = _write_potx(
            tmp_path / "config" / "MBOLP.potx", width=Inches(10), height=Inches(7.5)
        )
        ertc = tmp_path / "work" / "ActionsOut"
        ertc.mkdir(parents=True)
        (ertc / "Technology#C110.xml").write_text("<Root/>", encoding="utf-8")
        result = document_xmls(layout=Layout.from_root(tmp_path))
        assert result.template == template
        assert result.powerpoint is not None
        deck = Presentation(str(result.powerpoint))
        assert deck.slide_width == Inches(10)

    def test_missing_template_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="template"):
            document_xmls(
                usertechs=tmp_path,
                ertc=tmp_path,
                output=tmp_path / "docs",
                template=tmp_path / "missing.potx",
                write_powerpoint=False,
            )

    def test_invalid_template_suffix_raises(self, tmp_path: Path) -> None:
        bogus = tmp_path / "brand.txt"
        bogus.write_text("nope", encoding="utf-8")
        with pytest.raises(ValueError, match="potx"):
            document_xmls(
                usertechs=tmp_path,
                ertc=tmp_path,
                output=tmp_path / "docs",
                template=bogus,
                write_powerpoint=False,
            )


ENGROTEC_TEMPLATE = Path(
    r"C:\Users\Rainer\OneDrive - EngRoTec GmbH & Co. KG\Dokumente"
    r"\Benutzerdefinierte Office-Vorlagen"
    r"\EngRoTec Consulting - PP Template.potx"
)


class TestCompanyTemplate:
    @pytest.mark.skipif(
        not ENGROTEC_TEMPLATE.is_file(), reason="EngRoTec PowerPoint template missing"
    )
    def test_company_template_hides_add_text_and_keeps_title_clear(
        self, tmp_path: Path
    ) -> None:
        from pptx import Presentation

        ertc = tmp_path / "KSS9-MercedesPackages" / "MB_Gluing_9.0.1.70"
        ertc.mkdir(parents=True)
        (ertc / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        result = document_xmls(
            usertechs=tmp_path / "missing",
            ertc=ertc,
            output=tmp_path / "docs",
            config=_MASTER_CONFIG,
            template=ENGROTEC_TEMPLATE,
        )
        assert result.ok
        assert result.powerpoint is not None
        deck = Presentation(str(result.powerpoint))
        texts = [
            shape.text
            for slide in deck.slides
            for shape in slide.shapes
            if shape.has_text_frame and shape.text
        ]
        folded = " ".join(texts).casefold()
        assert "click to add" not in folded
        assert "text hinzufügen" not in folded
        assert "mastertextformat" not in folded
        _assert_tables_below_title(deck)
        _assert_no_content_placeholders(deck)


class TestSourceFolder:
    def test_copies_config_usertech_and_technology(self, tmp_path: Path) -> None:
        layout = Layout.from_root(tmp_path)
        layout.config.parent.mkdir(parents=True)
        layout.config.write_text('{"UserTechs": {}}', encoding="utf-8")
        layout.usertechs.mkdir(parents=True)
        pkg = layout.usertechs / "KSS9-MercedesPackages" / "MB_ToolChange_9.0.0.23"
        pkg.mkdir(parents=True)
        (pkg / "MB_ToolChange.xml").write_text("<a/>", encoding="utf-8")
        layout.sorted_usertechs.mkdir(parents=True)
        (layout.sorted_usertechs / "NoProcCode").mkdir()
        (layout.sorted_usertechs / "NoProcCode" / "MB_ToolChange.xml").write_text(
            "<a/>", encoding="utf-8"
        )
        layout.ertc.mkdir(parents=True)
        (layout.ertc / "Technology#K410.xml").write_text("<Root/>", encoding="utf-8")
        layout.sorted_ertc.mkdir(parents=True)
        (layout.sorted_ertc / "Technology#K410.xml").write_text(
            "<Root/>", encoding="utf-8"
        )
        result = assemble_source_folder(layout=layout)
        assert result.ok
        assert result.output == layout.source
        assert (layout.source / "MasterConfig.json").is_file()
        assert (layout.source / "xml" / "NoProcCode" / "MB_ToolChange.xml").is_file()
        assert (layout.source / "Config-Files" / "Technology#K410.xml").is_file()
        assert not (layout.source / "UserTechs").exists()
        assert not (layout.source / "SortedUserTechs").exists()
        assert not (layout.source / "TechnologyXML").exists()
        assert not (layout.source / "SortedTechnologyXML").exists()
        assert result.copied_files == 3

    def test_refuses_to_overwrite_usertechs(self, tmp_path: Path) -> None:
        layout = Layout.from_root(tmp_path)
        layout.usertechs.mkdir(parents=True)
        with pytest.raises(ValueError, match="Refusing"):
            assemble_source_folder(output=layout.usertechs, layout=layout)
