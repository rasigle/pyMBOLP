from __future__ import annotations

import mbolp
from mbolp import (
    STEPS,
    __version__,
    assemble_source_folder,
    build,
    convert_usertech_to_ertc,
    download_process_actions,
    extract_usertech,
    run_steps,
)


def test_package_exports() -> None:
    assert mbolp.__version__ == __version__
    assert "extract_usertech" in mbolp.__all__
    assert "build" in mbolp.__all__
    assert callable(extract_usertech)
    assert callable(convert_usertech_to_ertc)
    assert callable(build)
    assert callable(run_steps)
    assert "extract" in STEPS
    assert "source" in STEPS
    assert "docs" in STEPS
    assert "assemble_source_folder" in mbolp.__all__
    assert callable(assemble_source_folder)
    assert "download_process_actions" in mbolp.__all__
    assert callable(download_process_actions)
    assert "v5-download-process" in STEPS
