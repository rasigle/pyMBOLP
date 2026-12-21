from __future__ import annotations

from pathlib import Path

import pytest
from pymercedes.mb_olp.ertc_proc_xml import (
    ErtcTechnologyConfig,
    ErtcTechnologyRepository,
)

from mbolp.actions.plan import (
    ACTION_VERSION,
    format_process_task_name,
    is_circ_action_name,
    is_lin_action_name,
    plan_config,
    plan_from_repository,
    plan_usertech_xml,
    summarize,
    tech_xmls_from_directory,
)
from mbolp.config import load_master_config
from mbolp.report.summaries import summarize_usertech_xml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MASTER_CONFIG = _REPO_ROOT / "config" / "MasterConfig.json"

SPOT_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<Root>
	<TagGroupTechnolegies>
		<TagGroupTechnology Name="212" NewTagGroup="False" AddTagName="False">Spot</TagGroupTechnology>
	</TagGroupTechnolegies>
	<ActionConfiguration>
		<Action PROC="212" TK="SWP">
			<ActionCommand Name="ServoGunExternal.Key_PTP_SPOT" ActionType="DoubleMoveMechanism" OLPInfo="OLPMoveAction" InlineForm="Key_PTP_SPOT" Direction="After"/>
			<ActionCommand Name="ServoGunExternal.Key_LIN_SPOT" ActionType="DoubleMoveMechanism" OLPInfo="OLPMoveAction" InlineForm="Key_LIN_SPOT" Direction="After"/>
		</Action>
	</ActionConfiguration>
</Root>
"""

GLUE_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<Root>
	<TagGroupTechnolegies>
		<TagGroupTechnology Name="K410" NewTagGroup="True" AddTagName="True">MB_Gluing-1K</TagGroupTechnology>
	</TagGroupTechnolegies>
	<ActionConfiguration>
		<Action PROC="K410" TK="KLB">
			<ActionCommand Name="MB_GluingStatements.GlueInit" Time="0.0" Direction="Before" ActionType="Delay" icon="I_GbfPCA_ADH" OLPInfo="OLPAction" InlineForm="GlueInit"/>
			<ActionCommand Name="MB_GluingStatements.GlueOn" Direction="After" ActionType="Trace" icon="I_GbfPCA_ADH" OLPInfo="OLPAction" InlineForm="GlueOn"/>
			<ActionCommand Name="MB_GluingStatements.GlueOff" Direction="Before" ActionType="Trace" icon="I_GbfPCA_ADH" OLPInfo="OLPAction" InlineForm="GlueOff"/>
		</Action>
	</ActionConfiguration>
</Root>
"""

CLINCH_DUP_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<Root>
	<TagGroupTechnolegies>
		<TagGroupTechnology Name="C110">Clinchen</TagGroupTechnology>
	</TagGroupTechnolegies>
	<ActionConfiguration>
		<Action PROC="C110" TK="CL">
			<ActionCommand Name="MB_Clinching.GEN2_MAGFILL" ActionType="Delay" OLPInfo="OLPAction" InlineForm="GEN2_LOADCLIP"/>
			<ActionCommand Name="MB_Clinching.GEN2_LOADCLIP" ActionType="Delay" OLPInfo="OLPAction" InlineForm="GEN2_LOADCLIP"/>
			<ActionCommand Name="MB_Clinching.LIN_MB_CL_Process" Process="yes" ActionType="DoubleMoveMechanism" OLPInfo="OLPMoveAction" InlineForm="LIN_MB_CL_Process"/>
		</Action>
	</ActionConfiguration>
