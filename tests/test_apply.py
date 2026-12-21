from __future__ import annotations

import math
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest
from pyv5robotlib.core.pose import Pose
from pyv5robotlib.robot.generic_action import (
    child_reference_for_action,
    create_generic_action_reference,
)
from pyv5robotlib.robot.motion import configure_robot_motion
from pyv5robotlib.robot.task import clear_operations, list_operations

from mbolp.actions.apply import (
    CARTESIAN_CONFIG_S2,
    CIRCULAR_MOVE,
    DEFAULT_LIN_MOTION_PROFILE,
    DEFAULT_TAG,
    DEFAULT_TAG_GROUP,
    HOME_OPERATION_NAME,
    JOINT_MOVE,
    LINEAR_MOVE,
    REACHABLE_JOINT_DEGREES,
    VIA_FALLBACK_X_MM,
    VIA_FALLBACK_Z_MM,
    VIA_OFF_OPERATION_NAME,
    VIA_OFFSET_MM,
    VIA_TO_OPERATION_NAME,
    ApplyResult,
    ExistingTaskAction,
    V5ActionCatalogWriter,
    _robot_world_pose,
    _set_cartesian_config,
    _via_cartesian_pose,
    base_profile_candidates,
    cartesian_pose_from_motion,
    create_named_operation,
    ensure_generic_action,
    ensure_robot_motion,
    first_or_create_tag,
    offset_pose,
    pick_ms_motion_profile,
    pick_numbered_profile,
    reachable_cartesian_pose,
    reachable_joint_radians,
    set_action_attributes,
    set_string_parameter,
    set_tag_proc,
    tool_profile_candidates,
)
from mbolp.actions.plan import PlannedAction, PlannedOperation, PlannedTask


class FakeTag:
    def __init__(self, name: str) -> None:
        self.name = name
        self.com_tag = self
        self.parameters = FakeParameters()
        self.user_ref_properties = self.parameters
        self.reference_product = self
        self.world_pose = Pose()

    def get_world_pose(self) -> Pose:
        return self.world_pose

    def set_world_pose(self, pose: Pose) -> None:
        self.world_pose = pose


class FakeGroup:
    def __init__(self, name: str, tags: list[FakeTag] | None = None) -> None:
        self.name = name
        self._tags = list(tags or [])

    def get_tags(self) -> list[FakeTag]:
        return list(self._tags)

    def ensure_tag(self, name: str) -> FakeTag:
        tag = FakeTag(name)
        self._tags.append(tag)
        return tag


class FakeTask:
    def __init__(self, name: str) -> None:
        self.name = name
        self.com_task = self
        self.operations: list[str] = []
        self.children_activities: list[Any] = []

    def delete_operations(self, _operations: tuple[Any, ...]) -> None:
        self.operations.clear()
        self.children_activities.clear()


class FakeRobot:
    def __init__(self, groups: list[FakeGroup] | None = None) -> None:
        self.name = "010RB_100"
        self._groups = list(groups or [])
        self.tasks: dict[str, FakeTask] = {}
        self.deleted: list[str] = []
        self.product = SimpleNamespace(begin_quiet_refresh=lambda: nullcontext())

    def get_tag_groups(self) -> list[FakeGroup]:
        return list(self._groups)

    def ensure_tag_group(self, name: str) -> FakeGroup:
        group = FakeGroup(name)
        self._groups.append(group)
        return group

    def ensure_robot_task(self, name: str) -> FakeTask:
        task = self.tasks.get(name)
        if task is None:
            task = FakeTask(name)
            self.tasks[name] = task
        return task

    def try_get_task(self, name: str) -> FakeTask | None:
        return self.tasks.get(name)

    def delete_robot_task(self, name: str) -> None:
        self.deleted.append(name)
        self.tasks.pop(name, None)


class FakeParameters:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get_item(self, name: str) -> Any:
        if name not in self.values:
            raise AttributeError(name)
        return SimpleNamespace(value=self.values[name])

    def create_string(self, name: str, value: str) -> None:
        self.values[name] = value


class TestSetStringParameter:
    def test_creates_missing_parameter(self) -> None:
        parameters = FakeParameters()
        set_string_parameter(parameters, "PROC", "C110")
        assert parameters.values["PROC"] == "C110"

    def test_updates_existing_parameter(self) -> None:
        parameters = FakeParameters()
        parameters.values["OLPInfo"] = "old"
        existing = SimpleNamespace()
        existing.value = "old"
        parameters.get_item = lambda name: existing  # type: ignore[method-assign]
        set_string_parameter(parameters, "OLPInfo", "OLPAction")
        assert existing.value == "OLPAction"


class TestFirstOrCreateTag:
    def test_returns_first_existing_tag(self) -> None:
        tag = FakeTag("Weld.1")
        robot = FakeRobot([FakeGroup("Welds", [tag])])
        assert first_or_create_tag(robot) is tag  # type: ignore[arg-type]

    def test_creates_placeholder_in_document_tag_list(self, monkeypatch: Any) -> None:
        group = FakeGroup(DEFAULT_TAG_GROUP)
        captured: dict[str, Any] = {}

        def fake_ensure(document: Any, name: str) -> FakeGroup:
            captured["document"] = document
            captured["name"] = name
            return group

        monkeypatch.setattr(
            "pyv5robotlib.robot.tag_group.V5TagGroup.ensure_in_document", fake_ensure
        )
        document = object()
        session = SimpleNamespace(active_document=lambda: document)
        robot = FakeRobot()
        tag = first_or_create_tag(robot, session=session)  # type: ignore[arg-type]
        assert tag.name == DEFAULT_TAG
        assert captured["document"] is document
        assert captured["name"] == DEFAULT_TAG_GROUP
        assert robot._groups == []

    def test_uses_application_when_session_has_no_document(
        self, monkeypatch: Any
    ) -> None:
        group = FakeGroup(DEFAULT_TAG_GROUP)
        monkeypatch.setattr(
            "pyv5robotlib.robot.tag_group.V5TagGroup.ensure_in_document",
            lambda _document, _name: group,
        )
        document = object()
        robot = FakeRobot()
        robot.product = SimpleNamespace(
            begin_quiet_refresh=lambda: nullcontext(),
            _application=SimpleNamespace(try_active_document=lambda: document),
        )
        tag = first_or_create_tag(robot)  # type: ignore[arg-type]
        assert tag.name == DEFAULT_TAG

    def test_raises_when_no_document(self) -> None:
        robot = FakeRobot()
        with pytest.raises(RuntimeError, match="TagList"):
            first_or_create_tag(robot)  # type: ignore[arg-type]

    def test_created_tag_gets_proc_attribute(self, monkeypatch: Any) -> None:
        group = FakeGroup(DEFAULT_TAG_GROUP)
        monkeypatch.setattr(
            "pyv5robotlib.robot.tag_group.V5TagGroup.ensure_in_document",
            lambda _document, _name: group,
        )
        document = object()
        session = SimpleNamespace(active_document=lambda: document)
        robot = FakeRobot()
        tag = first_or_create_tag(  # type: ignore[arg-type]
            robot, session=session, proc="C110"
        )
        assert tag.name == "C110"
        assert tag.parameters.values["PROC"] == "C110"

    def test_numeric_proc_gets_a_letter_prefix(self, monkeypatch: Any) -> None:
        group = FakeGroup(DEFAULT_TAG_GROUP)
        monkeypatch.setattr(
            "pyv5robotlib.robot.tag_group.V5TagGroup.ensure_in_document",
            lambda _document, _name: group,
        )
        session = SimpleNamespace(active_document=lambda: object())
        tag = first_or_create_tag(  # type: ignore[arg-type]
            FakeRobot(), session=session, proc="131"
        )
        assert tag.name == f"{DEFAULT_TAG}_131"
        assert tag.parameters.values["PROC"] == "131"

    def test_created_tag_passes_document_when_writing_proc(
        self, monkeypatch: Any
    ) -> None:
        group = FakeGroup(DEFAULT_TAG_GROUP)
        monkeypatch.setattr(
            "pyv5robotlib.robot.tag_group.V5TagGroup.ensure_in_document",
            lambda _document, _name: group,
        )
        captured: dict[str, Any] = {}

        def fake_set_tag_proc(
            tag: Any, proc: str, *, document: Any | None = None
        ) -> None:
            captured["tag"] = tag
            captured["proc"] = proc
            captured["document"] = document
            tag.parameters.values["PROC"] = proc

        monkeypatch.setattr("mbolp.actions.apply.set_tag_proc", fake_set_tag_proc)
        document = object()
        session = SimpleNamespace(active_document=lambda: document)
        tag = first_or_create_tag(  # type: ignore[arg-type]
            FakeRobot(), session=session, proc="212"
        )
        assert tag.name == f"{DEFAULT_TAG}_212"
        assert captured["proc"] == "212"
        assert captured["document"] is document


