from __future__ import annotations

import json
from pathlib import Path

import pytest

from mbolp.config import (
    classify_usertech_bucket,
    converter_kfdx_folder,
    iter_nonprocess_xmls,
    kfdx_folder_is_per_package,
    load_build_settings,
    load_conversion_settings,
    load_master_config,
    load_pipeline_options,
    load_settings,
    load_sort_rules,
    mapping_rows_for,
    nonprocess_usertechs,
    process_usertechs,
    resolve_kfdx_folder,
    usertech_has_inline_commands,
    usertech_key,
    usertech_version,
)
from mbolp.paths import Layout, default_layout, repo_root, require_kops


class TestPaths:
    def test_repo_root_finds_master_config(self) -> None:
        root = repo_root()
        assert (root / "config" / "MasterConfig.json").is_file()
        layout = default_layout()
        assert layout.root == Path.cwd()
        assert layout.config.is_file()
        assert layout.config.name == "MasterConfig.json"
        assert isinstance(layout.usertechs, Path)
        assert isinstance(layout.sorted_usertechs, Path)
        assert isinstance(layout.ertc, Path)
        assert isinstance(layout.sorted_ertc, Path)
        assert isinstance(layout.docs, Path)
        assert isinstance(layout.source, Path)
        assert layout.kops is None or isinstance(layout.kops, Path)

    def test_layout_explicit_root_ignores_cwd(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        other = tmp_path / "other"
        other.mkdir()
        monkeypatch.chdir(other)
        layout = Layout.from_root(tmp_path)
        assert layout.root == tmp_path
        assert layout.usertechs == tmp_path / "work" / "01_UserTechs"

    def test_layout_from_root(self, tmp_path: Path) -> None:
        layout = Layout.from_root(tmp_path)
        assert layout.kops is None
        assert layout.usertechs == tmp_path / "work" / "01_UserTechs"
        assert layout.sorted_usertechs == tmp_path / "work" / "02_SortedUserTechs"
        assert layout.ertc == tmp_path / "work" / "03_TechnologyXML"
        assert layout.sorted_ertc == tmp_path / "work" / "04_SortedTechnologyXML"
        assert layout.docs == tmp_path / "work" / "05_docs"
        assert layout.source == tmp_path / "work" / "06_Source"
        assert layout.v5_process_actions == tmp_path / "work" / "07_V5ProcessActions"
        assert layout.pptx_template == tmp_path / "config" / "MBOLP.potx"

    def test_layout_reads_folder_settings(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps(
                {
                    "FolderSettings": {
                        "UserTechs": "out/usertech",
                        "Docs": "reports",
                        "PptxTemplate": "templates/deck.potx",
                        "V5ProcessActions": "out/v5-tasks",
                    }
                }
            ),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        assert layout.kops is None
        assert layout.usertechs == tmp_path / "out" / "usertech"
        assert layout.docs == tmp_path / "reports"
        assert layout.pptx_template == tmp_path / "templates" / "deck.potx"
        assert layout.ertc == tmp_path / "work" / "03_TechnologyXML"
        assert layout.v5_process_actions == tmp_path / "out" / "v5-tasks"

    def test_layout_reads_input_data(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps(
                {
                    "InputData": {
                        "KUKAUserTechKopPackagesRootPath": "daily/bundle",
                        "MBOLPTargetPath": "out/mbolp",
                    },
                    "Settings": {
                        "KopExtraction": {"Kops": "ignored/kops"},
                        "DefaultFolders": {"Source": "work/06_Source"},
                    },
                }
            ),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        assert layout.kops == tmp_path / "daily" / "bundle"
        assert layout.source == tmp_path / "out" / "mbolp"

    def test_layout_reads_settings_object(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps(
                {
                    "Settings": {
                        "KopExtraction": {"Kops": "daily/bundle"},
                        "DefaultFolders": {
                            "UserTechs": "out/usertech",
                            "Docs": "reports",
                        },
                        "Documentation": {
                            "PptxTemplate": "templates/deck.potx",
                        },
                    }
                }
            ),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        assert layout.kops == tmp_path / "daily" / "bundle"
        assert layout.usertechs == tmp_path / "out" / "usertech"
        assert layout.docs == tmp_path / "reports"
        assert layout.pptx_template == tmp_path / "templates" / "deck.potx"
        assert layout.ertc == tmp_path / "work" / "03_TechnologyXML"

    def test_layout_from_config_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        config = config_dir / "MasterConfig.json"
        config.write_text(
            json.dumps({"Kops": "bundle"}),
            encoding="utf-8",
        )
        monkeypatch.chdir(tmp_path)
        layout = Layout.from_root(config=config)
        assert layout.root == tmp_path
        assert layout.config == config
        assert layout.kops == tmp_path / "bundle"

    def test_layout_reads_top_level_kops(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps(
                {
                    "Kops": "daily/bundle",
                    "FolderSettings": {"Kops": "ignored/kops"},
                }
            ),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        assert layout.kops == tmp_path / "daily" / "bundle"

    def test_layout_folder_settings_kops_fallback(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps({"FolderSettings": {"Kops": "legacy/kops"}}),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        assert layout.kops == tmp_path / "legacy" / "kops"

    def test_layout_absolute_kops(self, tmp_path: Path) -> None:
        kops = tmp_path / "elsewhere" / "kops"
        config = tmp_path / "recipe.json"
        config.write_text(
            json.dumps({"Kops": str(kops)}),
            encoding="utf-8",
        )
        layout = Layout.from_root(config=config)
        assert layout.root == Path.cwd()
        assert layout.kops == kops

    def test_layout_relative_json_folders_join_cwd(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        work = tmp_path / "job"
        work.mkdir()
        config = tmp_path / "elsewhere" / "MasterConfig.json"
        config.parent.mkdir()
        config.write_text(
            json.dumps(
                {
                    "InputData": {"MBOLPTargetPath": "out/package"},
                    "Settings": {
                        "DefaultFolders": {"UserTechs": "out/usertech"},
                        "Documentation": {"PptxTemplate": "templates/deck.potx"},
                    },
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.chdir(work)
        layout = Layout.from_root(config=config)
        assert layout.root == work
        assert layout.config == config
        assert layout.usertechs == work / "out" / "usertech"
        assert layout.source == work / "out" / "package"
        assert layout.pptx_template == work / "templates" / "deck.potx"
        assert layout.ertc == work / "work" / "03_TechnologyXML"

    def test_layout_falls_back_to_checkout_config(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        layout = default_layout()
        assert layout.root == tmp_path
        assert layout.config == repo_root() / "config" / "MasterConfig.json"

    def test_load_master_config_relative_path_uses_checkout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        maps = load_master_config(Path("config/MasterConfig.json"))
        assert any("C110" in row.procs for row in maps.rows)
        settings = load_settings(Path("config/MasterConfig.json"))
        assert settings.build.extract is True

    def test_load_master_config_missing_absolute_path_raises(
        self, tmp_path: Path
    ) -> None:
        missing = tmp_path / "config" / "MasterConfig.json"
        with pytest.raises(FileNotFoundError, match="MasterConfig not found"):
            load_master_config(missing)

    def test_layout_source_from_default_folders(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps({"Settings": {"DefaultFolders": {"Source": "legacy/source"}}}),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        assert layout.source == tmp_path / "legacy" / "source"

    def test_layout_mbolp_version_versions_output_folders(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps({"InputData": {"MbolpVersion": "4.2"}}),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        root = tmp_path / "MBOLP_V4.2"
        assert layout.mbolp_version == "4.2"
        assert layout.mbolp_folder == "MBOLP_V4.2"
        assert layout.usertechs == root / "01_UserTechs"
        assert layout.sorted_usertechs == root / "02_SortedUserTechs"
        assert layout.ertc == root / "03_TechnologyXML"
        assert layout.sorted_ertc == root / "04_SortedTechnologyXML"
        assert layout.docs == root / "05_docs"
        assert layout.source == root / "06_Source"
        assert layout.xml_delivery == root / "xml"
        assert layout.v5_process_actions == root / "07_V5ProcessActions"
        assert layout.pptx_template == tmp_path / "config" / "MBOLP.potx"

    def test_layout_mbolp_version_expands_folder_placeholders(
        self, tmp_path: Path
    ) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps(
                {
                    "InputData": {
                        "MbolpVersion": "V4.2",
                        "MBOLPTargetPath": "{MbolpFolder}/final_package",
                    },
                    "Settings": {
                        "DefaultFolders": {
                            "UserTechs": "out/{MbolpVersion}/usertech",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        assert layout.mbolp_version == "4.2"
        assert layout.usertechs == tmp_path / "out" / "4.2" / "usertech"
        assert layout.source == tmp_path / "MBOLP_V4.2" / "final_package"
        assert layout.ertc == tmp_path / "MBOLP_V4.2" / "03_TechnologyXML"

    def test_require_kops_uses_layout_then_argument(self, tmp_path: Path) -> None:
        layout = Layout.from_root(tmp_path)
        override = tmp_path / "cli-kops"
        assert require_kops(override, layout=layout) == override
        with pytest.raises(ValueError, match="KOP folder is required"):
            require_kops(layout=layout)


class TestUserTechKey:
    def test_strips_version_suffix(self) -> None:
        assert usertech_key("MB_Clinching_9.0.2.83") == "MB_Clinching"
        assert usertech_key("iiQKA.ArcTechBasic_5.2.1.415") == "iiQKA.ArcTechBasic"
        assert usertech_key("MB_ToolChange") == "MB_ToolChange"

    def test_version_suffix(self) -> None:
        assert usertech_version("MB_Clinching_9.0.2.83") == "9.0.2.83"
        assert usertech_version("iiQKA.ArcTechBasic_5.2.1.415") == "5.2.1.415"
        assert usertech_version("MB_ToolChange") == ""


class TestMasterConfig:
    def test_pipeline_options_default_excludes_xml_without_inline(
        self, tmp_path: Path
    ) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(json.dumps({"UserTechs": {}}), encoding="utf-8")
        options = load_pipeline_options(config)
        assert options.include_user_xml_without_inline_commands is False

    def test_pipeline_options_read_kop_extraction_settings(
        self, tmp_path: Path
    ) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "KopExtraction": {
                            "IncludeUserXmlWithoutInlineCommands": True,
                        }
                    },
                    "UserTechs": {},
                }
            ),
            encoding="utf-8",
        )
        options = load_pipeline_options(config)
        assert options.include_user_xml_without_inline_commands is True

    def test_pipeline_options_read_legacy_kop_extraction_settings(
        self, tmp_path: Path
    ) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "KopExtractionSettings": {
                        "IncludeUserXmlWithoutInlineCommands": True,
                    },
                    "UserTechs": {},
                }
            ),
            encoding="utf-8",
        )
        options = load_pipeline_options(config)
        assert options.include_user_xml_without_inline_commands is True

    def test_conversion_settings_load_from_master_config(self) -> None:
        settings = load_conversion_settings()
        assert settings.require_process_code is True
        assert settings.kfdx_folder == {"Kuka": "Kuka", "MB": "MB"}
        assert settings.default_point_gap == "10"
        assert settings.default_icon == "I_GbfPCA_ADH"
        assert settings.default_udf_type == "DCMWld_CAR_Point"
        assert settings.cgr_folder is None
        assert settings.comment == (
            "{Package} / {DailyBundle} / MB_OLP V{MbolpVersion} / "
            "{ToolName} V{ToolVersion}"
        )
        assert settings.comment_date_format == "%Y.%m.%d"
        assert settings.comment_values == {
            "ToolName": "MBTechTool",
            "ToolVersion": "1.0.2",
        }

    def test_conversion_settings_read_section(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "RequireProcessCode": False,
                            "KfdxFolder": "MB",
                            "DefaultPointGap": "5",
                            "DefaultIcon": "I_Custom",
                            "DefaultUdfType": "CUSTOM_UDF",
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_conversion_settings(config)
        assert settings.require_process_code is False
        assert settings.kfdx_folder == "MB"
        assert settings.default_point_gap == "5"
        assert settings.default_icon == "I_Custom"
        assert settings.default_udf_type == "CUSTOM_UDF"

    def test_conversion_settings_read_kfdx_folder_map(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "KfdxFolder": {"Kuka": "Kuka", "MB": "MB"},
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_conversion_settings(config)
        assert settings.kfdx_folder == {"Kuka": "Kuka", "MB": "MB"}

    def test_conversion_settings_read_kfdx_folder_sorted(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {"Settings": {"TechnologyConversion": {"KfdxFolder": "sorted"}}}
            ),
            encoding="utf-8",
        )
        settings = load_conversion_settings(config)
        assert settings.kfdx_folder == "sorted"

    def test_conversion_settings_empty_kfdx_folder_is_package(
        self, tmp_path: Path
    ) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps({"Settings": {"TechnologyConversion": {"KfdxFolder": ""}}}),
            encoding="utf-8",
        )
        settings = load_conversion_settings(config)
        assert settings.kfdx_folder is None

    def test_conversion_settings_read_point_and_curve(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "Point": {"UdfType": "POINT_UDF"},
                            "Curve": {"PointGap": 12},
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_conversion_settings(config)
        assert settings.default_udf_type == "POINT_UDF"
        assert settings.default_point_gap == "12"

    def test_conversion_settings_read_cgr_folder(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "CGRFolder": "config/fastener",
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_conversion_settings(config)
        assert settings.cgr_folder == "config/fastener"
        config.write_text(
            json.dumps({"ConversionSettings": {"Pathtofasteners": "fastener"}}),
            encoding="utf-8",
        )
        assert load_conversion_settings(config).cgr_folder == "fastener"

    def test_conversion_settings_read_comment_template(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "Comment": "{Date} / {DailyBundle}",
                            "CommentDateFormat": "%d.%m.%Y",
                            "CommentValues": {"DailyBundle": "DailyBundle_2026.12.16"},
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_conversion_settings(config)
        assert settings.comment == "{Date} / {DailyBundle}"
        assert settings.comment_date_format == "%d.%m.%Y"
        assert settings.comment_values == {"DailyBundle": "DailyBundle_2026.12.16"}

    def test_conversion_settings_read_comment_object(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "Comment": {
                                "Template": "{Date} / {ToolVersion}",
                                "DateFormat": "%Y%m%d",
                                "Values": {"ToolVersion": "1.0.1"},
                            }
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_conversion_settings(config)
        assert settings.comment == "{Date} / {ToolVersion}"
        assert settings.comment_date_format == "%Y%m%d"
        assert settings.comment_values == {"ToolVersion": "1.0.1"}

    def test_conversion_settings_disabled_comment(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "Comment": {
                                "Enabled": False,
                                "Template": "{Date}",
                            }
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        assert load_conversion_settings(config).comment is None

    def test_settings_load_from_master_config(self) -> None:
        settings = load_settings()
        assert settings.build.extract is True
        assert settings.build.convert is True
        assert settings.build.source is True
        assert settings.build.docs is True
        assert settings.build.v5_process is False
        assert settings.build.v5_nonprocess is False
        assert settings.build.v5_download_process is False
        assert settings.build.clean is False
        assert settings.build.steps == ("extract", "convert", "source", "docs")
        assert settings.v5_actions.include_v5 is False
        assert settings.v5_actions.existing_task == "keep"
        assert settings.v5_actions.task_name == "{TagGroupName}_{TechnologyCode}"
        assert settings.documentation.write_powerpoint is True
        assert settings.kop_extraction.include_user_xml_without_inline_commands is True
        assert settings.technology_conversion.require_process_code is True
        assert load_build_settings().steps == settings.build.steps

    def test_settings_read_nested_object(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "Build": {
                            "Extract": True,
                            "Convert": True,
                            "Source": False,
                            "Docs": False,
                        },
                        "V5Actions": {
                            "IncludeV5": True,
                            "ExistingTask": "delete-task",
                        },
                        "Documentation": {"WritePowerPoint": False},
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_settings(config)
        assert settings.build.extract is True
        assert settings.build.convert is True
        assert settings.build.source is False
        assert settings.build.docs is False
        assert settings.build.v5_process is True
        assert settings.build.v5_nonprocess is True
        assert settings.build.v5_download_process is True
        assert settings.build.steps == (
            "extract",
            "convert",
            "v5-process",
            "v5-nonprocess",
            "v5-download-process",
        )
        assert settings.v5_actions.include_v5 is True
        assert settings.v5_actions.existing_task == "delete-task"
        assert settings.documentation.write_powerpoint is False

    def test_settings_read_clean_flag(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps({"Settings": {"Build": {"Clean": True}}}),
            encoding="utf-8",
        )
        settings = load_settings(config)
        assert settings.build.clean is True
        assert "clean" not in settings.build.steps

    def test_settings_read_task_name(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps({"Settings": {"V5Actions": {"TaskName": "{ProcessCode}"}}}),
            encoding="utf-8",
        )
        settings = load_settings(config)
        assert settings.v5_actions.task_name == "{ProcessCode}"

    def test_settings_read_legacy_build_section(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "BuildSettings": {
                        "Extract": True,
                        "Convert": True,
                        "Source": False,
                        "Docs": False,
                        "IncludeV5": True,
                        "ExistingTask": "delete-task",
                        "WritePowerPoint": False,
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_settings(config)
        assert settings.build.extract is True
        assert settings.build.convert is True
        assert settings.build.source is False
        assert settings.build.docs is False
        assert settings.build.v5_process is True
        assert settings.build.v5_nonprocess is True
        assert settings.build.v5_download_process is True
        assert settings.build.steps == (
            "extract",
            "convert",
            "v5-process",
            "v5-nonprocess",
            "v5-download-process",
        )
        assert settings.v5_actions.include_v5 is True
        assert settings.v5_actions.existing_task == "delete-task"
        assert settings.documentation.write_powerpoint is False

    def test_processes_join_usertechs_on_process_code(self) -> None:
        maps = load_master_config()
        clinch = [row for row in maps.rows if row.usertech == "MB_Clinching"]
        assert [row.procs for row in clinch] == [["C110"], ["C140"], ["C170"]]
        assert [row.tk for row in clinch] == ["CL", "CL", "CL"]
        assert [row.tag_group_name for row in clinch] == [
            "ClinchingWithoutCutting",
            "ShearClinching",
            "ClinchingWithPrehole",
        ]
        glue = next(row for row in maps.rows if row.procs == ["K410"])
        assert glue.tk == "KLB"
        assert glue.tag_group_name == "Gluing1K"
        assert glue.kind == "curve"
        assert glue.delay_icon is True
        assert glue.command_overrides["glueerrorstop"].fields["task_position"] == "End"
        assert glue.command_overrides["glueinit"].fields["tag_ident"] is None
        glue_on = glue.command_overrides["glueon"]
        assert glue_on.fields["action_type"] == "Trace"
        assert glue_on.params is not None
        assert glue_on.params[0].name == "Seam No."
        c110 = next(row for row in clinch if row.procs == ["C110"])
        c140 = next(row for row in clinch if row.procs == ["C140"])
        assert c110.command_overrides["init"].fields["time"] == "0.2"
        assert c140.command_overrides["init"].fields["time"] == "0.2"
        laser = next(row for row in maps.rows if row.procs == ["L525"])
        assert laser.kind == "curve"
        assert laser.command_kind == "point"
        spot = next(row for row in maps.rows if row.procs == ["212"])
        lin = spot.command_overrides["key_lin_spot"]
        assert lin.fields["inline_form"] == "Key_PTP_SPOT"
        assert lin.fields["process"] is None
        assert lin.fields["tool_pre_post_open_distance"] == "-15;-15"
        spot232 = next(row for row in maps.rows if row.procs == ["232"])
        assert spot232.command_overrides == {}
        assert maps.icon_map["iiQKA.ServoGunExternalControl"] == "I_DNBIgpSpotWeld"
        lsr = next(row for row in maps.rows if row.procs == ["L524"])
        assert lsr.tk == "LAS"
        assert lsr.kind == "curve"
        assert lsr.tag_group_name == "RobScan"
        flow = next(row for row in maps.rows if row.procs == ["D110"])
        assert flow.red == 196
        assert flow.green == 98
        assert flow.blue == 0
        assert flow.geo is not None
        assert flow.geo.file == "*.cgr"
        stud = next(row for row in maps.rows if row.procs == ["78"])
        assert stud.geo is not None
        assert stud.geo.mode == "empty"
        assert stud.geo.enabled is True
        rivet = next(row for row in maps.rows if row.procs == ["S210"])
        assert rivet.additional_tag is not None
        assert rivet.additional_tag.preset == "mechanic"
        assert rivet.tag_copy is True
        s250 = next(row for row in maps.rows if row.procs == ["S250"])
        assert s250.geo is not None
        assert s250.geo.file == r"S240\S250Point.cgr"
        d140 = next(row for row in maps.rows if row.procs == ["D140"])
        assert d140.geo is not None
        assert d140.geo.extra_params == (("MATERIAL", "*"),)
        mig = next(row for row in maps.rows if row.procs == ["131"])
        assert mig.geo is not None
        assert mig.geo.mode == "none"
        remote = next(row for row in maps.rows if row.procs == ["L527-A"])
        assert remote.geo is not None
        assert remote.geo.enabled is False

    def test_usertech_has_inline_commands(self, tmp_path: Path) -> None:
        with_forms = tmp_path / "with.xml"
        without = tmp_path / "without.xml"
        other = tmp_path / "other.xml"
        with_forms.write_text(
            """<?xml version="1.0" encoding="utf-8"?>
<KukaTechConfiguration Name="Demo" Version="1.0.0.0">
  <Application Key="App" Name="Demo">
    <Inlineforms>
      <InlineForm Key="Init" Name="INIT" DisplayText="Init" />
    </Inlineforms>
  </Application>
</KukaTechConfiguration>
""",
            encoding="utf-8",
        )
        without.write_text(
            """<?xml version="1.0" encoding="utf-8"?>
<KukaTechConfiguration Name="Demo" Version="1.0.0.0">
  <Application Key="App" Name="Demo" />
</KukaTechConfiguration>
""",
            encoding="utf-8",
        )
        other.write_text(
            """<?xml version="1.0" encoding="utf-8"?>
<StatementDescriptionConfiguration Name="Demo" />
""",
            encoding="utf-8",
        )
        assert usertech_has_inline_commands(with_forms) is True
        assert usertech_has_inline_commands(without) is False
        assert usertech_has_inline_commands(other) is False

    def test_loads_process_and_nonprocess_keys(self) -> None:
        maps = load_master_config()
        process = process_usertechs(maps)
        nonprocess = nonprocess_usertechs(maps)
        assert "MB_Clinching" in process
        assert "MB_Gluing" in process
        assert "MB_ToolChange" in nonprocess
        assert "MB_Clinching" not in nonprocess

    def test_iter_nonprocess_xmls(self, tmp_path: Path) -> None:
        maps = load_master_config()
        clinch = tmp_path / "KSS9-MercedesPackages" / "MB_Clinching_9.0.2.83"
        tool = tmp_path / "KSS9-MercedesPackages" / "MB_ToolChange_9.0.0.23"
        clinch.mkdir(parents=True)
        tool.mkdir(parents=True)
        (clinch / "MB_ClinchingStatement.xml").write_text("<a/>", encoding="utf-8")
        (tool / "MB_ToolChange.xml").write_text("<a/>", encoding="utf-8")
        xmls = iter_nonprocess_xmls(tmp_path, maps)
        names = [path.name for path in xmls]
        assert names == ["MB_ToolChange.xml"]

    def test_iter_nonprocess_skips_aliased_process_package(
        self, tmp_path: Path
    ) -> None:
        maps = load_master_config()
        rules = load_sort_rules()
        rivet = tmp_path / "KSS9-MercedesPackages" / "MB_SPRiveting_9.0.1.41"
        rivet.mkdir(parents=True)
        (rivet / "MB_SPRiveting.xml").write_text("<a/>", encoding="utf-8")
        xmls = iter_nonprocess_xmls(tmp_path, maps, rules=rules)
        assert xmls == []
        rows = mapping_rows_for(maps, "MB_SPRiveting", rules)
        assert rows
        assert any("S210" in row.procs for row in rows)


class TestClassifyUserTech:
    def test_sort_rules_load_from_master_config(self) -> None:
        rules = load_sort_rules()
        assert "iiQKA" in rules.kuka_match
        assert "MB_" in rules.mb_match
        assert "MB_BaseProject" in rules.no_delivery
        assert "StateControl" in rules.no_delivery
        assert rules.mapped_key("MB_SPRiveting") == "MB_SelfPierceRiveting"
        assert rules.mapped_key("MB_BlindRivetWeber") == "MB_BlindRivetingWeber"
        assert rules.mapped_key("MB_FlowDrillFasten") == "MB_FlowDrillFastening"

    def test_kuka_process_packages(self) -> None:
        maps = load_master_config()
        rules = load_sort_rules()
        assert (
            classify_usertech_bucket("iiQKA.ArcTechBasic_5.2.1.415", maps, rules)
            == "Kuka"
        )
        assert (
            classify_usertech_bucket(
                "iiQKA.ServoGunExternalControl_4.0.4.27", maps, rules
            )
            == "Kuka"
        )
        assert (
            classify_usertech_bucket("iiQKA.ServoGunRoboSpin_4.0.0.121", maps, rules)
            == "Kuka"
        )

    def test_mb_process_packages_use_folder_aliases(self) -> None:
        maps = load_master_config()
        rules = load_sort_rules()
        assert classify_usertech_bucket("MB_Clinching_9.0.2.83", maps, rules) == "MB"
        assert classify_usertech_bucket("MB_Gluing_9.0.1.70", maps, rules) == "MB"
        assert classify_usertech_bucket("MB_SPRiveting_9.0.1.41", maps, rules) == "MB"
        assert (
            classify_usertech_bucket("MB_BlindRivetWeber_1.0.0.4", maps, rules) == "MB"
        )
        assert (
            classify_usertech_bucket("MB_FlowDrillFasten_9.0.1.27", maps, rules) == "MB"
        )

    def test_no_delivery_takes_precedence(self) -> None:
        maps = load_master_config()
        rules = load_sort_rules()
        assert (
            classify_usertech_bucket("MB_BaseProject_90.0.15.170", maps, rules)
            == "NoDelivery"
        )
        assert (
            classify_usertech_bucket(
                "MB_BaseProject_20261208_125945_90.0.17.200", maps, rules
            )
            == "NoDelivery"
        )
        assert (
            classify_usertech_bucket("iiQKA.StateControl_3.0.0.814", maps, rules)
            == "NoDelivery"
        )
        assert (
            classify_usertech_bucket(
                "iiQKA.StateControl_3.1.0.39",
                maps,
                rules,
                xml_name="StatementDescription.xml",
            )
            == "NoDelivery"
        )
        assert (
            classify_usertech_bucket(
                "MB_ToolChange_9.0.0.23",
                maps,
                rules,
                xml_name="StateControl.xml",
            )
            == "NoDelivery"
        )

    def test_no_proc_code_and_unmapped(self) -> None:
        maps = load_master_config()
        rules = load_sort_rules()
        assert (
            classify_usertech_bucket("MB_ToolChange_9.0.0.23", maps, rules)
            == "NoProcCode"
        )
        assert (
            classify_usertech_bucket(
                "iiQKA.ServoGunEqualizingTech_4.0.1.53", maps, rules
            )
            == "NoProcCode"
        )
        assert (
            classify_usertech_bucket("TCP.control_1.1.0.22", maps, rules)
            == "NoProcCode"
        )


class TestKfdxFolder:
    def test_global_prefix_and_package_tokens(self) -> None:
        assert resolve_kfdx_folder("MB_BlindRivetWeber_9.0.2.21", None) is None
        assert resolve_kfdx_folder("MB_BlindRivetWeber_9.0.2.21", "package") is None
        assert resolve_kfdx_folder("MB_BlindRivetWeber_9.0.2.21", "MB") == "MB"
        assert converter_kfdx_folder(None) is None
        assert converter_kfdx_folder("package") is None
        assert converter_kfdx_folder("sorted") is None
        assert converter_kfdx_folder("MB") == "MB"
        assert converter_kfdx_folder({"Kuka": "Kuka", "MB": "MB"}) is None
        assert kfdx_folder_is_per_package("sorted") is True
        assert kfdx_folder_is_per_package({"MB": "MB"}) is True
        assert kfdx_folder_is_per_package("MB") is False
        assert kfdx_folder_is_per_package(None) is False

    def test_sorted_uses_kuka_and_mb_buckets(self) -> None:
        maps = load_master_config()
        rules = load_sort_rules()
        assert (
            resolve_kfdx_folder("MB_BlindRivetWeber_9.0.2.21", "sorted", maps, rules)
            == "MB"
        )
        assert (
            resolve_kfdx_folder("iiQKA.ArcTechBasic_5.3.0.108", "sorted", maps, rules)
            == "Kuka"
        )

    def test_bucket_map_and_package_fallback(self) -> None:
        maps = load_master_config()
        rules = load_sort_rules()
        spec = {"Kuka": "Kuka", "MB": "MB"}
        assert (
            resolve_kfdx_folder("MB_BlindRivetWeber_9.0.2.21", spec, maps, rules)
            == "MB"
        )
        assert (
            resolve_kfdx_folder("iiQKA.ArcTechBasic_5.3.0.108", spec, maps, rules)
            == "Kuka"
        )
        assert resolve_kfdx_folder("MB_ToolChange_9.0.0.23", spec, maps, rules) is None
        assert (
            resolve_kfdx_folder(
                "MB_BlindRivetWeber_9.0.2.21",
                {"MB": "package", "Kuka": "Kuka"},
                maps,
                rules,
            )
            is None
        )
