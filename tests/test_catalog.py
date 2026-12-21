from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mbolp.actions.catalog import (
    actions_for_planned_tasks,
    actions_for_technology_xmls,
    create_actions,
    download_planned_tasks,
    load_technology_files,
)
from mbolp.actions.plan import PlannedAction, PlannedOperation, PlannedTask

GLUE_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<Root>
	<TagGroupTechnolegies>
		<TagGroupTechnology Name="K410">MB_Gluing-1K</TagGroupTechnology>
	</TagGroupTechnolegies>
	<ActionConfiguration>
		<Action PROC="K410">
			<ActionCommand Name="MB_GluingStatements.GlueInit" ActionType="Delay" OLPInfo="OLPAction" InlineForm="GlueInit"/>
		</Action>
	</ActionConfiguration>
</Root>
"""


class TestLoadPlan:
    def test_loads_folder(self, tmp_path: Path) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        tasks = load_technology_files(tmp_path)
        assert len(tasks) == 1
        assert tasks[0].proc == "K410"
        assert tasks[0].operations[0].action.action_version == "1.0"

    def test_missing_folder_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_technology_files(tmp_path / "missing")


class TestWriteAndRun:
    def test_write_catalog_delegates_to_writer(self, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        class FakeWriter:
            def __init__(self, robot: Any, **kwargs: Any) -> None:
                captured["robot"] = robot
                captured["session"] = kwargs.get("session")
                captured["existing_task"] = kwargs.get("existing_task")
                captured["complete_program"] = kwargs.get("complete_program")

            def apply(self, tasks: Any) -> SimpleNamespace:
                captured["tasks"] = tasks
                return SimpleNamespace(
                    tasks=1, operations=1, actions=1, motions=0, errors=[]
                )

        monkeypatch.setattr("mbolp.actions.catalog.V5ActionCatalogWriter", FakeWriter)
        robot = SimpleNamespace(name="R1")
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
        result = create_actions(robot, plan)  # type: ignore[arg-type]
        assert captured["robot"] is robot
        assert captured["tasks"] is plan
        assert captured["session"] is None
        assert captured["existing_task"].value == "keep"
        assert captured["complete_program"] is False
        assert result.tasks == 1

    def test_write_catalog_forwards_existing_task(self, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        class FakeWriter:
            def __init__(self, robot: Any, **kwargs: Any) -> None:
                captured["robot"] = robot
                captured["existing_task"] = kwargs.get("existing_task")

            def apply(self, tasks: Any) -> SimpleNamespace:
                captured["tasks"] = tasks
                return SimpleNamespace(
                    tasks=1, operations=0, actions=0, motions=0, errors=[]
                )

        monkeypatch.setattr("mbolp.actions.catalog.V5ActionCatalogWriter", FakeWriter)
        create_actions(
            SimpleNamespace(name="R1"),
            (),
            existing_task="delete-task",
        )  # type: ignore[arg-type]
        assert captured["existing_task"] == "delete-task"

    def test_write_catalog_logs_errors(self, monkeypatch: Any) -> None:
        class FakeWriter:
            def __init__(self, _robot: Any, **_kwargs: Any) -> None:
                pass

            def apply(self, _tasks: Any) -> SimpleNamespace:
                return SimpleNamespace(
                    tasks=1,
                    operations=0,
                    actions=0,
                    motions=0,
                    errors=["Operation 'GlueInit' on task 'K410': boom"],
                )

        monkeypatch.setattr("mbolp.actions.catalog.V5ActionCatalogWriter", FakeWriter)
        result = create_actions(SimpleNamespace(name="R1"), ())  # type: ignore[arg-type]
        assert result.errors

    def test_run_catalog_selects_robot(self, tmp_path: Path, monkeypatch: Any) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        robot = SimpleNamespace(name="R1")
        monkeypatch.setattr("mbolp.actions.catalog.try_attach", lambda: object())
        monkeypatch.setattr(
            "mbolp.actions.catalog.select_robot", lambda _session: robot
        )
        monkeypatch.setattr(
            "mbolp.actions.catalog.create_actions",
            lambda _robot, tasks, **_kwargs: SimpleNamespace(
                tasks=len(tasks), operations=1, actions=1, motions=0, errors=[]
            ),
        )
        result = actions_for_technology_xmls(tmp_path)
        assert result.tasks == 1

    def test_run_catalog_forwards_existing_task(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        captured: dict[str, Any] = {}
        monkeypatch.setattr("mbolp.actions.catalog.try_attach", lambda: object())
        monkeypatch.setattr(
            "mbolp.actions.catalog.select_robot",
            lambda _session: SimpleNamespace(name="R1"),
        )

        def fake_write(_robot: Any, tasks: Any, **kwargs: Any) -> SimpleNamespace:
            captured["existing_task"] = kwargs.get("existing_task")
            return SimpleNamespace(
                tasks=len(tasks), operations=1, actions=1, motions=0, errors=[]
            )

        monkeypatch.setattr("mbolp.actions.catalog.create_actions", fake_write)
        actions_for_technology_xmls(tmp_path, existing_task="clear-operations")
        assert captured["existing_task"] == "clear-operations"

    def test_process_catalog_writes_a_complete_program(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        captured: dict[str, Any] = {}
        monkeypatch.setattr("mbolp.actions.catalog.try_attach", lambda: object())
        monkeypatch.setattr(
            "mbolp.actions.catalog.select_robot",
            lambda _session: SimpleNamespace(name="R1"),
        )

        def fake_write(_robot: Any, tasks: Any, **kwargs: Any) -> SimpleNamespace:
            captured["complete_program"] = kwargs.get("complete_program")
            return SimpleNamespace(
                tasks=len(tasks), operations=1, actions=1, motions=0, errors=[]
            )

        monkeypatch.setattr("mbolp.actions.catalog.create_actions", fake_write)
        actions_for_technology_xmls(tmp_path)
        assert captured["complete_program"] is True

    def test_run_catalog_requires_v5(self, tmp_path: Path, monkeypatch: Any) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        monkeypatch.setattr("mbolp.actions.catalog.try_attach", lambda: None)
        with pytest.raises(RuntimeError, match="Start DELMIA"):
            actions_for_technology_xmls(tmp_path)

    def test_run_catalog_requires_selection(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        monkeypatch.setattr("mbolp.actions.catalog.try_attach", lambda: object())
        monkeypatch.setattr("mbolp.actions.catalog.select_robot", lambda _session: None)
        with pytest.raises(RuntimeError, match="No robot selected"):
            actions_for_technology_xmls(tmp_path)

    def test_run_catalog_empty_folder(self, tmp_path: Path) -> None:
        with pytest.raises(RuntimeError, match="No ERTC technology files"):
            actions_for_technology_xmls(tmp_path)

    def test_planned_tasks_empty_raises(self) -> None:
        with pytest.raises(RuntimeError, match="No planned V5 tasks"):
            actions_for_planned_tasks(())

    def test_planned_tasks_writes(self, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}
        robot = SimpleNamespace(name="R1")
        monkeypatch.setattr("mbolp.actions.catalog.try_attach", lambda: object())
        monkeypatch.setattr(
            "mbolp.actions.catalog.select_robot", lambda _session: robot
        )

        def fake_write(_robot: Any, tasks: Any, **kwargs: Any) -> SimpleNamespace:
            captured["tasks"] = tasks
            captured["existing_task"] = kwargs.get("existing_task")
            return SimpleNamespace(
                tasks=len(tasks), operations=1, actions=1, motions=0, errors=[]
            )

        monkeypatch.setattr("mbolp.actions.catalog.create_actions", fake_write)
        plan = (
            PlannedTask(
                name="MB_ToolChange",
                proc="MB_ToolChange",
                display_name="Demo",
                source_path=None,
                operations=(),
            ),
        )
        result = actions_for_planned_tasks(plan, existing_task="delete-task")
        assert captured["tasks"] is plan
        assert captured["existing_task"] == "delete-task"
        assert result.tasks == 1


class FakeDownloadRobot:
    def __init__(self, names: tuple[str, ...]) -> None:
        self.name = "R1"
        self._names = set(names)
        self.downloaded: list[tuple[str, Path]] = []

    def try_get_task(self, name: str) -> SimpleNamespace | None:
        if name not in self._names:
            return None
        return SimpleNamespace(name=name)

    def download_task_as_xml(self, task: Any, path: Path, **_kwargs: Any) -> None:
        xml = Path(path)
        xml.parent.mkdir(parents=True, exist_ok=True)
        xml.write_text(f"<task>{task.name}</task>", encoding="utf-8")
        self.downloaded.append((task.name, xml))


class TestDownloadPlannedTasks:
    def test_writes_one_folder_per_task(self, tmp_path: Path, monkeypatch: Any) -> None:
        robot = FakeDownloadRobot(("Spotweld_SWP", "Gluing1K_KLB"))
        monkeypatch.setattr("mbolp.actions.catalog.try_attach", lambda: object())
        monkeypatch.setattr(
            "mbolp.actions.catalog.select_robot", lambda _session: robot
        )
        tasks = (
            PlannedTask(
                name="Spotweld_SWP",
                proc="212",
                display_name="Spotweld",
                source_path=None,
                operations=(),
            ),
            PlannedTask(
                name="Gluing1K_KLB",
                proc="K410",
                display_name="Gluing1K",
                source_path=None,
                operations=(),
            ),
        )
        result = download_planned_tasks(tasks, tmp_path / "out")
        assert result.ok
        assert result.tasks == ("Spotweld_SWP", "Gluing1K_KLB")
        first = tmp_path / "out" / "Spotweld_SWP" / "Spotweld_SWP.xml"
        second = tmp_path / "out" / "Gluing1K_KLB" / "Gluing1K_KLB.xml"
        assert result.files == (first, second)
        assert first.read_text(encoding="utf-8") == "<task>Spotweld_SWP</task>"
        assert second.is_file()

    def test_missing_task_is_error(self, tmp_path: Path, monkeypatch: Any) -> None:
        robot = FakeDownloadRobot(())
        monkeypatch.setattr("mbolp.actions.catalog.try_attach", lambda: object())
        monkeypatch.setattr(
            "mbolp.actions.catalog.select_robot", lambda _session: robot
        )
        tasks = (
            PlannedTask(
                name="Spotweld_SWP",
                proc="212",
                display_name="Spotweld",
                source_path=None,
                operations=(),
            ),
        )
        result = download_planned_tasks(tasks, tmp_path / "out")
        assert result.ok is False
        assert "Spotweld_SWP" in result.errors[0]
        assert result.files == ()