</Root>
"""

EXAMPLES = Path(r"D:\Work\10_Dev\pyMercedes\examples\mb_olp\ertc_xml")


def _write_tech(folder: Path, proc: str, xml: str) -> Path:
    path = folder / f"Technology#{proc}.xml"
    path.write_text(xml, encoding="utf-8")
    return path


class TestPlanConfig:
    def test_spot_motion_commands_get_robot_motion_and_attributes(
        self, tmp_path: Path
    ) -> None:
        path = _write_tech(tmp_path, "212", SPOT_XML)
        config = ErtcTechnologyConfig.read_from_file(path)
        task = plan_config(config)

        assert task.name == "Spot_SWP"
        assert task.proc == "212"
        assert task.display_name == "Spot"
        assert len(task.operations) == 2

        ptp = task.operations[0]
        assert ptp.name == "ServoGunExternal.Key_PTP_SPOT"
        assert ptp.needs_robot_motion is True
        assert ptp.is_lin_motion is False
        assert ptp.is_circ_motion is False
        assert ptp.action.name == "ServoGunExternal.Key_PTP_SPOT"
        assert ptp.action.action_type == "DoubleMoveMechanism"
        assert ptp.action.proc == "212"
        assert ptp.action.olp_info == "OLPMoveAction"
        assert ptp.action.action_version == ACTION_VERSION
        assert ptp.action.action_icon == ""
        assert ptp.action.before_reference is False

        lin = task.operations[1]
        assert lin.name == "ServoGunExternal.Key_LIN_SPOT"
        assert lin.needs_robot_motion is True
        assert lin.is_lin_motion is True
        assert lin.is_circ_motion is False

    def test_glue_delay_and_trace_do_not_create_motion(self, tmp_path: Path) -> None:
        path = _write_tech(tmp_path, "K410", GLUE_XML)
        task = plan_config(ErtcTechnologyConfig.read_from_file(path))

        assert task.name == "MB_Gluing_1K_KLB"
        assert [op.name for op in task.operations] == [
            "MB_GluingStatements.GlueInit",
            "MB_GluingStatements.GlueOn",
            "MB_GluingStatements.GlueOff",
        ]
        assert [op.needs_robot_motion for op in task.operations] == [
            False,
            False,
            False,
        ]
        assert all(op.is_lin_motion is False for op in task.operations)
        assert task.operations[0].action.action_type == "Delay"
        assert task.operations[0].action.before_reference is True
        assert task.operations[0].action.action_icon == "I_GbfPCA_ADH"
        assert task.operations[1].action.action_type == "Trace"
        assert task.operations[1].action.olp_info == "OLPAction"
        assert task.operations[1].action.proc == "K410"
        assert all(op.action.action_icon == "I_GbfPCA_ADH" for op in task.operations)

    def test_operation_and_action_use_action_command_name(self, tmp_path: Path) -> None:
        path = _write_tech(tmp_path, "C110", CLINCH_DUP_XML)
        task = plan_config(ErtcTechnologyConfig.read_from_file(path))
        names = [op.name for op in task.operations]
        assert names == [
            "MB_Clinching.GEN2_MAGFILL",
            "MB_Clinching.GEN2_LOADCLIP",
            "MB_Clinching.LIN_MB_CL_Process",
        ]
        assert [op.action.name for op in task.operations] == names
        assert task.operations[2].needs_robot_motion is True
        assert task.operations[2].is_lin_motion is True
        assert task.operations[0].is_lin_motion is False

    def test_keeps_hash_in_operation_and_action_names(self, tmp_path: Path) -> None:
        xml = """\
<?xml version="1.0" encoding="utf-8"?>
<Root>
	<TagGroupTechnolegies>
		<TagGroupTechnology Name="78">Stud</TagGroupTechnology>
	</TagGroupTechnolegies>
	<ActionConfiguration>
		<Action PROC="78" TK="ST">
			<ActionCommand Name="MB_StudWelding_Weld.MB_StudWeldingUT#WeldLIN" ActionType="DoubleMoveMechanism" OLPInfo="OLPMoveAction" InlineForm="MB_StudWeldingUT#WeldLIN"/>
		</Action>
	</ActionConfiguration>
