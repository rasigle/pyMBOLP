from __future__ import annotations

import json
import re
import zipfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mbolp.config import ConversionSettings
from mbolp.paths import Layout
from mbolp.steps.convert import (
    convert_usertech_to_ertc,
    flatten_technology_xmls,
    format_technology_comment,
    insert_root_comment,
)
from mbolp.steps.extract import extract_usertech, sort_usertechs
from mbolp.version import __version__

SAMPLE_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<KukaTechConfiguration Name="Demo" Version="1.0.0.0">
  <Application Key="App" Name="Demo App">
    <Inlineforms>
      <InlineForm Key="Init" Name="INIT" DisplayText="Init">
        <ParameterRef Key="P1" />
      </InlineForm>
    </Inlineforms>
  </Application>
</KukaTechConfiguration>
"""

NO_INLINE_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<KukaTechConfiguration Name="Demo" Version="1.0.0.0">
  <Application Key="App" Name="No Forms" />
</KukaTechConfiguration>
"""


def _write_kop(path: Path, entries: dict[str, str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


class TestExtractUsertech:
    def test_requires_kops(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="KOP folder is required"):
            extract_usertech(layout=Layout.from_root(tmp_path))

    def test_uses_json_kops(self, tmp_path: Path) -> None:
        kops = tmp_path / "bundle"
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "MasterConfig.json").write_text(
            json.dumps({"Kops": str(kops)}),
            encoding="utf-8",
        )
        with pytest.raises(FileNotFoundError, match="KOP folder not found"):
            extract_usertech(layout=Layout.from_root(tmp_path))

    def test_keeps_bundle_and_package_folder(self, tmp_path: Path) -> None:
        kops = tmp_path / "kops"
        _write_kop(
            kops / "KSS9-MercedesPackages" / "DemoPkg_1.2.3.4.kop",
            {"UserTech/Sample.xml": SAMPLE_XML},
        )
        out = tmp_path / "UserTechs"
        result = extract_usertech(kops, out)
        written = out / "KSS9-MercedesPackages" / "DemoPkg_1.2.3.4" / "Sample.xml"
        assert result.extracted_packages == 1
        assert result.extracted_xml_files == 1
        assert written.is_file()
        assert "Demo App" in written.read_text(encoding="utf-8")
        sorted_xml = tmp_path / "SortedUserTechs" / "NoProcCode" / "Sample.xml"
        assert result.sorted_usertechs == tmp_path / "SortedUserTechs"
        assert sorted_xml.is_file()
        assert result.sorted_counts["NoProcCode"] == 1

    def test_sorts_packages_into_flat_buckets(self, tmp_path: Path) -> None:
        kops = tmp_path / "kops"
        packages = {
            "KSS9-KukaLicensePackages/iiQKA.ArcTechBasic_5.2.1.415.kop": "ArcSeam.xml",
            "KSS9-MercedesPackages/MB_Clinching_9.0.2.83.kop": "MB_ClinchingStatement.xml",
            "KSS9-MercedesPackages/MB_SPRiveting_9.0.1.41.kop": "MB_SPRiveting.xml",
            "KSS9-MercedesPackages/MB_ToolChange_9.0.0.23.kop": "MB_ToolChange.xml",
            "KSS9-MercedesPackages/MB_BaseProject_90.0.15.170.kop": "MB_BASEPROJECT_VEL.xml",
            "KSS9-KukaLicensePackages/iiQKA.StateControl_3.0.0.814.kop": "StateControl.xml",
            "KSS9-ThirdPartyLicensePackages/TCP.control_1.1.0.22.kop": "TCPcontrol.xml",
        }
        for relative, xml_name in packages.items():
            _write_kop(kops / relative, {f"UserTech/{xml_name}": SAMPLE_XML})
        out = tmp_path / "UserTechs"
        sorted_out = tmp_path / "SortedUserTechs"
        result = extract_usertech(kops, out, sorted_output=sorted_out)
        assert result.extracted_packages == 7
        assert (out / "KSS9-MercedesPackages" / "MB_Clinching_9.0.2.83").is_dir()
        assert (sorted_out / "Kuka" / "ArcSeam.xml").is_file()
        assert (sorted_out / "MB" / "MB_ClinchingStatement.xml").is_file()
        assert (sorted_out / "MB" / "MB_SPRiveting.xml").is_file()
        assert (sorted_out / "NoProcCode" / "MB_ToolChange.xml").is_file()
        assert (sorted_out / "NoProcCode" / "TCPcontrol.xml").is_file()
        assert (sorted_out / "NoDelivery" / "MB_BASEPROJECT_VEL.xml").is_file()
        assert (sorted_out / "NoDelivery" / "StateControl.xml").is_file()
        assert result.sorted_counts == {
            "Kuka": 1,
            "MB": 2,
            "NoProcCode": 2,
            "NoDelivery": 2,
        }

    def test_sorts_no_delivery_by_package_or_xml_substring(
        self, tmp_path: Path
    ) -> None:
        source = tmp_path / "UserTechs" / "KSS9-MercedesPackages"
        dated = source / "MB_BaseProject_20261208_125945_90.0.17.200"
        dated.mkdir(parents=True)
        (dated / "MB_BASEPROJECT_VEL.xml").write_text("<a/>", encoding="utf-8")
        (dated / "StatementDescription.xml").write_text("<a/>", encoding="utf-8")
        tool = source / "MB_ToolChange_9.0.0.23"
        tool.mkdir(parents=True)
        (tool / "MB_ToolChange.xml").write_text("<a/>", encoding="utf-8")
        (tool / "StateControl.xml").write_text("<a/>", encoding="utf-8")
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "KopExtractionSettings": {
                        "IncludeUserXmlWithoutInlineCommands": True,
                    },
                    "UserTechs": {"MB_ToolChange": {}},
                    "KukaUserTechSorting": {
                        "NoDelivery": ["MB_BaseProject", "StateControl"],
                    },
                }
            ),
            encoding="utf-8",
        )
        dest = tmp_path / "SortedUserTechs"
        counts = sort_usertechs(source, dest, config=config)
        assert (dest / "NoDelivery" / "MB_BASEPROJECT_VEL.xml").is_file()
        assert (dest / "NoDelivery" / "StatementDescription.xml").is_file()
        assert (dest / "NoDelivery" / "StateControl.xml").is_file()
        assert (dest / "NoProcCode" / "MB_ToolChange.xml").is_file()
        assert counts["NoDelivery"] == 3
        assert counts["NoProcCode"] == 1

    def test_skips_usertech_xml_without_inline_commands(self, tmp_path: Path) -> None:
        kops = tmp_path / "kops"
        _write_kop(
            kops / "KSS9-MercedesPackages" / "MB_Clinching_9.0.2.83.kop",
            {
                "UserTech/MB_ClinchingStatement.xml": SAMPLE_XML,
                "UserTech/StatementDescription.xml": NO_INLINE_XML,
            },
        )
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "KopExtractionSettings": {
                        "IncludeUserXmlWithoutInlineCommands": False,
                    },
                    "UserTechs": {
                        "MB_Clinching": {"ProcessCodes": ["C110"]},
                    },
                    "Processes": {
                        "C110": {"TechnologyCode": "CL"},
                    },
                    "KukaUserTechSorting": {"MBMatch": ["MB_"]},
                }
            ),
            encoding="utf-8",
        )
        out = tmp_path / "UserTechs"
        sorted_out = tmp_path / "SortedUserTechs"
        extract_usertech(kops, out, sorted_output=sorted_out, config=config)
        assert (
            out
            / "KSS9-MercedesPackages"
            / "MB_Clinching_9.0.2.83"
            / "StatementDescription.xml"
        ).is_file()
        assert (sorted_out / "MB" / "MB_ClinchingStatement.xml").is_file()
        assert not (sorted_out / "MB" / "StatementDescription.xml").exists()

    def test_includes_usertech_xml_without_inline_when_configured(
        self, tmp_path: Path
    ) -> None:
        kops = tmp_path / "kops"
        _write_kop(
            kops / "KSS9-MercedesPackages" / "MB_Clinching_9.0.2.83.kop",
            {
                "UserTech/MB_ClinchingStatement.xml": SAMPLE_XML,
                "UserTech/StatementDescription.xml": NO_INLINE_XML,
            },
        )
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "KopExtractionSettings": {
                        "IncludeUserXmlWithoutInlineCommands": True,
                    },
                    "UserTechs": {
                        "MB_Clinching": {"ProcessCodes": ["C110"]},
                    },
                    "Processes": {
                        "C110": {"TechnologyCode": "CL"},
                    },
                    "KukaUserTechSorting": {"MBMatch": ["MB_"]},
                }
            ),
            encoding="utf-8",
        )
        sorted_out = tmp_path / "SortedUserTechs"
        extract_usertech(
            kops,
            tmp_path / "UserTechs",
            sorted_output=sorted_out,
            config=config,
        )
        assert (sorted_out / "MB" / "MB_ClinchingStatement.xml").is_file()
        assert (sorted_out / "MB" / "StatementDescription.xml").is_file()

    def test_sort_usertechs_overwrites_same_name_in_bucket(
        self, tmp_path: Path, caplog: Any
    ) -> None:
        import logging

        usertechs = tmp_path / "UserTechs"
        first = usertechs / "KSS9-KukaLicensePackages" / "iiQKA.ArcTechBasic_5.2.1.415"
        second = (
            usertechs
            / "KSS9-MercedesPackages"
            / "iiQKA.ServoGunExternalControl_4.0.4.27"
        )
        first.mkdir(parents=True)
        second.mkdir(parents=True)
        (first / "Shared.xml").write_text(
            SAMPLE_XML.replace("Demo App", "A"), encoding="utf-8"
        )
        (second / "Shared.xml").write_text(
            SAMPLE_XML.replace("Demo App", "B"), encoding="utf-8"
        )
        caplog.set_level(logging.WARNING)
        counts = sort_usertechs(usertechs, tmp_path / "SortedUserTechs")
        dest = tmp_path / "SortedUserTechs" / "Kuka" / "Shared.xml"
        assert dest.read_text(encoding="utf-8") == SAMPLE_XML.replace("Demo App", "B")
        assert counts["Kuka"] == 1
        assert any("Overwriting" in rec.message for rec in caplog.records)

    def test_missing_folder_raises(self, tmp_path: Path) -> None:
        import pytest

        with pytest.raises(FileNotFoundError):
            extract_usertech(tmp_path / "missing")


