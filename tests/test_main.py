from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pyertcactions.__main__ import main


class TestMain:
    def test_requires_folder(self) -> None:
        with pytest.raises(SystemExit) as exc:
            main([])
        assert exc.value.code != 0

    def test_success(self, tmp_path: Path, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "pyertcactions.__main__.actions_for_technology_xmls",
            lambda folder, **_kwargs: SimpleNamespace(errors=[]),
        )
        assert main(["--folder", str(tmp_path)]) == 0

    def test_missing_folder_is_error(self, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "pyertcactions.__main__.actions_for_technology_xmls",
            lambda folder, **_kwargs: (_ for _ in ()).throw(
                FileNotFoundError("missing")
            ),
        )
        assert main(["--folder", "nope"]) == 1

    def test_apply_errors_return_two(self, tmp_path: Path, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "pyertcactions.__main__.actions_for_technology_xmls",
            lambda folder, **_kwargs: SimpleNamespace(errors=["boom"]),
        )
        assert main(["--folder", str(tmp_path)]) == 2

    def test_existing_task_is_forwarded(self, tmp_path: Path, monkeypatch: Any) -> None:
        captured: dict[str, Any] = {}

        def fake_run(folder: Path, **kwargs: Any) -> SimpleNamespace:
            captured["folder"] = folder
            captured["kwargs"] = kwargs
            return SimpleNamespace(errors=[])

        monkeypatch.setattr(
            "pyertcactions.__main__.actions_for_technology_xmls", fake_run
        )
        assert (
            main(
                [
                    "--folder",
                    str(tmp_path),
                    "--existing-task",
                    "delete-task",
                ]
            )
            == 0
        )
        assert captured["kwargs"]["existing_task"] == "delete-task"
        assert captured["kwargs"]["recursive"] is True

    def test_invalid_existing_task_is_error(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit) as exc:
            main(["--folder", str(tmp_path), "--existing-task", "wipe"])
        assert exc.value.code != 0