</Root>
"""
        path = _write_tech(tmp_path, "78", xml)
        task = plan_config(ErtcTechnologyConfig.read_from_file(path))
        name = "MB_StudWelding_Weld.MB_StudWeldingUT#WeldLIN"
        assert task.operations[0].name == name
        assert task.operations[0].action.name == name
        assert task.operations[0].is_lin_motion is True
        assert task.operations[0].is_circ_motion is False

    def test_circ_motion_command(self, tmp_path: Path) -> None:
        xml = """\
<?xml version="1.0" encoding="utf-8"?>
<Root>
	<TagGroupTechnolegies>
		<TagGroupTechnology Name="131">ArcSeam</TagGroupTechnology>
	</TagGroupTechnolegies>
	<ActionConfiguration>
		<Action PROC="131" TK="ARC">
			<ActionCommand Name="ArcSeamStatement.keyIlfTyp_ArcMoveCIRC" ActionType="DoubleMoveMechanism" OLPInfo="OLPMoveAction" InlineForm="keyIlfTyp_ArcMoveCIRC"/>
		</Action>
	</ActionConfiguration>
</Root>
"""
        path = _write_tech(tmp_path, "131", xml)
        task = plan_config(ErtcTechnologyConfig.read_from_file(path))
        circ = task.operations[0]
        assert circ.needs_robot_motion is True
        assert circ.is_circ_motion is True
        assert circ.is_lin_motion is False


class TestPlanFromRepository:
    def test_one_task_per_file_sorted_by_proc(self, tmp_path: Path) -> None:
        _write_tech(tmp_path, "K410", GLUE_XML)
        _write_tech(tmp_path, "212", SPOT_XML)
        repo = ErtcTechnologyRepository.from_directory(tmp_path)
        tasks = plan_from_repository(repo)
        assert [task.proc for task in tasks] == ["212", "K410"]
        assert [task.name for task in tasks] == ["Spot_SWP", "MB_Gluing_1K_KLB"]

    def test_plan_from_directory_matches_repository(self, tmp_path: Path) -> None:
        _write_tech(tmp_path, "K410", GLUE_XML)
        tasks = tech_xmls_from_directory(tmp_path)
        assert len(tasks) == 1
        assert tasks[0].proc == "K410"
        assert "K410" in summarize(tasks)

    def test_missing_folder_raises(self, tmp_path: Path) -> None:
        with pytest.raises(NotADirectoryError):
            tech_xmls_from_directory(tmp_path / "missing")


@pytest.mark.skipif(
    not EXAMPLES.is_dir(), reason="pymercedes example ERTC folder missing"
)
class TestRealExampleFolder:
    def test_c110_and_k410(self) -> None:
        tasks = tech_xmls_from_directory(EXAMPLES)
        by_proc = {task.proc: task for task in tasks}
        assert "C110" in by_proc
        assert "K410" in by_proc
        c110 = by_proc["C110"]
        assert any(op.needs_robot_motion for op in c110.operations)
        assert any(op.is_lin_motion for op in c110.operations)
        assert any(op.action.olp_info == "OLPMoveAction" for op in c110.operations)
        assert all(op.action.action_version == "1.0" for op in c110.operations)
        assert all(op.action.proc == "C110" for op in c110.operations)
        k410 = by_proc["K410"]
        assert all(op.action.proc == "K410" for op in k410.operations)
        assert all(op.action.olp_info == "OLPAction" for op in k410.operations)
        assert all(op.action.action_icon == "I_GbfPCA_ADH" for op in k410.operations)
        assert all(op.is_lin_motion is False for op in k410.operations)


USERTECH_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<KukaTechConfiguration Name="Demo" Version="1.0.0.0">
  <Application Key="App" Name="Demo App">
    <Inlineforms>
      <InlineForm Key="Init" Name="INIT" DisplayText="Init" InlineFormIcon="I_Init">
        <ParameterRef Key="P1" />
      </InlineForm>
      <MotionInlineForm Key="Move" DisplayName="Move" DefaultMotionType="LIN">
        <MotionLin Key="MbIlfLinKey" Name="LIN" MotionType="LIN">
          <ParameterRef Key="P2" />
        </MotionLin>
      </MotionInlineForm>
      <ScopeInlineForm Key="Seam" Name="SEAM">
        <InlineFormRef Key="Move" />
      </ScopeInlineForm>
    </Inlineforms>
  </Application>
</KukaTechConfiguration>
"""