class TestSetActionAttributes:
    def test_writes_version_proc_and_olp_info(self) -> None:
        parameters = FakeParameters()
        action = SimpleNamespace(parameters=parameters)
        planned = PlannedAction(
            name="GlueInit",
            action_type="Delay",
            proc="K410",
            olp_info="OLPAction",
        )
        set_action_attributes(action, planned)
        assert parameters.values == {
            "ActionVersion": "1.0",
            "PROC": "K410",
            "OLPInfo": "OLPAction",
        }

    def test_reads_parameters_from_com_when_wrapper_has_none(self) -> None:
        from mbolp.actions.apply import _action_parameters

        params = FakeParameters()
        action = SimpleNamespace(com_object=SimpleNamespace(Parameters=params))
        assert _action_parameters(action) is params

    def test_writes_action_icon_when_set(self) -> None:
        parameters = FakeParameters()
        action = SimpleNamespace(parameters=parameters)
        planned = PlannedAction(
            name="GlueInit",
            action_type="Delay",
            proc="K410",
            olp_info="OLPAction",
            action_icon="I_GbfPCA_ADH",
        )
        set_action_attributes(action, planned)
        assert parameters.values["ActionIcon"] == "I_GbfPCA_ADH"


class TestSetTagProc:
    def test_writes_proc_on_user_ref_properties(self) -> None:
        tag = FakeTag("C110")
        set_tag_proc(tag, "C110")
        assert tag.parameters.values["PROC"] == "C110"

    def test_writes_proc_after_product_cast(self, monkeypatch: Any) -> None:
        params = FakeParameters()
        product = SimpleNamespace(
            reference_product=SimpleNamespace(user_ref_properties=params)
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.parameters._cast_tag_to_product", lambda _com: product
        )
        tag = SimpleNamespace(name="ErtcCatalogTag_78", com_tag=SimpleNamespace())
        set_tag_proc(tag, "78")
        assert params.values["PROC"] == "78"

    def test_writes_proc_via_selection_product(self) -> None:
        params = FakeParameters()
        product = SimpleNamespace(
            Name="ErtcCatalog4_.1",
            ReferenceProduct=SimpleNamespace(UserRefProperties=params),
        )

        class FakeSelection:
            def __init__(self) -> None:
                self.items: list[Any] = []

            def Clear(self) -> None:
                self.items.clear()

            def Add(self, obj: Any) -> None:
                self.items.append(obj)

            def Item(self, index: int) -> Any:
                if index != 1:
                    raise IndexError(index)
                return SimpleNamespace(LeafProduct=product, Value=product)

        document = SimpleNamespace(Selection=FakeSelection())
        tag = SimpleNamespace(name="ErtcCatalogTag_78", com_tag=SimpleNamespace())
        set_tag_proc(tag, "78", document=document)
        assert params.values["PROC"] == "78"

    def test_reports_missing_properties(self) -> None:
        tag = SimpleNamespace(name="T", com_tag=SimpleNamespace())
        with pytest.raises(RuntimeError, match="UserRefProperties"):
            set_tag_proc(tag, "C110")


