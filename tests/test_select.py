from types import SimpleNamespace
from typing import Any

import pytest
from pyv5robotlib.robot.search import _product_name, _selection_count

from mbolp.actions.select import robot_from_product, select_robot


class TestRobotFromProduct:
    def test_returns_robot_when_product_is_robot(self, monkeypatch: Any) -> None:
        product = SimpleNamespace(name="010RB_100")
        monkeypatch.setattr(
            "pyv5robotlib.robot.search.is_robot", lambda item: item is product
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.search.Robot",
            lambda item: SimpleNamespace(wrapped=item),
        )
        robot = robot_from_product(product)
        assert robot is not None
        assert robot.wrapped is product

    def test_walks_up_to_parent_robot(self, monkeypatch: Any) -> None:
        parent = SimpleNamespace(name="010RB_100", parent=None)
        child = SimpleNamespace(name="Link.1", parent=parent)
        monkeypatch.setattr(
            "pyv5robotlib.robot.search.is_robot", lambda item: item is parent
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.search.Robot",
            lambda item: SimpleNamespace(wrapped=item),
        )
        robot = robot_from_product(child)
        assert robot is not None
        assert robot.wrapped is parent

    def test_returns_none_when_no_robot_in_chain(self, monkeypatch: Any) -> None:
        monkeypatch.setattr("pyv5robotlib.robot.search.is_robot", lambda _item: False)
        product = SimpleNamespace(name="Fixture", parent=None)
        assert robot_from_product(product) is None


class TestSelectRobot:
    def test_missing_document_raises(self) -> None:
        session = SimpleNamespace(
            application=SimpleNamespace(try_active_document=lambda: None)
        )
        with pytest.raises(RuntimeError, match="No active DELMIA document"):
            select_robot(session)  # type: ignore[arg-type]

    def test_cancel_returns_none(self, monkeypatch: Any) -> None:
        selection = SimpleNamespace(
            select_element2=lambda *_args: "Cancel",
            count2=0,
        )
        document = SimpleNamespace(selection=selection)
        session = SimpleNamespace(
            application=SimpleNamespace(try_active_document=lambda: document)
        )
        assert select_robot(session) is None  # type: ignore[arg-type]

    def test_wraps_selected_product(self, monkeypatch: Any) -> None:
        product = SimpleNamespace(name="010RB_100", com_object="COM")
        item = SimpleNamespace(value=product)
        selection = SimpleNamespace(
            select_element2=lambda *_args: "Normal",
            count2=1,
            item2=lambda _index: item,
        )
        document = SimpleNamespace(selection=selection)
        session = SimpleNamespace(
            application=SimpleNamespace(try_active_document=lambda: document)
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.search.Product",
            lambda com: SimpleNamespace(name="010RB_100", com=com),
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.search.robot_from_product",
            lambda _product: SimpleNamespace(name="010RB_100"),
        )
        robot = select_robot(session)  # type: ignore[arg-type]
        assert robot is not None
        assert robot.name == "010RB_100"

    def test_session_is_required(self) -> None:
        with pytest.raises(TypeError, match="session must not be None"):
            select_robot(None)  # type: ignore[arg-type]

    def test_empty_selection_returns_none(self) -> None:
        selection = SimpleNamespace(
            select_element2=lambda *_args: "Normal",
            count2=0,
        )
        document = SimpleNamespace(selection=selection)
        session = SimpleNamespace(
            application=SimpleNamespace(try_active_document=lambda: document)
        )
        assert select_robot(session) is None  # type: ignore[arg-type]

    def test_non_robot_raises(self, monkeypatch: Any) -> None:
        product = SimpleNamespace(name="Fixture", com_object="COM")
        item = SimpleNamespace(value=product)
        selection = SimpleNamespace(
            select_element2=lambda *_args: "Normal",
            count2=1,
            item2=lambda _index: item,
        )
        document = SimpleNamespace(selection=selection)
        session = SimpleNamespace(
            application=SimpleNamespace(try_active_document=lambda: document)
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.search.Product",
            lambda com: SimpleNamespace(name="Fixture", com=com),
        )
        monkeypatch.setattr(
            "pyv5robotlib.robot.search.robot_from_product", lambda _p: None
        )
        with pytest.raises(RuntimeError, match="is not a robot"):
            select_robot(session)  # type: ignore[arg-type]


class TestSelectionHelpers:
    def test_count_from_int_and_callable(self) -> None:
        assert _selection_count(SimpleNamespace(count2=3)) == 3
        assert _selection_count(SimpleNamespace(count=lambda: 2)) == 2
        assert _selection_count(SimpleNamespace()) == 0

    def test_product_name_handles_errors(self) -> None:
        assert _product_name(SimpleNamespace(name="R1")) == "R1"

        class Broken:
            @property
            def name(self) -> str:
                raise AttributeError("gone")

        assert _product_name(Broken()) == ""
