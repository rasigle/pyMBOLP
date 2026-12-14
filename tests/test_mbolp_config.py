from __future__ import annotations

import json
from pathlib import Path

import pytest

from mbolp.config import (
    classify_usertech_bucket,
    iter_nonprocess_xmls,
    load_build_settings,
    load_conversion_settings,
    load_master_config,
    load_pipeline_options,
    load_settings,
    load_sort_rules,
    mapping_rows_for,
    nonprocess_usertechs,
    process_usertechs,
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
        assert layout.config == root / "config" / "MasterConfig.json"
        assert layout.usertechs == root / "work" / "01_UserTechs"
        assert layout.sorted_usertechs == root / "work" / "02_SortedUserTechs"
        assert layout.ertc == root / "work" / "03_TechnologyXML"
        assert layout.sorted_ertc == root / "work" / "04_SortedTechnologyXML"
        assert layout.docs == root / "work" / "05_docs"
        assert layout.source == root / "work" / "06_Source"
        assert layout.kops is None

    def test_layout_from_root(self, tmp_path: Path) -> None:
        layout = Layout.from_root(tmp_path)
        assert layout.kops is None
        assert layout.usertechs == tmp_path / "work" / "01_UserTechs"
        assert layout.sorted_usertechs == tmp_path / "work" / "02_SortedUserTechs"
        assert layout.ertc == tmp_path / "work" / "03_TechnologyXML"
        assert layout.sorted_ertc == tmp_path / "work" / "04_SortedTechnologyXML"
        assert layout.docs == tmp_path / "work" / "05_docs"
        assert layout.source == tmp_path / "work" / "06_Source"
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

    def test_layout_from_config_path(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        config = config_dir / "MasterConfig.json"
        config.write_text(
            json.dumps({"Kops": "bundle"}),
            encoding="utf-8",
        )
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
        assert layout.root == tmp_path
        assert layout.kops == kops

    def test_layout_source_from_default_folders(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps({"Settings": {"DefaultFolders": {"Source": "legacy/source"}}}),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path)
        assert layout.source == tmp_path / "legacy" / "source"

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
    def test_pipeline_options_default_excludes_xml_without_inline(self) -> None:
        options = load_pipeline_options()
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
                    "KukaUserTechProcessMapping": [],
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
                    "KukaUserTechProcessMapping": [],
                }
            ),
            encoding="utf-8",
        )
        options = load_pipeline_options(config)
        assert options.include_user_xml_without_inline_commands is True

    def test_conversion_settings_load_from_master_config(self) -> None:
        settings = load_conversion_settings()
        assert settings.require_process_code is True
        assert settings.kfdx_folder is None
        assert settings.default_point_gap == "10"
        assert settings.default_icon == "I_GbfPCA_ADH"
        assert settings.default_udf_type == "DCMWld_CAR_Point"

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

    def test_settings_load_from_master_config(self) -> None:
        settings = load_settings()
        assert settings.build.steps == ("extract", "convert", "source", "docs")
        assert settings.v5_actions.include_v5 is False
        assert settings.v5_actions.existing_task == "keep"
        assert settings.documentation.write_powerpoint is True
        assert settings.kop_extraction.include_user_xml_without_inline_commands is False
        assert settings.technology_conversion.require_process_code is True
        assert load_build_settings().steps == settings.build.steps

    def test_settings_read_nested_object(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "Build": {"Steps": ["extract", "convert"]},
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
        assert settings.build.steps == ("extract", "convert")
        assert settings.v5_actions.include_v5 is True
        assert settings.v5_actions.existing_task == "delete-task"
        assert settings.documentation.write_powerpoint is False

    def test_settings_read_legacy_build_section(self, tmp_path: Path) -> None:
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "BuildSettings": {
                        "Steps": ["extract", "convert"],
                        "IncludeV5": True,
                        "ExistingTask": "delete-task",
                        "WritePowerPoint": False,
                    }
                }
            ),
            encoding="utf-8",
        )
        settings = load_settings(config)
        assert settings.build.steps == ("extract", "convert")
        assert settings.v5_actions.include_v5 is True
        assert settings.v5_actions.existing_task == "delete-task"
        assert settings.documentation.write_powerpoint is False

    def test_split_sections_join_on_process_code(self) -> None:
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
        assert glue.new_tag_group is True
        assert glue.add_tag_name is True
        assert maps.icon_map["iiQKA.ServoGunExternalControl"] == "I_DNBIgpSpotWeld"
        lsr = next(row for row in maps.rows if row.procs == ["L524"])
        assert lsr.tk is None
        assert lsr.tag_group_name == "RobScan"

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

    def test_no_proc_code_and_unmapped(self) -> None:
        maps = load_master_config()
        rules = load_sort_rules()
        assert (
            classify_usertech_bucket("MB_ToolChange_9.0.0.23", maps, rules)
            == "NoProcCode"
        )
        assert (
            classify_usertech_bucket("iiQKA.StateControl_3.0.0.814", maps, rules)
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
