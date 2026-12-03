"""Shipment and append-only tracking-event row factories."""

from __future__ import annotations

from typing import Any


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
