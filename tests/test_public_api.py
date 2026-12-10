import pyertcactions
from pyertcactions import (
    ACTION_VERSION,
    ExistingTaskAction,
    PlannedAction,
    V5ActionCatalogWriter,
    __version__,
    tech_xmls_from_directory,
    actions_for_technology_xmls,
)


def test_package_exports() -> None:
    assert pyertcactions.__version__ == __version__
    assert ACTION_VERSION == "1.0"
    assert "actions_for_technology_xmls" in pyertcactions.__all__
    assert "tech_xmls_from_directory" in pyertcactions.__all__
    assert callable(tech_xmls_from_directory)
    assert callable(actions_for_technology_xmls)
    assert V5ActionCatalogWriter is not None
    assert PlannedAction is not None
    assert ExistingTaskAction.KEEP == "keep"
    assert "ExistingTaskAction" in pyertcactions.__all__


def test_version_is_exported_as_name() -> None:
    assert "__version__" in pyertcactions.__all__
    assert isinstance(__version__, str)
    assert __version__