class TestWriter:
    def test_robot_is_required(self) -> None:
        with pytest.raises(TypeError, match="robot must not be None"):
            V5ActionCatalogWriter(None)  # type: ignore[arg-type]

    def test_creates_task_operation_motion_and_action(self, monkeypatch: Any) -> None:
        robot = FakeRobot([FakeGroup("G", [FakeTag("T1")])])
        created: list[tuple[Any, ...]] = []

        def fake_create_named_operation(task: FakeTask, name: str) -> SimpleNamespace:
            task.operations.append(name)
            created.append(("operation", name))
            return SimpleNamespace(name=name)

        def fake_ensure_robot_motion(
            operation: Any, tag: Any, **kwargs: Any
        ) -> SimpleNamespace:
            created.append(("motion", tag.name, kwargs.get("lin")))
            return SimpleNamespace(name="RobotMotion", tag=tag)

        def fake_ensure_generic_action(
            operation: Any, planned: PlannedAction, reference: Any
        ) -> SimpleNamespace:
            ref_name = None
            if reference is not None:
                ref_name = getattr(reference, "name", None)
            created.append(("action", planned.name, planned.action_type, ref_name))
            return SimpleNamespace(name=planned.name, parameters=FakeParameters())

        monkeypatch.setattr(
            "mbolp.actions.apply.create_named_operation", fake_create_named_operation
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_robot_motion", fake_ensure_robot_motion
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_generic_action", fake_ensure_generic_action
        )
        monkeypatch.setattr("mbolp.actions.apply.set_via_mode", lambda *_: None)

        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name="Clinchen",
                source_path=None,
                operations=(
                    PlannedOperation(
                        name="LIN_MB_CL_Process",
                        needs_robot_motion=True,
                        is_lin_motion=True,
                        action=PlannedAction(
                            name="MB_Clinching.LIN_MB_CL_Process",
                            action_type="DoubleMoveMechanism",
                            proc="C110",
                            olp_info="OLPMoveAction",
                        ),
                    ),
                    PlannedOperation(
                        name="Init",
                        needs_robot_motion=False,
                        action=PlannedAction(
                            name="MB_Clinching.Init",
                            action_type="Delay",
                            proc="C110",
                            olp_info="OLPAction",
                            before_reference=True,
                        ),
                    ),
                ),
            ),
        )

        result = V5ActionCatalogWriter(robot, motion_tag=FakeTag("T1")).apply(plan)  # type: ignore[arg-type]
        assert result.ok
        assert result.tasks == 1
        assert result.operations == 2
        assert result.actions == 2
        assert result.motions == 1
        assert "C110" in robot.tasks
        assert created[0] == ("operation", "LIN_MB_CL_Process")
        assert created[1] == ("motion", "T1", True)
        assert created[2][0] == "action"
        assert created[2][1] == "MB_Clinching.LIN_MB_CL_Process"
        assert created[2][3] == "RobotMotion"
        assert created[3] == ("operation", "Init")
        assert created[4][0] == "action"
        assert created[4][1] == "MB_Clinching.Init"
        assert created[4][3] is None

    def test_complete_program_wraps_process_operations(self, monkeypatch: Any) -> None:
        robot = FakeRobot()
        created: list[tuple[Any, ...]] = []
        via_modes: list[tuple[str, int]] = []
        motion_types: list[int] = []
        joint_targets: list[list[float]] = []
        via_to = FakeTag("C110_ViaTo")
        via_off = FakeTag("C110_ViaOff")
        joints = [0.1, -1.2, 1.3, 0.0, 1.4, 0.0]

        def fake_create_named_operation(task: FakeTask, name: str) -> SimpleNamespace:
            task.operations.append(name)
            created.append(("operation", name))
            return SimpleNamespace(name=name)

        def fake_ensure_robot_motion(
            operation: Any, tag: Any, **kwargs: Any
        ) -> SimpleNamespace:
            created.append(
                (
                    "motion",
                    tag.name,
                    kwargs.get("lin"),
                    kwargs.get("tool_number"),
                    kwargs.get("base_number"),
                )
            )
            return SimpleNamespace(name="RobotMotion", tag=tag)

        def fake_ensure_generic_action(
            operation: Any, planned: PlannedAction, reference: Any
        ) -> SimpleNamespace:
            created.append(("action", planned.name))
            return SimpleNamespace(name=planned.name, parameters=FakeParameters())

        home_profiles: list[tuple[Any, Any]] = []

        def fake_configure_robot_motion(*_args: Any, **kwargs: Any) -> None:
            home_profiles.append((kwargs.get("tool_number"), kwargs.get("base_number")))

        monkeypatch.setattr(
            "mbolp.actions.apply.create_named_operation", fake_create_named_operation
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_robot_motion", fake_ensure_robot_motion
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_generic_action", fake_ensure_generic_action
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.set_via_mode",
            lambda operation, mode: via_modes.append((operation.name, mode)),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply._get_or_create_motion",
            lambda _operation: SimpleNamespace(name="HomeMotion"),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.configure_robot_motion", fake_configure_robot_motion
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.RobotMotionProfileEditor.apply_joint_target",
            lambda _motion, settings: joint_targets.append(list(settings.joint_values)),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply._set_motion_type",
            lambda _motion, motion_type: motion_types.append(motion_type),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.V5ActionCatalogWriter._home_joint_values",
            lambda _self: joints,
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.V5ActionCatalogWriter._via_tags",
            lambda *_args: (via_to, via_off),
        )

        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name="Clinchen",
                source_path=None,
                operations=(
                    PlannedOperation(
                        name="LIN_MB_CL_Process",
                        needs_robot_motion=True,
                        is_lin_motion=True,
                        action=PlannedAction(
                            name="MB_Clinching.LIN_MB_CL_Process",
                            action_type="DoubleMoveMechanism",
                            proc="C110",
                            olp_info="OLPMoveAction",
                        ),
                    ),
                    PlannedOperation(
                        name="Init",
                        needs_robot_motion=False,
                        action=PlannedAction(
                            name="MB_Clinching.Init",
                            action_type="Delay",
                            proc="C110",
                            olp_info="OLPAction",
                        ),
                    ),
                ),
            ),
        )
        process_tag = FakeTag("T1")
        result = V5ActionCatalogWriter(
            robot, motion_tag=process_tag, complete_program=True
        ).apply(
            plan
        )  # type: ignore[arg-type]
        assert result.ok
        assert result.tasks == 1
        assert result.operations == 6
        assert result.actions == 2
        assert result.motions == 5
        assert [item[1] for item in created if item[0] == "operation"] == [
            HOME_OPERATION_NAME,
            VIA_TO_OPERATION_NAME,
            "LIN_MB_CL_Process",
            "Init",
            VIA_OFF_OPERATION_NAME,
            f"{HOME_OPERATION_NAME}_2",
        ]
        assert ("motion", "C110_ViaTo", True, 1, 1) in created
        assert ("motion", "C110_ViaOff", True, 1, 1) in created
        assert ("motion", "T1", True, 1, 1) in created
        assert home_profiles == [(1, 1), (1, 1)]
        assert joint_targets == [joints, joints]
        assert LINEAR_MOVE in motion_types
        assert (HOME_OPERATION_NAME, 0) in via_modes
        assert (VIA_TO_OPERATION_NAME, 1) in via_modes
        assert (VIA_OFF_OPERATION_NAME, 1) in via_modes
        assert ("Init", 0) in via_modes
        assert process_tag.world_pose.px == VIA_FALLBACK_X_MM
        assert process_tag.world_pose.pz == VIA_FALLBACK_Z_MM

    def test_motion_command_sets_ptp_lin_or_circ(self, monkeypatch: Any) -> None:
        robot = FakeRobot()
        types: list[int] = []
        configs: list[int] = []
        monkeypatch.setattr(
            "mbolp.actions.apply.create_named_operation",
            lambda *_args: SimpleNamespace(name="OP"),
        )
        monkeypatch.setattr("mbolp.actions.apply.set_via_mode", lambda *_args: None)
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_robot_motion",
            lambda *_args, **_kwargs: SimpleNamespace(name="RobotMotion"),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_generic_action",
            lambda *_args: SimpleNamespace(name="A", parameters=FakeParameters()),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply._set_motion_type",
            lambda _motion, motion_type: types.append(motion_type),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply._set_cartesian_config",
            lambda _motion, config=CARTESIAN_CONFIG_S2: configs.append(config),
        )
        writer = V5ActionCatalogWriter(robot, motion_tag=FakeTag("T1"))
        action = PlannedAction(
            name="Move",
            action_type="DoubleMoveMechanism",
            proc="131",
            olp_info="OLPMoveAction",
        )
        task = FakeTask("T")
        writer._apply_operation(
            task,
            PlannedOperation(
                name="Key_PTP",
                action=action,
                needs_robot_motion=True,
                is_lin_motion=False,
            ),
            FakeTag("T1"),
        )
        writer._apply_operation(
            task,
            PlannedOperation(
                name="Key_LIN",
                action=action,
                needs_robot_motion=True,
                is_lin_motion=True,
            ),
            FakeTag("T1"),
        )
        writer._apply_operation(
            task,
            PlannedOperation(
                name="Key_CIRC",
                action=action,
                needs_robot_motion=True,
                is_circ_motion=True,
            ),
            FakeTag("T1"),
        )
        assert types == [JOINT_MOVE, LINEAR_MOVE, CIRCULAR_MOVE]
        assert configs == [CARTESIAN_CONFIG_S2, CARTESIAN_CONFIG_S2]

    def test_via_sets_cartesian_config_s2(self, monkeypatch: Any) -> None:
        configs: list[int] = []
        monkeypatch.setattr(
            "mbolp.actions.apply.create_named_operation",
            lambda *_args: SimpleNamespace(name="ViaTo"),
        )
        monkeypatch.setattr("mbolp.actions.apply.set_via_mode", lambda *_args: None)
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_robot_motion",
            lambda *_args, **_kwargs: SimpleNamespace(name="RobotMotion"),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply._set_cartesian_config",
            lambda _motion, config=CARTESIAN_CONFIG_S2: configs.append(config),
        )
        V5ActionCatalogWriter(FakeRobot())._apply_via(
            FakeTask("T"), set(), VIA_TO_OPERATION_NAME, FakeTag("V")
        )
        assert configs == [CARTESIAN_CONFIG_S2]

    def test_set_cartesian_config_writes_s2(self) -> None:
        called: list[int] = []
        motion = SimpleNamespace(set_config=lambda config: called.append(config))
        _set_cartesian_config(motion)
        assert called == [CARTESIAN_CONFIG_S2]

    def test_home_joint_values_use_reachable_ready_pose(self) -> None:
        writer = V5ActionCatalogWriter(FakeRobot())
        joints = writer._home_joint_values()
        assert joints == [math.radians(value) for value in REACHABLE_JOINT_DEGREES]
        assert math.degrees(joints[1]) == pytest.approx(-90.0)
        assert math.degrees(joints[2]) == pytest.approx(90.0)

    def test_reachable_joints_pad_extra_dofs(self) -> None:
        robot = FakeRobot()
        robot.get_joint_values = lambda: [0.0] * 7  # type: ignore[method-assign]
        joints = reachable_joint_radians(robot)
        assert len(joints) == 7
        assert joints[:6] == [math.radians(value) for value in REACHABLE_JOINT_DEGREES]
        assert joints[6] == 0.0

    def test_ptp_process_motion_gets_reachable_joint_target(
        self, monkeypatch: Any
    ) -> None:
        types: list[int] = []
        joint_targets: list[list[float]] = []
        monkeypatch.setattr(
            "mbolp.actions.apply.create_named_operation",
            lambda *_args: SimpleNamespace(name="OP"),
        )
        monkeypatch.setattr("mbolp.actions.apply.set_via_mode", lambda *_args: None)
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_robot_motion",
            lambda *_args, **_kwargs: SimpleNamespace(name="RobotMotion"),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.ensure_generic_action",
            lambda *_args: SimpleNamespace(name="A", parameters=FakeParameters()),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply._set_motion_type",
            lambda _motion, motion_type: types.append(motion_type),
        )
        monkeypatch.setattr(
            "mbolp.actions.apply.RobotMotionProfileEditor.apply_joint_target",
            lambda _motion, settings: joint_targets.append(list(settings.joint_values)),
        )
        writer = V5ActionCatalogWriter(FakeRobot(), motion_tag=FakeTag("T1"))
        action = PlannedAction(
            name="Move",
            action_type="DoubleMoveMechanism",
            proc="131",
            olp_info="OLPMoveAction",
        )
        writer._apply_operation(
            FakeTask("T"),
            PlannedOperation(
                name="Key_PTP",
                action=action,
                needs_robot_motion=True,
            ),
            FakeTag("T1"),
        )
        writer._apply_operation(
            FakeTask("T"),
            PlannedOperation(
                name="Key_LIN",
                action=action,
                needs_robot_motion=True,
                is_lin_motion=True,
            ),
            FakeTag("T1"),
        )
        assert types == [JOINT_MOVE, LINEAR_MOVE]
        assert joint_targets == [reachable_joint_radians()]

    def test_cartesian_from_motion_converts_metres_to_mm(
        self, monkeypatch: Any
    ) -> None:
        monkeypatch.setattr(
            "mbolp.actions.apply.call_out_doubles",
            lambda *_args, **_kwargs: [1.2, 0.0, 1.5, 0.0, 0.0, 0.0],
        )
        pose = cartesian_pose_from_motion(SimpleNamespace())
        assert pose is not None
        assert pose.px == pytest.approx(1200.0)
        assert pose.pz == pytest.approx(1500.0)

    def test_reachable_cartesian_pose_uses_workspace_fallback(self) -> None:
        pose = reachable_cartesian_pose(FakeRobot())
        assert pose.px == VIA_FALLBACK_X_MM
        assert pose.pz == VIA_FALLBACK_Z_MM

    def test_reachable_cartesian_pose_stops_at_named_tcp(self) -> None:
        class Node:
            def __init__(
                self,
                name: str,
                pose: Pose,
                children: list[Any] | None = None,
            ) -> None:
                self.name = name
                self._pose = pose
                self._children = children or []
                self.world_calls = 0

            def get_children(self) -> list[Any]:
                return self._children

            def get_world_pose(self) -> Pose:
                self.world_calls += 1
                return self._pose

        far = Node("bolt", Pose(px=9000.0, pz=9000.0))
        flange = Node("Flange", Pose(px=100.0, pz=200.0), [far])
        root = Node("Robot", Pose(px=10.0), [flange])

        class SampleRobot:
            name = "R"
            product = root
            _joints = [0.0] * 6
            sets = 0

            def get_joint_values(self) -> list[float]:
                return list(self._joints)

            def set_joint_values(self, values: list[float]) -> None:
                self.sets += 1
                self._joints = list(values)

        robot = SampleRobot()
        joints = reachable_joint_radians(robot)
        pose = reachable_cartesian_pose(robot, joints)
        assert pose.px == 100.0
        assert pose.pz == 200.0
        assert flange.world_calls == 1
        assert far.world_calls == 0
        pose_again = reachable_cartesian_pose(robot, joints)
        assert pose_again.px == 100.0
        assert robot.sets == 2

    def test_robot_world_pose_swallows_missing_position(self) -> None:
        class BrokenRobot:
            name = "020RB_100 (KR210_R2700-2)"

            @property
            def world_pose(self) -> Pose:
                raise RuntimeError(
                    "Matrix for '020RB_100 (KR210_R2700-2)' could not be read: "
                    "'AnyObject' object has no attribute 'position'"
                )

        assert _robot_world_pose(BrokenRobot()) is None
        pose = reachable_cartesian_pose(BrokenRobot())
        assert pose.px == VIA_FALLBACK_X_MM
        assert pose.pz == VIA_FALLBACK_Z_MM

    def test_via_off_offsets_along_x(self) -> None:
        base = Pose(px=100.0, py=20.0, pz=300.0)
        off = offset_pose(base, VIA_OFFSET_MM, 0.0, 0.0)
        assert off.px == 300.0
        assert off.py == 20.0
        assert off.pz == 300.0

    def test_via_tags_place_approach_and_retract(self, monkeypatch: Any) -> None:
        group = FakeGroup(DEFAULT_TAG_GROUP)
        monkeypatch.setattr(
            "mbolp.actions.apply._catalog_tag_group",
            lambda *_args, **_kwargs: group,
        )
        process = FakeTag("C110")
        pose = Pose(px=100.0, py=0.0, pz=200.0)
        writer = V5ActionCatalogWriter(FakeRobot())
        via_to, via_off = writer._via_tags(
            PlannedTask(
                name="C110",
                proc="C110",
                display_name=None,
                source_path=None,
                operations=(),
            ),
            process,
            pose,
        )
        assert via_to is not None
        assert via_off is not None
        assert via_to.world_pose.px == 100.0
        assert via_to.world_pose.pz == 400.0
        assert via_off.world_pose.px == 300.0
        assert via_off.world_pose.pz == 200.0

    def test_via_cartesian_pose_offsets_process_tag(self) -> None:
        tag = SimpleNamespace(get_world_pose=lambda: Pose(px=10.0, py=20.0, pz=30.0))
        pose = _via_cartesian_pose(tag, VIA_OFFSET_MM)  # type: ignore[arg-type]
        assert pose.px == 10.0
        assert pose.py == 20.0
        assert pose.pz == 230.0

    def test_via_cartesian_pose_uses_reachable_fallback_at_origin(self) -> None:
        tag = SimpleNamespace(get_world_pose=lambda: Pose())
        pose = _via_cartesian_pose(tag, VIA_OFFSET_MM)  # type: ignore[arg-type]
        assert pose.px == VIA_FALLBACK_X_MM
        assert pose.pz == VIA_FALLBACK_Z_MM + VIA_OFFSET_MM

    def test_complete_program_creates_tags_for_delay_tasks(
        self, monkeypatch: Any
    ) -> None:
        action = PlannedAction(
            name="Init",
            action_type="Delay",
            proc="K410",
            olp_info="OLPAction",
        )
        idle = PlannedTask(
            name="K410",
            proc="K410",
            display_name=None,
            source_path=None,
            operations=(
                PlannedOperation(name="Init", action=action, needs_robot_motion=False),
            ),
        )
        group = FakeGroup(DEFAULT_TAG_GROUP)
        monkeypatch.setattr(
            "mbolp.actions.apply._catalog_tag_group",
            lambda *_args, **_kwargs: group,
        )
        monkeypatch.setattr("mbolp.actions.apply.set_tag_proc", lambda *_a, **_k: None)
        writer = V5ActionCatalogWriter(FakeRobot(), complete_program=True)
        tags = writer._motion_tags_by_proc((idle,))
        assert list(tags) == ["K410"]
        assert tags["K410"].name == "K410"

    def test_records_operation_errors_and_continues(self, monkeypatch: Any) -> None:
        robot = FakeRobot()
        monkeypatch.setattr(
            "mbolp.actions.apply.create_named_operation",
            lambda *_: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        plan = (
            PlannedTask(
                name="K410",
                proc="K410",
                display_name=None,
                source_path=None,
                operations=(
                    PlannedOperation(
                        name="GlueInit",
                        needs_robot_motion=False,
                        action=PlannedAction(
                            name="GlueInit",
                            action_type="Delay",
                            proc="K410",
                            olp_info="OLPAction",
                        ),
                    ),
                ),
            ),
        )
        result = V5ActionCatalogWriter(robot).apply(plan)  # type: ignore[arg-type]
        assert result.ok is False
        assert result.tasks == 1
        assert result.operations == 0
        assert result.errors
        assert "GlueInit" in result.errors[0]

    def test_empty_plan_is_ok(self) -> None:
        result = V5ActionCatalogWriter(FakeRobot()).apply(())  # type: ignore[arg-type]
        assert result == ApplyResult()

    def test_apply_ensures_tool_and_base_profiles(self, monkeypatch: Any) -> None:
        called: list[tuple[str, int, int]] = []

        def fake_ensure(
            robot: Any, *, tool_number: int, base_number: int
        ) -> tuple[str, str]:
            called.append((robot.name, tool_number, base_number))
            return ("Tool[1]", "Base[1]")

        monkeypatch.setattr("mbolp.actions.apply.ensure_numbered_profiles", fake_ensure)
        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name="Clinchen",
                source_path=None,
                operations=(),
            ),
        )
        result = V5ActionCatalogWriter(FakeRobot(), tool_number=1, base_number=1).apply(
            plan
        )  # type: ignore[arg-type]
        assert result.ok
        assert called == [("010RB_100", 1, 1)]

    def test_missing_task_factory_is_recorded_before_tasks(self) -> None:
        robot = FakeRobot()
        robot.has_robot_task_factory = False
        plan = (
            PlannedTask(
                name="T_131",
                proc="131",
                display_name=None,
                source_path=None,
                operations=(),
            ),
        )
        result = V5ActionCatalogWriter(robot).apply(plan)  # type: ignore[arg-type]
        assert result.ok is False
        assert result.tasks == 0
        assert "no factory" in result.errors[0]

    def test_invalid_existing_task_raises(self) -> None:
        with pytest.raises(ValueError, match="existing_task must be one of"):
            V5ActionCatalogWriter(FakeRobot(), existing_task="wipe")  # type: ignore[arg-type]

    def test_keep_reuses_existing_task(self) -> None:
        robot = FakeRobot()
        existing = robot.ensure_robot_task("C110")
        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name=None,
                source_path=None,
                operations=(),
            ),
        )
        result = V5ActionCatalogWriter(
            robot, existing_task=ExistingTaskAction.KEEP
        ).apply(
            plan
        )  # type: ignore[arg-type]
        assert result.ok
        assert robot.deleted == []
        assert robot.tasks["C110"] is existing

    def test_delete_task_removes_existing_then_recreates(self) -> None:
        robot = FakeRobot()
        robot.ensure_robot_task("C110")
        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name=None,
                source_path=None,
                operations=(),
            ),
        )
        result = V5ActionCatalogWriter(robot, existing_task="delete-task").apply(plan)  # type: ignore[arg-type]
        assert result.ok
        assert robot.deleted == ["C110"]
        assert "C110" in robot.tasks
        assert robot.tasks["C110"].name == "C110"

    def test_delete_task_ignores_getter_errors_and_missing_deleter(self) -> None:
        robot = FakeRobot()
        robot.try_get_task = lambda _name: (_ for _ in ()).throw(  # type: ignore[method-assign]
            AttributeError("gone")
        )
        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name=None,
                source_path=None,
                operations=(),
            ),
        )
        result = V5ActionCatalogWriter(
            robot, existing_task=ExistingTaskAction.DELETE_TASK
        ).apply(
            plan
        )  # type: ignore[arg-type]
        assert result.ok
        assert robot.deleted == []

        robot = FakeRobot()
        robot.ensure_robot_task("C110")
        robot.try_get_task = None  # type: ignore[assignment]
        result = V5ActionCatalogWriter(
            robot, existing_task=ExistingTaskAction.DELETE_TASK
        ).apply(
            plan
        )  # type: ignore[arg-type]
        assert result.ok
        assert robot.deleted == ["C110"]

        robot = FakeRobot()
        robot.ensure_robot_task("C110")
        robot.delete_robot_task = None  # type: ignore[assignment]
        result = V5ActionCatalogWriter(
            robot, existing_task=ExistingTaskAction.DELETE_TASK
        ).apply(
            plan
        )  # type: ignore[arg-type]
        assert result.ok
        assert "C110" in robot.tasks

    def test_motion_tags_by_proc_skips_when_tag_set_or_duplicate(
        self, monkeypatch: Any
    ) -> None:
        action = PlannedAction(
            name="Key_LIN",
            action_type="Delay",
            proc="C110",
            olp_info="OLPMoveAction",
        )
        motion_op = PlannedOperation(
            name="Key_LIN", action=action, needs_robot_motion=True
        )
        idle_op = PlannedOperation(name="Init", action=action, needs_robot_motion=False)
        motion_task = PlannedTask(
            name="A",
            proc="C110",
            display_name=None,
            source_path=None,
            operations=(motion_op,),
        )
        duplicate = PlannedTask(
            name="B",
            proc="C110",
            display_name=None,
            source_path=None,
            operations=(motion_op,),
        )
        idle = PlannedTask(
            name="C",
            proc="K410",
            display_name=None,
            source_path=None,
            operations=(idle_op,),
        )
        robot = FakeRobot()
        tagged = V5ActionCatalogWriter(robot, motion_tag=FakeTag("T"))
        assert tagged._motion_tags_by_proc((motion_task,)) == {}
        group = FakeGroup(DEFAULT_TAG_GROUP)
        ensured: list[str] = []
        monkeypatch.setattr(
            "mbolp.actions.apply._catalog_tag_group",
            lambda *_args, **_kwargs: ensured.append(DEFAULT_TAG_GROUP) or group,
        )
        monkeypatch.setattr("mbolp.actions.apply.set_tag_proc", lambda *_a, **_k: None)
        writer = V5ActionCatalogWriter(robot)
        tags = writer._motion_tags_by_proc((motion_task, duplicate, idle))
        assert list(tags) == ["C110"]
        assert ensured == [DEFAULT_TAG_GROUP]
        assert tags["C110"].name == "C110"

    def test_motion_tags_share_one_document_tag_group(self, monkeypatch: Any) -> None:
        action = PlannedAction(
            name="Key_LIN",
            action_type="Delay",
            proc="212",
            olp_info="OLPMoveAction",
        )
        motion = PlannedOperation(
            name="Key_LIN", action=action, needs_robot_motion=True
        )
        tasks = (
            PlannedTask(
                name="A",
                proc="212",
                display_name=None,
                source_path=None,
                operations=(motion,),
            ),
            PlannedTask(
                name="B",
                proc="C110",
                display_name=None,
                source_path=None,
                operations=(motion,),
            ),
        )
        group = FakeGroup(DEFAULT_TAG_GROUP)
        ensured: list[str] = []
        monkeypatch.setattr(
            "mbolp.actions.apply._catalog_tag_group",
            lambda *_args, **_kwargs: ensured.append(group.name) or group,
        )
        monkeypatch.setattr("mbolp.actions.apply.set_tag_proc", lambda *_a, **_k: None)
        writer = V5ActionCatalogWriter(FakeRobot())
        tags = writer._motion_tags_by_proc(tasks)
        assert ensured == [DEFAULT_TAG_GROUP]
        assert set(tags) == {"212", "C110"}
        assert tags["212"].name == f"{DEFAULT_TAG}_212"
        assert tags["C110"].name == "C110"
        assert group.get_tags() == [tags["212"], tags["C110"]]

    def test_delete_task_skips_missing_task(self) -> None:
        robot = FakeRobot()
        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name=None,
                source_path=None,
                operations=(),
            ),
        )
        result = V5ActionCatalogWriter(
            robot, existing_task=ExistingTaskAction.DELETE_TASK
        ).apply(
            plan
        )  # type: ignore[arg-type]
        assert result.ok
        assert robot.deleted == []
        assert "C110" in robot.tasks

    def test_clear_operations_empties_existing_task(self, monkeypatch: Any) -> None:
        robot = FakeRobot()
        task = robot.ensure_robot_task("C110")
        task.operations.append("OldOp")
        task.children_activities.append(SimpleNamespace(name="DelayActivity"))
        cleared: list[str] = []
        original = clear_operations

        def fake_clear(cleared_task: Any) -> None:
            cleared.append(cleared_task.name)
            original(cleared_task)

        monkeypatch.setattr("mbolp.actions.apply.clear_operations", fake_clear)
        monkeypatch.setattr(
            "pyv5robotlib.robot.task.list_operations",
            lambda listed: list(listed.operations),
        )
        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name=None,
                source_path=None,
                operations=(),
            ),
        )
        result = V5ActionCatalogWriter(robot, existing_task="clear-operations").apply(
            plan
        )  # type: ignore[arg-type]
        assert result.ok
        assert robot.deleted == []
        assert robot.tasks["C110"] is task
        assert cleared == ["C110"]
        assert task.operations == []
        assert task.children_activities == []