class TestConvertUsertech:
    def test_forwards_directory_mode(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        class FakeConverter:
            def __init__(self, **kwargs: Any) -> None:
                captured["init"] = kwargs

            def convert_directory(self, root: Path, **kwargs: Any) -> SimpleNamespace:
                captured["root"] = root
                captured["kwargs"] = kwargs
                return SimpleNamespace(failures=[], configs=[], written=[], skipped=[])

        monkeypatch.setattr("mbolp.steps.convert.KukaToErtcConverter", FakeConverter)
        usertechs = tmp_path / "UserTechs"
        usertechs.mkdir()
        config = tmp_path / "MasterConfig.json"
        config.write_text("[]", encoding="utf-8")
        layout = Layout.from_root(tmp_path)
        convert_usertech_to_ertc(
            usertechs, tmp_path / "out", config=config, layout=layout
        )
        assert captured["root"] == usertechs
        assert captured["kwargs"]["mapping"] == config
        assert captured["kwargs"]["require_process_code"] is True
        assert captured["kwargs"]["require_inline_forms"] is True
        assert captured["init"]["default_point_gap"] == "10"
        assert captured["init"]["default_icon"] == "I_GbfPCA_ADH"
        assert captured["init"]["default_udf_type"] == "DCMWld_CAR_Point"
        assert captured["init"]["cgr_folder"] is None
        assert (tmp_path / "SortedTechnologyXML").is_dir()

    def test_require_inline_forms_follows_master_config(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        class FakeConverter:
            def __init__(self, **kwargs: Any) -> None:
                captured["init"] = kwargs

            def convert_directory(self, root: Path, **kwargs: Any) -> SimpleNamespace:
                captured["kwargs"] = kwargs
                return SimpleNamespace(failures=[], configs=[], written=[], skipped=[])

        monkeypatch.setattr("mbolp.steps.convert.KukaToErtcConverter", FakeConverter)
        usertechs = tmp_path / "UserTechs"
        usertechs.mkdir()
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
        convert_usertech_to_ertc(
            usertechs,
            tmp_path / "out",
            config=config,
            layout=Layout.from_root(tmp_path),
        )
        assert captured["kwargs"]["require_inline_forms"] is False

    def test_conversion_settings_forwarded_to_converter(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        class FakeConverter:
            def __init__(self, **kwargs: Any) -> None:
                captured["init"] = kwargs

            def convert_directory(self, root: Path, **kwargs: Any) -> SimpleNamespace:
                captured["kwargs"] = kwargs
                return SimpleNamespace(failures=[], configs=[], written=[], skipped=[])

        monkeypatch.setattr("mbolp.steps.convert.KukaToErtcConverter", FakeConverter)
        usertechs = tmp_path / "UserTechs"
        usertechs.mkdir()
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "ConversionSettings": {
                        "RequireProcessCode": False,
                        "KfdxFolder": "MB",
                        "CGRFolder": "fastener",
                        "DefaultPointGap": "7",
                        "DefaultIcon": "I_Test",
                        "DefaultUdfType": "TEST_UDF",
                    },
                    "UserTechs": {},
                }
            ),
            encoding="utf-8",
        )
        convert_usertech_to_ertc(
            usertechs,
            tmp_path / "out",
            config=config,
            layout=Layout.from_root(tmp_path),
        )
        assert captured["kwargs"]["require_process_code"] is False
        assert captured["kwargs"]["kfdx_folder"] == "MB"
        assert captured["init"]["kfdx_folder"] == "MB"
        assert captured["init"]["default_point_gap"] == "7"
        assert captured["init"]["default_icon"] == "I_Test"
        assert captured["init"]["default_udf_type"] == "TEST_UDF"
        assert captured["init"]["cgr_folder"] == tmp_path / "fastener"

    def test_kfdx_folder_map_is_resolved_per_package(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        captured: dict[str, Any] = {}

        class FakeConverter:
            def __init__(self, **kwargs: Any) -> None:
                captured["init"] = kwargs

            def convert_directory(self, root: Path, **kwargs: Any) -> SimpleNamespace:
                captured["kwargs"] = kwargs
                return SimpleNamespace(failures=[], configs=[], written=[], skipped=[])

        monkeypatch.setattr("mbolp.steps.convert.KukaToErtcConverter", FakeConverter)
        usertechs = tmp_path / "UserTechs"
        usertechs.mkdir()
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "KfdxFolder": {"Kuka": "Kuka", "MB": "MB"},
                        }
                    },
                    "UserTechs": {},
                }
            ),
            encoding="utf-8",
        )
        convert_usertech_to_ertc(
            usertechs,
            tmp_path / "out",
            config=config,
            layout=Layout.from_root(tmp_path),
        )
        assert captured["init"]["kfdx_folder"] is None
        assert captured["kwargs"]["kfdx_folder"] is None

    def test_kfdx_folder_map_writes_mb_and_kuka_prefixes(self, tmp_path: Path) -> None:
        mb = tmp_path / "UserTechs" / "KSS9-MercedesPackages" / "MB_Clinching_9.0.3.92"
        kuka = (
            tmp_path
            / "UserTechs"
            / "KSS9-KukaLicensePackages"
            / "iiQKA.ArcTechBasic_5.3.0.108"
        )
        mb.mkdir(parents=True)
        kuka.mkdir(parents=True)
        (mb / "MB_ClinchingStatement.xml").write_text(SAMPLE_XML, encoding="utf-8")
        (kuka / "ArcSeam.xml").write_text(SAMPLE_XML, encoding="utf-8")
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "RequireProcessCode": True,
                            "KfdxFolder": {"Kuka": "Kuka", "MB": "MB"},
                        }
                    },
                    "UserTechs": {
                        "MB_Clinching": {"ProcessCodes": ["C110"]},
                        "iiQKA.ArcTechBasic": {"ProcessCodes": ["131"]},
                    },
                    "Processes": {
                        "C110": {
                            "TechnologyCode": "CL",
                            "ProcessType": "Point",
                        },
                        "131": {
                            "TechnologyCode": "SWM",
                            "ProcessType": "Curve",
                        },
                    },
                }
            ),
            encoding="utf-8",
        )
        result = convert_usertech_to_ertc(
            tmp_path / "UserTechs",
            tmp_path / "out",
            config=config,
            layout=Layout.from_root(tmp_path),
        )
        assert result.ok
        mb_xml = (
            tmp_path
            / "out"
            / "KSS9-MercedesPackages"
            / "MB_Clinching_9.0.3.92"
            / "Technology#C110.xml"
        )
        kuka_xml = (
            tmp_path
            / "out"
            / "KSS9-KukaLicensePackages"
            / "iiQKA.ArcTechBasic_5.3.0.108"
            / "Technology#131.xml"
        )
        assert 'kfdxFile="MB\\MB_ClinchingStatement.xml"' in mb_xml.read_text(
            encoding="utf-8"
        )
        assert 'kfdxFile="Kuka\\ArcSeam.xml"' in kuka_xml.read_text(encoding="utf-8")

    def test_kfdx_folder_package_keeps_versioned_folder(self, tmp_path: Path) -> None:
        pkg = (
            tmp_path
            / "UserTechs"
            / "KSS9-MercedesPackages"
            / "MB_BlindRivetWeber_9.0.2.21"
        )
        pkg.mkdir(parents=True)
        (pkg / "MB_BlindRivetWeberStatements.xml").write_text(
            SAMPLE_XML, encoding="utf-8"
        )
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "Settings": {
                        "TechnologyConversion": {
                            "KfdxFolder": "package",
                        }
                    },
                    "UserTechs": {
                        "MB_BlindRivetWeber": {"ProcessCodes": ["N310"]},
                    },
                    "Processes": {
                        "N310": {
                            "TechnologyCode": "SBM",
                            "ProcessType": "Point",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        result = convert_usertech_to_ertc(
            tmp_path / "UserTechs",
            tmp_path / "out",
            config=config,
            layout=Layout.from_root(tmp_path),
        )
        assert result.ok
        xml = (
            tmp_path
            / "out"
            / "KSS9-MercedesPackages"
            / "MB_BlindRivetWeber_9.0.2.21"
            / "Technology#N310.xml"
        )
        assert (
            'kfdxFile="MB_BlindRivetWeber_9.0.2.21\\MB_BlindRivetWeberStatements.xml"'
            in xml.read_text(encoding="utf-8")
        )

    def test_flattens_technology_xml_into_sorted_folder(self, tmp_path: Path) -> None:
        tree = tmp_path / "03_TechnologyXML" / "KSS9-MercedesPackages" / "MB_Gluing"
        tree.mkdir(parents=True)
        xml = tree / "Technology#K410.xml"
        xml.write_text("<Root/>", encoding="utf-8")
        dest = tmp_path / "04_SortedTechnologyXML"
        count = flatten_technology_xmls(tmp_path / "03_TechnologyXML", dest)
        assert count == 1
        assert (dest / "Technology#K410.xml").is_file()
        assert list(dest.rglob("*.xml")) == [dest / "Technology#K410.xml"]

    def test_writes_root_comment_from_template(self, tmp_path: Path) -> None:
        pkg = tmp_path / "UserTechs" / "KSS9-MercedesPackages" / "MB_Clinching_9.0.3.92"
        pkg.mkdir(parents=True)
        (pkg / "MB_ClinchingStatement.xml").write_text(SAMPLE_XML, encoding="utf-8")
        kops = tmp_path / "DailyBundle" / "20261216"
        kops.mkdir(parents=True)
        config = tmp_path / "MasterConfig.json"
        config.write_text(
            json.dumps(
                {
                    "InputData": {
                        "MbolpVersion": "4.2",
                        "KUKAUserTechKopPackagesRootPath": str(kops),
                        "MBOLPTargetPath": "MBOLP_V{MbolpVersion}/final_package",
                    },
                    "Settings": {
                        "TechnologyConversion": {
                            "Comment": (
                                "{Date} / {DailyBundle} / MB_OLP V{MbolpVersion} "
                                "/ {ToolName}_{ToolVersion}"
                            ),
                            "CommentValues": {"ToolVersion": "1.0.1"},
                        }
                    },
                    "UserTechs": {
                        "MB_Clinching": {"ProcessCodes": ["C110"]},
                    },
                    "Processes": {
                        "C110": {
                            "TechnologyCode": "CL",
                            "ProcessType": "Point",
                            "TagGroup": "Clinching",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        layout = Layout.from_root(tmp_path, config=config)
        result = convert_usertech_to_ertc(
            tmp_path / "UserTechs",
            tmp_path / "out",
            config=config,
            layout=layout,
        )
        assert result.ok
        xml = (
            tmp_path
            / "out"
            / "KSS9-MercedesPackages"
            / "MB_Clinching_9.0.3.92"
            / "Technology#C110.xml"
        )
        text = xml.read_text(encoding="utf-8")
        assert (
            text.index("<Root>")
            < text.index("<!--")
            < text.index("<TagGroupTechnolegies>")
        )
        stamp = (
            r"<!-- \d{4}\.\d{2}\.\d{2} / DailyBundle_2026\.12\.16 / "
            r"MB_OLP V4\.2 / MB_Tech_Tool_1\.0\.1 -->"
        )
        assert re.search(stamp, text)
        sorted_xml = tmp_path / "SortedTechnologyXML" / "Technology#C110.xml"
        assert re.search(stamp, sorted_xml.read_text(encoding="utf-8"))


class TestTechnologyComment:
    def test_format_fills_built_in_and_custom_placeholders(
        self, tmp_path: Path
    ) -> None:
        kops = tmp_path / "Mercedes DailyBundle" / "20261216"
        kops.mkdir(parents=True)
        layout = replace(
            Layout.from_root(tmp_path),
            kops=kops,
            mbolp_version="4.2",
            source=tmp_path / "MBOLP_V4.2" / "final_package",
        )
        settings = ConversionSettings(
            comment_values={"ToolVersion": "1.0.1", "Stamp": "custom"}
        )
        text = format_technology_comment(
            "{Date} / {DailyBundle} / MB_OLP V{MbolpVersion} / "
            "{ToolName}_{ToolVersion} / {Stamp} / {Proc}",
            settings=settings,
            layout=layout,
            path=tmp_path / "Technology#C110.xml",
            now=datetime(2026, 12, 17, 8, 30),
        )
        assert text == (
            "2026.12.17 / DailyBundle_2026.12.16 / MB_OLP V4.2 / "
            "MB_Tech_Tool_1.0.1 / custom / C110"
        )

    def test_format_inline_date_and_unknown_placeholder(self) -> None:
        text = format_technology_comment(
            "{Date:%d.%m.%Y} / {Missing}",
            now=datetime(2026, 12, 17),
        )
        assert text == "17.12.2026 / {Missing}"

    def test_format_default_tool_version_is_package_version(self) -> None:
        text = format_technology_comment(
            "{ToolName}_{Version}",
            now=datetime(2026, 12, 17),
        )
        assert text == f"MB_Tech_Tool_{__version__}"

    def test_insert_root_comment_replaces_existing(self) -> None:
        xml = "<?xml version='1.0'?>\n<Root>\n\t<!-- old -->\n\t<Child/>\n</Root>\n"
        updated = insert_root_comment(xml, "2026.12.17 / DailyBundle_2026.12.16")
        assert updated.count("<!--") == 1
        assert "<!-- 2026.12.17 / DailyBundle_2026.12.16 -->" in updated
        assert "old" not in updated

    def test_insert_root_comment_strips_double_hyphen(self) -> None:
        xml = "<Root>\n\t<Child/>\n</Root>\n"
        updated = insert_root_comment(xml, "a -- b --> c")
        assert "<!-- a - b -> c -->" in updated
