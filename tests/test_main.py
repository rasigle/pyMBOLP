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
            "pyertcactions.__main__.run_catalog",
            lambda folder, recursive=True: SimpleNamespace(errors=[]),
        )
        assert main(["--folder", str(tmp_path)]) == 0

    def test_missing_folder_is_error(self, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "pyertcactions.__main__.run_catalog",
            lambda folder, recursive=True: (_ for _ in ()).throw(
                FileNotFoundError("missing")
            ),
        )
        assert main(["--folder", "nope"]) == 1

    def test_apply_errors_return_two(self, tmp_path: Path, monkeypatch: Any) -> None:
        monkeypatch.setattr(
            "pyertcactions.__main__.run_catalog",
            lambda folder, recursive=True: SimpleNamespace(errors=["boom"]),
        )
        assert main(["--folder", str(tmp_path)]) == 2