class TestExistingTaskAction:
    def test_parses_values(self) -> None:
        assert ExistingTaskAction.from_value("keep") is ExistingTaskAction.KEEP
        assert (
            ExistingTaskAction.from_value("clear-operations")
            is ExistingTaskAction.CLEAR_OPERATIONS
        )
        assert (
            ExistingTaskAction.from_value(ExistingTaskAction.DELETE_TASK)
            is ExistingTaskAction.DELETE_TASK
        )

    def test_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="existing_task must be one of"):
            ExistingTaskAction.from_value("wipe")


class TestClearTaskOperations:
    def test_delete_operations_clears_com_list(self, monkeypatch: Any) -> None:
        deleted: list[tuple[Any, ...]] = []
        op = SimpleNamespace(name="Init")
        task = SimpleNamespace(
            name="C110",
            com_task=SimpleNamespace(delete_operations=lambda ops: deleted.append(ops)),
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.task.list_operations",
            lambda _task: [op] if not deleted else [],
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action.children_collection", lambda _owner: None
        )
        clear_operations(task)  # type: ignore[arg-type]
        assert deleted == [(op,)]

    def test_falls_back_to_child_remove(self, monkeypatch: Any) -> None:
        removed: list[int] = []

        class Children:
            def __init__(self) -> None:
                self.count = 1
                self._item = SimpleNamespace(name="DelayActivity")

            def item(self, index: int) -> Any:
                if index != 1:
                    raise IndexError(index)
                return self._item

            def remove(self, index: int) -> None:
                removed.append(index)
                self.count = 0

        children = Children()
        task = SimpleNamespace(
            name="C110",
            com_task=SimpleNamespace(),
            children_activities=children,
        )
        monkeypatch.setattr("pyv5robotlib.robot.task.list_operations", lambda _task: [])
        clear_operations(task)  # type: ignore[arg-type]
        assert removed == [1]


