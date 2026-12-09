from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pyertcactions.catalog import load_plan, run_catalog, write_catalog
from pyertcactions.plan import PlannedAction, PlannedOperation, PlannedTask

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
        tasks = load_plan(tmp_path)
        assert len(tasks) == 1
        assert tasks[0].proc == "K410"
        assert tasks[0].operations[0].action.action_version == "1.0"

    def test_missing_folder_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_plan(tmp_path / "missing")


class TestWriteAndRun:
    def test_write_catalog_delegates_to_writer(self, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        class FakeWriter:
            def __init__(self, robot: Any) -> None:
                captured["robot"] = robot

            def apply(self, tasks: Any) -> SimpleNamespace:
                captured["tasks"] = tasks
                return SimpleNamespace(
                    tasks=1, operations=1, actions=1, motions=0, errors=[]
                )

        monkeypatch.setattr("pyertcactions.catalog.V5ActionCatalogWriter", FakeWriter)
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
        result = write_catalog(robot, plan)  # type: ignore[arg-type]
        assert captured["robot"] is robot
        assert captured["tasks"] is plan
        assert result.tasks == 1

    def test_write_catalog_logs_errors(self, monkeypatch: Any) -> None:
        class FakeWriter:
            def __init__(self, _robot: Any) -> None:
                pass

            def apply(self, _tasks: Any) -> SimpleNamespace:
                return SimpleNamespace(
                    tasks=1,
                    operations=0,
                    actions=0,
                    motions=0,
                    errors=["Operation 'GlueInit' on task 'K410': boom"],
                )

        monkeypatch.setattr("pyertcactions.catalog.V5ActionCatalogWriter", FakeWriter)
        result = write_catalog(SimpleNamespace(name="R1"), ())  # type: ignore[arg-type]
        assert result.errors

    def test_run_catalog_selects_robot(self, tmp_path: Path, monkeypatch: Any) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        robot = SimpleNamespace(name="R1")
        monkeypatch.setattr("pyertcactions.catalog.try_attach", lambda: object())
        monkeypatch.setattr(
            "pyertcactions.catalog.select_robot", lambda _session: robot
        )
        monkeypatch.setattr(
            "pyertcactions.catalog.write_catalog",
            lambda _robot, tasks: SimpleNamespace(
                tasks=len(tasks), operations=1, actions=1, motions=0, errors=[]
            ),
        )
        result = run_catalog(tmp_path)
        assert result.tasks == 1

    def test_run_catalog_requires_v5(self, tmp_path: Path, monkeypatch: Any) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        monkeypatch.setattr("pyertcactions.catalog.try_attach", lambda: None)
        with pytest.raises(RuntimeError, match="Start DELMIA"):
            run_catalog(tmp_path)

    def test_run_catalog_requires_selection(
        self, tmp_path: Path, monkeypatch: Any
    ) -> None:
        (tmp_path / "Technology#K410.xml").write_text(GLUE_XML, encoding="utf-8")
        monkeypatch.setattr("pyertcactions.catalog.try_attach", lambda: object())
        monkeypatch.setattr("pyertcactions.catalog.select_robot", lambda _session: None)
        with pytest.raises(RuntimeError, match="No robot selected"):
            run_catalog(tmp_path)

    def test_run_catalog_empty_folder(self, tmp_path: Path) -> None:
        with pytest.raises(RuntimeError, match="No ERTC technology files"):
            run_catalog(tmp_path)