class TestPlanUserTechXml:
    def test_one_action_per_teachable_inline_form(self, tmp_path: Path) -> None:
        path = tmp_path / "MB_ToolChange.xml"
        path.write_text(USERTECH_XML, encoding="utf-8")
        task = plan_usertech_xml(path)
        assert task is not None
        assert task.proc == "MB_ToolChange"
        assert task.name == "MB_ToolChange"
        assert [op.name for op in task.operations] == ["App.INIT", "App.Move"]
        init = task.operations[0]
        assert init.needs_robot_motion is False
        assert init.action.action_type == "Delay"
        assert init.action.olp_info == "OLPAction"
        assert init.action.proc == "MB_ToolChange"
        assert init.action.action_icon == "I_Init"
        move = task.operations[1]
        assert move.needs_robot_motion is True
        assert move.is_lin_motion is True
        assert move.action.action_type == "DoubleMoveMechanism"
        assert move.action.olp_info == "OLPMoveAction"

    def test_custom_motion_inline_form_is_a_move_action(self, tmp_path: Path) -> None:
        path = tmp_path / "ArcSeam.xml"
        path.write_text(
            """<?xml version="1.0" encoding="utf-8"?>
<KukaTechConfiguration Name="ArcSeam" Version="5.3.0.108">
  <Application Key="ArcSeamStatement" Name="ArcSeam">
    <Inlineforms>
      <ScopeInlineForm Key="ArcSeam" Name="SEAM">
        <InlineFormRef Key="ArcOn" />
      </ScopeInlineForm>
      <CustomMotionInlineForm Key="ArcOn" Name="ArcOn" DisplayText="ArcOn LIN">
        <ParameterRef Key="pMotionArcOn" />
      </CustomMotionInlineForm>
      <InlineForm Key="ArcSwitch" Name="ArcSwitch" DisplayText="ArcSwi" />
    </Inlineforms>
  </Application>
</KukaTechConfiguration>
""",
            encoding="utf-8",
        )
        task = plan_usertech_xml(path)
        assert task is not None
        assert [op.name for op in task.operations] == [
            "ArcSeamStatement.ArcOn",
            "ArcSeamStatement.ArcSwitch",
        ]
        arc_on = task.operations[0]
        assert arc_on.needs_robot_motion is True
        assert arc_on.is_lin_motion is True
        assert arc_on.action.action_type == "DoubleMoveMechanism"
        assert arc_on.action.olp_info == "OLPMoveAction"
        switch = task.operations[1]
        assert switch.needs_robot_motion is False
        assert switch.action.action_type == "Delay"

    def test_custom_motion_summary_row_is_a_move_command(self, tmp_path: Path) -> None:
        path = tmp_path / "ArcSeam.xml"
        path.write_text(
            """<?xml version="1.0" encoding="utf-8"?>
<KukaTechConfiguration Name="ArcSeam" Version="5.3.0.108">
  <Application Key="ArcSeamStatement" Name="ArcSeam">
    <Inlineforms>
      <ScopeInlineForm Key="ArcSeam" Name="SEAM">
        <InlineFormRef Key="ArcOn" />
      </ScopeInlineForm>
      <CustomMotionInlineForm Key="ArcOn" Name="ArcOn" DisplayText="ArcOn LIN">
        <ParameterRef Key="pMotionArcOn" />
      </CustomMotionInlineForm>
      <InlineForm Key="ArcSwitch" Name="ArcSwitch" DisplayText="ArcSwi" />
    </Inlineforms>
  </Application>
</KukaTechConfiguration>
""",
            encoding="utf-8",
        )
        summary = summarize_usertech_xml(path)
        assert [row.name for row in summary.commands] == [
            "ArcSeamStatement.ArcOn",
            "ArcSeamStatement.ArcSwitch",
        ]
        arc_on = summary.commands[0]
        assert arc_on.form_kind == "CustomMotionInlineForm"
        assert arc_on.action_type == "DoubleMoveMechanism"
        assert arc_on.olp_info == "OLPMoveAction"
        assert arc_on.key == "ArcOn"
        switch = summary.commands[1]
        assert switch.form_kind == "InlineForm"
        assert switch.action_type == "Delay"

    def test_skips_non_tech_package(self, tmp_path: Path) -> None:
        path = tmp_path / "other.xml"
        path.write_text("<a/>", encoding="utf-8")
        assert plan_usertech_xml(path) is None