class TestCreateNamedOperation:
    def test_reuses_existing(self, monkeypatch: Any) -> None:
        existing = SimpleNamespace(name="Init")
        monkeypatch.setattr(
            "pyv5robotlib.robot.task.list_operations", lambda _task: [existing]
        )
        task = SimpleNamespace(name="T", com_task=object())
        assert create_named_operation(task, "Init") is existing  # type: ignore[arg-type]

    def test_creates_when_missing(self, monkeypatch: Any) -> None:
        created_com = object()
        captured: list[tuple[Any, ...]] = []

        def fake_call(_obj: Any, method: str, *args: Any) -> Any:
            captured.append((method, *args))
            return created_com

        monkeypatch.setattr("pyv5robotlib.robot.task.list_operations", lambda _task: [])
        monkeypatch.setattr("pyv5robotlib.robot.task.call_out_dispatch", fake_call)
        wrapped = SimpleNamespace(name="")
        monkeypatch.setattr(
            "pyv5robotlib.robot.task.ComOperation", lambda _com: wrapped
        )
        task = SimpleNamespace(name="T", com_task=SimpleNamespace())
        result = create_named_operation(task, "Init")  # type: ignore[arg-type]
        assert result is wrapped
        assert wrapped.name == "Init"
        assert captured[0][0] == "CreateOperation"
        assert captured[0][1] is not None
        assert captured[0][2] is not None

    def test_appends_after_the_last_operation(self, monkeypatch: Any) -> None:
        created_com = object()
        last = SimpleNamespace(name="Init", com_object="LAST")
        captured: list[tuple[Any, ...]] = []

        def fake_call(_obj: Any, method: str, *args: Any) -> Any:
            captured.append((method, *args))
            return created_com

        monkeypatch.setattr(
            "pyv5robotlib.robot.task.list_operations", lambda _task: [last]
        )
        monkeypatch.setattr("pyv5robotlib.robot.task.call_out_dispatch", fake_call)
        wrapped = SimpleNamespace(name="")
        monkeypatch.setattr(
            "pyv5robotlib.robot.task.ComOperation", lambda _com: wrapped
        )
        task = SimpleNamespace(name="T", com_task=SimpleNamespace())
        result = create_named_operation(task, "LIN_MB_SPR_Process")  # type: ignore[arg-type]
        assert result is wrapped
        assert captured[0][0] == "CreateAfterOperation"
        assert captured[0][1] == "LAST"


