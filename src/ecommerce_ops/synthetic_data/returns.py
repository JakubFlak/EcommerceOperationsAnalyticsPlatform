"""Return request and return-item row factories."""

from __future__ import annotations

from typing import Any


RETURN_TRANSITIONS = {
    "requested": {"approved", "rejected", "cancelled"},
    "approved": {"received", "cancelled"},
    "received": {"inspected"},
    "inspected": {"completed"},
    "rejected": set(),
    "completed": set(),
    "cancelled": set(),
}


def new_return(
    return_id: int, order_id: int, requested_at: str, reason: str
) -> dict[str, Any]:
    return {
        "return_id": return_id,
        "order_id": order_id,
        "return_status": "requested",
        "return_reason": reason,
        "requested_at": requested_at,
        "received_at": None,
        "completed_at": None,
        "created_at": requested_at,
        "updated_at": None,
    }


def new_return_item(
    return_item_id: int,
    return_id: int,
    order_item_id: int,
    quantity: int,
    condition: str,
    created_at: str,
) -> dict[str, Any]:
    if quantity <= 0:
        raise ValueError("Return item quantity must be positive")
    return {
        "return_item_id": return_item_id,
        "return_id": return_id,
        "order_item_id": order_item_id,
        "quantity": quantity,
        "item_condition": condition,
        "restockable": False,
        "inspection_status": "pending",
        "created_at": created_at,
        "updated_at": None,
    }


def transition(row: dict[str, Any], status: str, changed_at: str) -> None:
    current_status = row["return_status"]
    if status not in RETURN_TRANSITIONS.get(current_status, set()):
        raise ValueError(f"Invalid return transition {current_status!r} -> {status!r}")
    row["return_status"] = status
    row["updated_at"] = changed_at
    if status == "received":
        row["received_at"] = changed_at
    if status == "completed":
        row["completed_at"] = changed_at