class TestProcessTaskName:
    def test_default_pattern_from_xml(self, tmp_path: Path) -> None:
        path = _write_tech(tmp_path, "212", SPOT_XML)
        task = plan_config(ErtcTechnologyConfig.read_from_file(path))
        assert task.name == "Spot_SWP"

    def test_pattern_from_processes_mapping(self, tmp_path: Path) -> None:
        path = _write_tech(tmp_path, "212", SPOT_XML)
        maps = load_master_config(_MASTER_CONFIG)
        task = plan_config(ErtcTechnologyConfig.read_from_file(path), maps=maps)
        assert task.name == "Spotweld_SWP"

    def test_custom_pattern_uses_process_code(self, tmp_path: Path) -> None:
        path = _write_tech(tmp_path, "212", SPOT_XML)
        task = plan_config(
            ErtcTechnologyConfig.read_from_file(path),
            task_name="{ProcessCode}",
        )
        assert task.name == "T_212"

    def test_format_process_task_name_tokens(self) -> None:
        assert (
            format_process_task_name(
                "{TagGroupName}_{TechnologyCode}",
                process_code="212",
                tag_group_name="Spotweld",
                technology_code="SWP",
            )
            == "Spotweld_SWP"
        )
        assert (
            format_process_task_name(
                "{TagGroup}_{TK}",
                process_code="L524-A",
                tag_group_name="RobScan Aluminium",
                technology_code="LAS",
            )
            == "RobScan_Aluminium_LAS"
        )


class TestIsLinActionName:
    def test_lin_tokens_and_suffixes(self) -> None:
        assert is_lin_action_name("ServoGunExternal.Key_LIN_SPOT")
        assert is_lin_action_name("LIN_MB_CL_Process")
        assert is_lin_action_name("MB_StudWeldingUT#WeldLIN")
        assert is_lin_action_name("ArcSeamStatement#keyIlfTyp_ArcOnLIN")
        assert is_lin_action_name("ChangeDoser_LIN")

    def test_ptp_and_clinch_are_not_lin(self) -> None:
        assert is_lin_action_name("ServoGunExternal.Key_PTP_SPOT") is False
        assert is_lin_action_name("MB_Clinching.GEN2_MAGFILL") is False
        assert is_lin_action_name("Clinching") is False
        assert is_lin_action_name("") is False
        assert is_lin_action_name("ArcSeamStatement#keyIlfTyp_ArcMoveCIRC") is False


class TestIsCircActionName:
    def test_circ_tokens_and_suffixes(self) -> None:
        assert is_circ_action_name("ArcSeamStatement.keyIlfTyp_ArcMoveCIRC")
        assert is_circ_action_name("keyIlfTyp_ArcOffCIRC")
        assert is_circ_action_name("CIRC_MB_Process")
        assert is_circ_action_name("ArcMoveSCIRC")

    def test_lin_and_ptp_are_not_circ(self) -> None:
        assert is_circ_action_name("ServoGunExternal.Key_LIN_SPOT") is False
        assert is_circ_action_name("Key_PTP_SPOT") is False
        assert is_circ_action_name("") is False