class TestEnsureRobotMotion:
    def test_targets_tag(self, monkeypatch: Any) -> None:
        motion_com = object()
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion.call_out_dispatch", lambda *_args: motion_com
        )
        wrapped = SimpleNamespace(name="RobotMotion")
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion.ComRobotMotion", lambda _com: wrapped
        )
        assigned: list[Any] = []
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion._set_tag_target",
            lambda motion, tag: assigned.append((motion, tag)),
        )
        tag = SimpleNamespace(name="T1", com_tag=object())
        result = ensure_robot_motion(SimpleNamespace(name="OP"), tag)  # type: ignore[arg-type]
        assert result is wrapped
        assert assigned == [(wrapped, tag)]

    def test_create_robot_motion_passes_dispatch_nothing(
        self, monkeypatch: Any
    ) -> None:
        captured: list[tuple[Any, ...]] = []
        motion_com = object()

        def fake_call(_obj: Any, method: str, *args: Any) -> Any:
            captured.append((method, *args))
            if method == "GetRobotMotion":
                raise AttributeError(method)
            return motion_com

        monkeypatch.setattr("pyv5robotlib.robot.motion.call_out_dispatch", fake_call)
        wrapped = SimpleNamespace(name="RobotMotion")
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion.ComRobotMotion", lambda _com: wrapped
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion._set_tag_target", lambda *_args: None
        )
        tag = SimpleNamespace(name="T1", com_tag=object())
        result = ensure_robot_motion(SimpleNamespace(name="OP"), tag)  # type: ignore[arg-type]
        assert result is wrapped
        create = next(item for item in captured if item[0] == "CreateRobotMotion")
        assert create[1] is not None
        assert create[2] is True

    def test_configures_motion_before_tag(self, monkeypatch: Any) -> None:
        order: list[str] = []
        motion_com = object()
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion.call_out_dispatch", lambda *_args: motion_com
        )
        wrapped = SimpleNamespace(name="RobotMotion")
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion.ComRobotMotion", lambda _com: wrapped
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion.configure_robot_motion",
            lambda *_args, **_kwargs: order.append("configure"),
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion._set_tag_target",
            lambda *_args: order.append("tag"),
        )
        tag = SimpleNamespace(name="T1", com_tag=object())
        robot = SimpleNamespace(name="R")
        ensure_robot_motion(
            SimpleNamespace(name="OP"),
            tag,
            robot=robot,
            lin=True,
        )
        assert order == ["configure", "tag"]


