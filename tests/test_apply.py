from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest

from pyertcactions.apply import (
    DEFAULT_TAG,
    DEFAULT_TAG_GROUP,
    ApplyResult,
    V5ActionCatalogWriter,
    create_named_operation,
    ensure_generic_action,
    ensure_robot_motion,
    first_or_create_tag,
    set_action_attributes,
    set_string_parameter,
)
from pyertcactions.plan import PlannedAction, PlannedOperation, PlannedTask


class FakeTag:
    def __init__(self, name: str) -> None:
        self.name = name
        self.com_tag = self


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


class FakeRobot:
    def __init__(self, groups: list[FakeGroup] | None = None) -> None:
        self.name = "010RB_100"
        self._groups = list(groups or [])
        self.tasks: dict[str, FakeTask] = {}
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

    def test_creates_placeholder_when_robot_has_no_tags(self) -> None:
        robot = FakeRobot()
        tag = first_or_create_tag(robot)  # type: ignore[arg-type]
        assert tag.name == DEFAULT_TAG
        assert robot._groups[0].name == DEFAULT_TAG_GROUP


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


class TestWriter:
    def test_robot_is_required(self) -> None:
        with pytest.raises(TypeError, match="robot must not be None"):
            V5ActionCatalogWriter(None)  # type: ignore[arg-type]

    def test_creates_task_operation_motion_and_action(self, monkeypatch: Any) -> None:
        robot = FakeRobot([FakeGroup("G", [FakeTag("T1")])])
        created: list[tuple[str, str]] = []

        def fake_create_named_operation(task: FakeTask, name: str) -> SimpleNamespace:
            task.operations.append(name)
            created.append(("operation", name))
            return SimpleNamespace(name=name)

        def fake_ensure_robot_motion(operation: Any, tag: Any) -> SimpleNamespace:
            created.append(("motion", tag.name))
            return SimpleNamespace(name="RobotMotion", tag=tag)

        def fake_ensure_generic_action(
            operation: Any, planned: PlannedAction, reference: Any
        ) -> SimpleNamespace:
            created.append(
                ("action", planned.name, planned.action_type, reference.name)
            )
            return SimpleNamespace(name=planned.name, parameters=FakeParameters())

        monkeypatch.setattr(
            "pyertcactions.apply.create_named_operation", fake_create_named_operation
        )
        monkeypatch.setattr(
            "pyertcactions.apply.ensure_robot_motion", fake_ensure_robot_motion
        )
        monkeypatch.setattr(
            "pyertcactions.apply.ensure_generic_action", fake_ensure_generic_action
        )
        monkeypatch.setattr("pyertcactions.apply._set_via_mode", lambda *_: None)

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

        result = V5ActionCatalogWriter(robot).apply(plan)  # type: ignore[arg-type]
        assert result.ok
        assert result.tasks == 1
        assert result.operations == 2
        assert result.actions == 2
        assert result.motions == 1
        assert "C110" in robot.tasks
        assert created[0] == ("operation", "LIN_MB_CL_Process")
        assert created[1] == ("motion", "T1")
        assert created[2][0] == "action"
        assert created[2][1] == "MB_Clinching.LIN_MB_CL_Process"
        assert created[3] == ("operation", "Init")
        assert created[4][0] == "action"
        assert created[4][3] == "Init"

    def test_records_operation_errors_and_continues(self, monkeypatch: Any) -> None:
        robot = FakeRobot()
        monkeypatch.setattr(
            "pyertcactions.apply.create_named_operation",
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


class TestCreateNamedOperation:
    def test_reuses_existing(self, monkeypatch: Any) -> None:
        existing = SimpleNamespace(name="Init")
        monkeypatch.setattr(
            "pyertcactions.apply._list_operations", lambda _task: [existing]
        )
        task = SimpleNamespace(name="T", com_task=object())
        assert create_named_operation(task, "Init") is existing  # type: ignore[arg-type]

    def test_creates_when_missing(self, monkeypatch: Any) -> None:
        created_com = object()
        monkeypatch.setattr("pyertcactions.apply._list_operations", lambda _task: [])
        monkeypatch.setattr(
            "pyertcactions.apply.call_out_dispatch", lambda *_args: created_com
        )
        wrapped = SimpleNamespace(name="")
        monkeypatch.setattr("pyertcactions.apply.ComOperation", lambda _com: wrapped)
        task = SimpleNamespace(name="T", com_task=SimpleNamespace())
        result = create_named_operation(task, "Init")  # type: ignore[arg-type]
        assert result is wrapped
        assert wrapped.name == "Init"


class TestEnsureRobotMotion:
    def test_targets_tag(self, monkeypatch: Any) -> None:
        motion_com = object()
        monkeypatch.setattr(
            "pyertcactions.apply.call_out_dispatch", lambda *_args: motion_com
        )
        wrapped = SimpleNamespace(name="RobotMotion")
        monkeypatch.setattr("pyertcactions.apply.ComRobotMotion", lambda _com: wrapped)
        assigned: list[Any] = []
        monkeypatch.setattr(
            "pyertcactions.apply._set_tag_target",
            lambda motion, tag: assigned.append((motion, tag)),
        )
        tag = SimpleNamespace(name="T1", com_tag=object())
        result = ensure_robot_motion(SimpleNamespace(name="OP"), tag)  # type: ignore[arg-type]
        assert result is wrapped
        assert assigned == [(wrapped, tag)]


class TestEnsureGenericAction:
    def test_reuses_existing(self, monkeypatch: Any) -> None:
        existing = SimpleNamespace(name="GlueInit")
        monkeypatch.setattr(
            "pyertcactions.apply._find_named_action", lambda *_args: existing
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
            "pyertcactions.apply._find_named_action", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyertcactions.apply._generic_action_factory", lambda _op: object()
        )
        monkeypatch.setattr(
            "pyertcactions.apply._create_generic_action",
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
            "pyertcactions.apply.create_named_operation",
            lambda *_args: SimpleNamespace(name="OP"),
        )
        monkeypatch.setattr("pyertcactions.apply._set_via_mode", lambda *_args: None)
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
        from pyertcactions.apply import _quiet_refresh

        robot = SimpleNamespace(product=SimpleNamespace())
        with _quiet_refresh(robot):  # type: ignore[arg-type]
            pass

    def test_list_operations_wraps_com_items(self, monkeypatch: Any) -> None:
        from pyertcactions.apply import _list_operations

        monkeypatch.setattr(
            "pyertcactions.apply.call_out_safe_array",
            lambda *_args: [object(), None],
        )
        wrapped = SimpleNamespace(name="OP")
        monkeypatch.setattr("pyertcactions.apply.ComOperation", lambda _com: wrapped)
        task = SimpleNamespace(com_task=object())
        assert _list_operations(task) == [wrapped]  # type: ignore[arg-type]

    def test_create_named_operation_reports_failure(self, monkeypatch: Any) -> None:
        monkeypatch.setattr("pyertcactions.apply._list_operations", lambda _task: [])
        monkeypatch.setattr(
            "pyertcactions.apply.call_out_dispatch", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyertcactions.apply._try_create_child_operation", lambda _task: None
        )
        task = SimpleNamespace(name="T", com_task=object())
        with pytest.raises(RuntimeError, match="could not create operation"):
            create_named_operation(task, "Init")  # type: ignore[arg-type]

    def test_ensure_generic_action_reports_failure(self, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "pyertcactions.apply._find_named_action", lambda *_args: None
        )
        monkeypatch.setattr(
            "pyertcactions.apply._generic_action_factory", lambda _op: object()
        )
        monkeypatch.setattr(
            "pyertcactions.apply._create_generic_action",
            lambda *_args: (_ for _ in ()).throw(RuntimeError("no library")),
        )
        planned = PlannedAction(
            name="GlueInit",
            action_type="Delay",
            proc="K410",
            olp_info="OLPAction",
        )
        with pytest.raises(RuntimeError, match="could not create generic action"):
            ensure_generic_action(SimpleNamespace(name="OP"), planned, None)
