"""Shipment and append-only tracking-event row factories."""

from __future__ import annotations

from typing import Any


SHIPMENT_TRANSITIONS = {
    "created": {"label_created", "cancelled"},
    "label_created": {"in_transit", "cancelled"},
    "in_transit": {"out_for_delivery", "delivery_failed", "returned_to_sender"},
    "out_for_delivery": {"delivered", "delivery_failed"},
    "delivery_failed": {"out_for_delivery", "returned_to_sender"},
    "delivered": set(),
    "returned_to_sender": set(),
    "cancelled": set(),
}


def apply_shipment_transition(
    shipment: dict[str, Any],
    next_status: str,
    changed_at: str,
) -> None:
    previous = shipment["shipment_status"]
    if next_status not in SHIPMENT_TRANSITIONS[previous]:
        raise ValueError(f"Invalid shipment transition {previous!r} -> {next_status!r}")
    if next_status == "in_transit" and shipment["shipped_at"] is None:
        raise ValueError("in_transit requires a dispatch timestamp")
    shipment["shipment_status"] = next_status
    shipment["updated_at"] = changed_at


def new_shipment(
    shipment_id: int,
    order_id: int,
    warehouse_id: int,
    carrier: str,
    tracking_number: str,
    promised_delivery_at: str,
    created_at: str,
) -> dict[str, Any]:
    return {
        "shipment_id": shipment_id,
        "order_id": order_id,
        "warehouse_id": warehouse_id,
        "carrier": carrier,
        "tracking_number": tracking_number,
        "shipment_status": "created",
        "promised_delivery_at": promised_delivery_at,
        "shipped_at": None,
        "delivered_at": None,
        "created_at": created_at,
        "updated_at": None,
    }


def new_shipment_event(
    event_id: int,
    shipment_id: int,
    event_type: str,
    location: str | None,
    occurred_at: str,
    created_at: str,
) -> dict[str, Any]:
    return {
        "shipment_event_id": event_id,
        "shipment_id": shipment_id,
        "event_type": event_type,
        "event_description": None,
        "event_location": location,
        "occurred_at": occurred_at,
        "created_at": created_at,
    }