class TestConfigureRobotMotion:
    def test_lin_sets_type_tool_base_and_ms_profile(self, monkeypatch: Any) -> None:
        types: list[int] = []
        applied: list[Any] = []
        motion = SimpleNamespace(set_motion_type=lambda n: types.append(n))
        controller = object()
        robot = SimpleNamespace(
            product=SimpleNamespace(
                try_get_technological_object=lambda _name: controller
            )
        )

        def fake_list(_controller: Any, method: str) -> list[str]:
            return {
                "GetToolProfiles": ["TOOL1", "TOOL2"],
                "GetObjFrameProfiles": ["BASE1"],
                "GetMotionProfiles": ["100%", "2m/s"],
            }[method]

        monkeypatch.setattr("pyv5robotlib.robot.motion._list_profile_names", fake_list)
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion._has_profile", lambda *_args: True
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion.RobotMotionProfileEditor.apply",
            lambda _product, _motion, settings: applied.append(settings),
        )
        configure_robot_motion(motion, robot, lin=True, tool_number=1, base_number=1)
        assert types == [LINEAR_MOVE]
        assert applied[0].tool_profile == "TOOL1"
        assert applied[0].object_frame_profile == "BASE1"
        assert applied[0].motion_profile == "2m/s"

    def test_ptp_sets_tool_and_base_without_lin_type(self, monkeypatch: Any) -> None:
        types: list[int] = []
        applied: list[Any] = []
        motion = SimpleNamespace(set_motion_type=lambda n: types.append(n))
        controller = object()
        robot = SimpleNamespace(
            product=SimpleNamespace(
                try_get_technological_object=lambda _name: controller
            )
        )

        def fake_list(_controller: Any, method: str) -> list[str]:
            return {
                "GetToolProfiles": ["TOOL1"],
                "GetObjFrameProfiles": ["BASE1"],
                "GetMotionProfiles": ["100%", "2m/s"],
            }[method]

        monkeypatch.setattr("pyv5robotlib.robot.motion._list_profile_names", fake_list)
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion._has_profile", lambda *_args: True
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.motion.RobotMotionProfileEditor.apply",
            lambda _product, _motion, settings: applied.append(settings),
        )
        configure_robot_motion(motion, robot, lin=False, tool_number=1, base_number=1)
        assert types == []
        assert applied[0].tool_profile == "TOOL1"
        assert applied[0].object_frame_profile == "BASE1"
        assert applied[0].motion_profile == "100%"


class TestPickProfiles:
    def test_prefers_named_tool_and_base(self) -> None:
        assert tool_profile_candidates(1)[0] == "Tool[1]"
        assert base_profile_candidates(1)[0] == "Base[1]"
        assert (
            pick_numbered_profile(["Default", "TOOL1"], 1, tool_profile_candidates(1))
            == "TOOL1"
        )
        assert (
            pick_numbered_profile(["BASE1"], 1, base_profile_candidates(1)) == "BASE1"
        )

    def test_falls_back_to_numbered_index(self) -> None:
        assert tool_profile_candidates(1)[0] == "Tool[1]"
        assert base_profile_candidates(1)[0] == "Base[1]"
        assert pick_numbered_profile(
            ["Gun", "Gun2"], 1, tool_profile_candidates(1)
        ) == ("Tool[1]")
        assert pick_numbered_profile(["Default"], 1, tool_profile_candidates(1)) == (
            "Tool[1]"
        )

    def test_ms_profile_prefers_2ms_then_any_ms(self) -> None:
        assert pick_ms_motion_profile(["100%", "2m/s"]) == "2m/s"
        assert pick_ms_motion_profile(["100%", "0.25m/s"]) == "0.25m/s"
        assert pick_ms_motion_profile(["100%"]) == DEFAULT_LIN_MOTION_PROFILE


class TestEnsureGenericAction:
    def test_reuses_existing(self, monkeypatch: Any) -> None:
        existing = SimpleNamespace(name="GlueInit")
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action.find_named_action",
            lambda *_args: existing,
        )
        planned = PlannedAction(
            name="GlueInit",
            action_type="Delay",
            proc="K410",
            olp_info="OLPAction",
        )
        assert (
            ensure_generic_action(SimpleNamespace(name="OP"), planned, None) is existing
        )

    def test_creates_when_missing(self, monkeypatch: Any) -> None:
        created = SimpleNamespace(name="")
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action.find_named_action", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._generic_action_factory",
            lambda _op: object(),
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._create_generic_action",
            lambda *_args: created,
        )
        planned = PlannedAction(
            name="GlueInit",
            action_type="Delay",
            proc="K410",
            olp_info="OLPAction",
            before_reference=True,
        )
        result = ensure_generic_action(SimpleNamespace(name="OP"), planned, "ref")
        assert result is created
        assert created.name == "GlueInit"

    def test_skips_operation_and_passes_none(self, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action.find_named_action", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._generic_action_factory",
            lambda _op: object(),
        )

        def fake_create(
            _factory: Any, _action_type: str, _before: bool, reference: Any
        ) -> SimpleNamespace:
            captured["reference"] = reference
            captured["before"] = _before
            return SimpleNamespace(name="")

        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._create_generic_action", fake_create
        )
        planned = PlannedAction(
            name="ArcSeam.ArcOn",
            action_type="Trace",
            proc="131",
            olp_info="OLPAction",
            before_reference=True,
        )
        operation = SimpleNamespace(name="ArcOn", children_activities=[])
        ensure_generic_action(operation, planned, operation)
        assert captured["reference"] is None
        assert captured["before"] is False

    def test_keeps_robot_motion_reference(self, monkeypatch: Any) -> None:
        motion = SimpleNamespace(name="RobotMotion")
        children = [motion]
        operation = SimpleNamespace(
            name="LIN_MB_CL_Process",
            children_activities=children,
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action.find_named_action", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._generic_action_factory",
            lambda _op: object(),
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._create_generic_action",
            lambda *_args: SimpleNamespace(name=""),
        )
        planned = PlannedAction(
            name="MB_Clinching.LIN_MB_CL_Process",
            action_type="DoubleMoveMechanism",
            proc="C110",
            olp_info="OLPMoveAction",
        )
        ensure_generic_action(operation, planned, motion)
        assert motion in children

    def test_empty_operation_passes_none_reference(self, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action.find_named_action", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._generic_action_factory",
            lambda _op: object(),
        )

        def fake_create(
            _factory: Any, _action_type: str, _before: bool, reference: Any
        ) -> SimpleNamespace:
            captured["reference"] = reference
            captured["before"] = _before
            return SimpleNamespace(name="")

        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._create_generic_action", fake_create
        )
        planned = PlannedAction(
            name="ArcSeam.ArcSwitch",
            action_type="Delay",
            proc="131",
            olp_info="OLPAction",
        )
        ensure_generic_action(SimpleNamespace(name="OP"), planned, None)
        assert captured["reference"] is None
        assert captured["before"] is False


