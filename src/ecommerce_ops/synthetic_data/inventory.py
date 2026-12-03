"""Inventory movements and all-or-nothing reservation operations."""

from __future__ import annotations

from typing import Any


def movement(
    movement_id: int,
    warehouse_id: int,
    product_id: int,
    movement_type: str,
    quantity_change: int,
    reference_type: str | None,
    reference_id: int | None,
    occurred_at: str,
    created_at: str,
) -> dict[str, Any]:
    if quantity_change == 0:
        raise ValueError("Inventory movement quantity_change cannot be zero")
    if movement_type == "outbound" and quantity_change >= 0:
        raise ValueError("Outbound inventory movements must reduce stock")
    if movement_type in {"inbound", "opening"} and quantity_change <= 0:
        raise ValueError("Inbound and opening movements must increase stock")
    return {
        "movement_id": movement_id,
        "warehouse_id": warehouse_id,
        "product_id": product_id,
        "movement_type": movement_type,
        "quantity_change": quantity_change,
        "reference_type": reference_type,
        "reference_id": reference_id,
        "occurred_at": occurred_at,
        "created_at": created_at,
    }


def can_reserve(
    items: list[dict[str, Any]],
    warehouse_id: int,
    on_hand: dict[str, int],
    active_reserved: dict[str, int],
) -> bool:
    required: dict[str, int] = {}
    for item in items:
        if item["quantity"] <= 0:
            raise ValueError("Reservation quantities must be positive")
        key = f"{warehouse_id}:{item['product_id']}"
        required[key] = required.get(key, 0) + item["quantity"]
    return all(
        on_hand.get(key, 0) - active_reserved.get(key, 0) >= quantity
        for key, quantity in required.items()
    )


def reserve(
    reservation_ids: list[int],
    order_id: int,
    warehouse_id: int,
    items: list[dict[str, Any]],
    created_at: str,
) -> list[dict[str, Any]]:
    if len(reservation_ids) != len(items):
        raise ValueError("Reservation IDs must match order line count")
    if any(item["quantity"] <= 0 for item in items):
        raise ValueError("Reservation quantities must be positive")
    return [
        {
            "reservation_id": reservation_id,
            "order_id": order_id,
            "warehouse_id": warehouse_id,
            "product_id": item["product_id"],
            "quantity": item["quantity"],
            "reservation_status": "active",
            "created_at": created_at,
            "updated_at": None,
            "released_at": None,
        }
        for reservation_id, item in zip(reservation_ids, items, strict=True)
    ]


def update_reservations(
    rows: list[dict[str, Any]], status: str, changed_at: str
) -> list[dict[str, Any]]:
    if status not in {"released", "fulfilled", "cancelled"}:
        raise ValueError(f"Unsupported reservation final status: {status}")
    for row in rows:
        if row["reservation_status"] != "active":
            raise ValueError("Reservation may only be finalized once")
        row["reservation_status"] = status
        row["updated_at"] = changed_at
        row["released_at"] = changed_at
    return rows
