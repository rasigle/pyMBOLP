"""Interactive robot selection in a live DELMIA V5 session."""

from __future__ import annotations

import logging
from typing import Any

from pyv5.interfaces.product_structure.product import Product
from pyv5robotlib import Robot, V5Session, is_robot
from pywintypes import com_error

logger = logging.getLogger(__name__)

_PARENT_WALK_LIMIT = 8


def select_robot(session: V5Session) -> Robot | None:
    """Prompt in V5 for a product and return it as a ``Robot``.

    The user picks a product in the geometry or PPR tree. A selected child of
    a robot walks up to the product that exposes ``RobotTaskFactory``.
    Returns ``None`` when the user cancels or nothing usable is selected.
    """
    if session is None:
        raise TypeError("session must not be None")

    document = session.application.try_active_document()
    if document is None:
        raise RuntimeError("No active DELMIA document. Open a CATProcess first.")

    selection = document.selection
    status = selection.select_element2(
        ("Product",),
        "Select a robot.",
        True,
    )
    if status == "Cancel":
        logger.info("Robot selection cancelled.")
        return None

    count = _selection_count(selection)
    if count < 1:
        logger.info("No product selected.")
        return None

    product = _selected_product(selection)
    if product is None:
        logger.info("Selection was not a product.")
        return None

    robot = robot_from_product(product)
    if robot is None:
        raise RuntimeError(
            f"Selected product '{_product_name(product)}' is not a robot "
            "(no RobotTaskFactory on it or its parents)."
        )
    logger.info(f"Selected robot '{robot.name}'.")
    return robot


def robot_from_product(product: Any) -> Robot | None:
    """Return ``product`` or a parent that exposes ``RobotTaskFactory``."""
    current = product
    for _ in range(_PARENT_WALK_LIMIT):
        if current is None:
            return None
        try:
            if is_robot(current):
                return Robot(current)
        except (AttributeError, TypeError, com_error):
            pass
        current = _parent_product(current)
    return None


def _selection_count(selection: Any) -> int:
    for attr in ("count2", "count"):
        value = getattr(selection, attr, None)
        if isinstance(value, int):
            return value
        if callable(value):
            try:
                return int(value())
            except (TypeError, ValueError):
                continue
    return 0


def _selected_product(selection: Any) -> Product | None:
    item = None
    for getter in ("item2", "item"):
        method = getattr(selection, getter, None)
        if callable(method):
            try:
                item = method(1)
                break
            except (AttributeError, TypeError, com_error, IndexError):
                continue
    if item is None:
        return None
    value = getattr(item, "value", item)
    com = getattr(value, "com_object", value)
    try:
        return Product(com)
    except (AttributeError, TypeError, com_error):
        return None


def _parent_product(product: Any) -> Any | None:
    parent = getattr(product, "parent", None)
    if parent is None:
        return None
    com = getattr(parent, "com_object", parent)
    try:
        if is_robot(parent) or hasattr(parent, "get_technological_object"):
            return parent
    except (AttributeError, TypeError, com_error):
        pass
    try:
        return Product(com)
    except (AttributeError, TypeError, com_error):
        return None


def _product_name(product: Any) -> str:
    try:
        return product.name or ""
    except (AttributeError, com_error):
        return ""