class TestCreateGenericActionReference:
    def test_none_stays_none(self) -> None:
        assert create_generic_action_reference(None) is None

    def test_variant_nothing_becomes_none(self) -> None:
        nothing = SimpleNamespace(vt=9, value=None)
        assert create_generic_action_reference(nothing) is None

    def test_unwraps_dispatch_from_wrapper(self) -> None:
        com = SimpleNamespace(_oleobj_="dispatch")
        wrapped = SimpleNamespace(com_object=com)
        assert create_generic_action_reference(wrapped) is com

    def test_keeps_raw_dispatch(self) -> None:
        com = SimpleNamespace(_oleobj_="dispatch")
        assert create_generic_action_reference(com) is com


class TestChildReferenceForAction:
    def test_prefers_provided_child(self) -> None:
        operation = SimpleNamespace(name="ArcOn")
        motion = SimpleNamespace(name="RobotMotion")
        assert child_reference_for_action(operation, motion) is motion

    def test_uses_start_over_delay_activity(self) -> None:
        start = SimpleNamespace(name="Start.2", Type="Start")
        dummy = SimpleNamespace(name="DelayActivity.1", Type="DelayActivity")
        operation = SimpleNamespace(name="ArcOn", children_activities=[dummy, start])
        assert child_reference_for_action(operation, None) is start

    def test_uses_existing_child(self) -> None:
        child = SimpleNamespace(name="Existing")
        operation = SimpleNamespace(name="ArcOn", children_activities=[child])
        assert child_reference_for_action(operation, None) is child

    def test_does_not_create_delay_activity_when_empty(self) -> None:
        created: list[str] = []
        operation = SimpleNamespace(
            name="ArcOn",
            children_activities=[],
            create_child=lambda kind: created.append(kind),
        )
        assert child_reference_for_action(operation, None) is None
        assert created == []

    def test_skips_operation_and_delay_when_passed_as_preferred(self) -> None:
        start = SimpleNamespace(name="Start", Type="Start")
        dummy = SimpleNamespace(name="DelayActivity", Type="DelayActivity")
        operation = SimpleNamespace(
            name="ArcOn",
            children_activities=[dummy, start],
        )
        assert child_reference_for_action(operation, operation) is start

    def test_reads_one_based_children_collection(self) -> None:
        child = SimpleNamespace(name="Start.2", Type="Start")

        class Children:
            def __init__(self) -> None:
                self.count = 1

            def item(self, index: int) -> Any:
                if index != 1:
                    raise IndexError(index)
                return child

        operation = SimpleNamespace(name="ArcOn", children_activities=Children())
        assert child_reference_for_action(operation, None) is child


class TestApplyErrorPaths:
    def test_task_failure_is_recorded(self, monkeypatch: Any) -> None:
        robot = FakeRobot()
        robot.ensure_robot_task = lambda _name: (_ for _ in ()).throw(  # type: ignore[method-assign]
            RuntimeError("no factory")
        )
        plan = (
            PlannedTask(
                name="C110",
                proc="C110",
                display_name=None,
                source_path=None,
                operations=(),
            ),
        )
        result = V5ActionCatalogWriter(robot).apply(plan)  # type: ignore[arg-type]
        assert result.ok is False
        assert "C110" in result.errors[0]

    def test_motion_operation_requires_a_tag(self, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "mbolp.actions.apply.create_named_operation",
            lambda *_args: SimpleNamespace(name="OP"),
        )
        monkeypatch.setattr("mbolp.actions.apply.set_via_mode", lambda *_args: None)
        robot = FakeRobot()
        writer = V5ActionCatalogWriter(robot)  # type: ignore[arg-type]
        planned = PlannedOperation(
            name="Key_PTP_SPOT",
            needs_robot_motion=True,
            action=PlannedAction(
                name="Key_PTP_SPOT",
                action_type="DoubleMoveMechanism",
                proc="212",
                olp_info="OLPMoveAction",
            ),
        )
        with pytest.raises(RuntimeError, match="needs a tag"):
            writer._apply_operation(FakeTask("T"), planned, None)

    def test_create_string_falls_back_to_com(self) -> None:
        created: list[tuple[str, str]] = []

        class Params:
            com_object = SimpleNamespace(
                CreateString=lambda name, value: created.append((name, value))
            )

        set_string_parameter(Params(), "PROC", "C110")
        assert created == [("PROC", "C110")]

    def test_quiet_refresh_without_helper(self) -> None:
        from mbolp.actions.apply import _quiet_refresh

        robot = SimpleNamespace(product=SimpleNamespace())
        with _quiet_refresh(robot):  # type: ignore[arg-type]
            pass

    def test_list_operations_wraps_com_items(self, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "pyv5robotlib.robot.task.call_out_safe_array",
            lambda *_args: [object(), None],
        )
        wrapped = SimpleNamespace(name="OP")
        monkeypatch.setattr(
            "pyv5robotlib.robot.task.ComOperation", lambda _com: wrapped
        )
        task = SimpleNamespace(com_task=object())
        assert list_operations(task) == [wrapped]  # type: ignore[arg-type]

    def test_create_named_operation_reports_failure(self, monkeypatch: Any) -> None:
        monkeypatch.setattr("pyv5robotlib.robot.task.list_operations", lambda _task: [])
        monkeypatch.setattr(
            "pyv5robotlib.robot.task.call_out_dispatch", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.task._try_create_child_operation_on", lambda _task: None
        )
        task = SimpleNamespace(name="T", com_task=object())
        with pytest.raises(RuntimeError, match="could not create operation"):
            create_named_operation(task, "Init")  # type: ignore[arg-type]

    def test_ensure_generic_action_reports_failure(self, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action.find_named_action", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._generic_action_factory",
            lambda _op: object(),
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.generic_action._create_generic_action",
            lambda *_args: (_ for _ in ()).throw(RuntimeError("no library")),
        )
        planned = PlannedAction(
            name="GlueInit",
            action_type="Delay",
            proc="K410",
            olp_info="OLPAction",
        )
        with pytest.raises(RuntimeError, match="could not create generic action"):
            ensure_generic_action(SimpleNamespace(name="OP"), planned, "ref")
