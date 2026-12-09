import pyertcactions
from pyertcactions import (
    ACTION_VERSION,
    PlannedAction,
    V5ActionCatalogWriter,
    __version__,
    plan_from_directory,
    run_catalog,
)


def test_package_exports() -> None:
    assert pyertcactions.__version__ == __version__
    assert ACTION_VERSION == "1.0"
    assert "run_catalog" in pyertcactions.__all__
    assert "plan_from_directory" in pyertcactions.__all__
    assert callable(plan_from_directory)
    assert callable(run_catalog)
    assert V5ActionCatalogWriter is not None
    assert PlannedAction is not None


def test_version_is_exported_as_name() -> None:
    assert "__version__" in pyertcactions.__all__
    assert isinstance(__version__, str)
    assert __version__
