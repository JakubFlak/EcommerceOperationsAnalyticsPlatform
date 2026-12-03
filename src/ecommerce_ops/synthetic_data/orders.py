"""Order and item row creation plus approved order lifecycle transitions."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any


ORDER_TRANSITIONS = {
    "created": {"confirmed", "cancelled"},
    "confirmed": {"processing", "cancelled"},
    "processing": {"shipped", "cancelled"},
    "shipped": {"delivered"},
    "delivered": set(),
    "cancelled": set(),
}


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def line_gross(item: dict[str, Any]) -> Decimal:
    line_net = money(
        Decimal(item["quantity"]) * Decimal(item["unit_price_net"])
        - Decimal(item["discount_amount_net"])
    )
    vat = money(line_net * Decimal(item["vat_rate"]) / Decimal(100))
    return line_net + vat


def order_gross(items: list[dict[str, Any]], shipping_fee_net: str, shipping_vat_rate: str) -> Decimal:
    shipping_net = Decimal(shipping_fee_net)
    shipping_gross = shipping_net + money(
        shipping_net * Decimal(shipping_vat_rate) / Decimal(100)
    )
    return sum((line_gross(item) for item in items), Decimal("0.00")) + shipping_gross


def create_order_rows(
    *,
    order_id: int,
    customer_id: int | None,
    created_at: str,
    warehouse_id: int,
    product_choices: list[dict[str, Any]],
    item_ids: list[int],
    shipping_vat_rate: Decimal,
    rng: Any,
    fake: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    shipping_fee_net = Decimal(rng.randint(500, 2500)) / Decimal(100)
    order = {
        "order_id": order_id,
        "customer_id": customer_id,
        "created_at": created_at,
        "order_status": "created",
        "shipping_city": fake.city(),
        "shipping_postal_code": fake.postcode()[:10],
        "shipping_address": fake.street_address()[:255],
        "shipping_fee_net": f"{shipping_fee_net:.2f}",
        "shipping_vat_rate": f"{shipping_vat_rate:.2f}",
        "cancelled_at": None,
        "completed_at": None,
        "updated_at": created_at,
    }
    items: list[dict[str, Any]] = []
    for item_id, product in zip(item_ids, product_choices, strict=True):
        quantity = rng.randint(1, 3)
        price = Decimal(product["unit_price_net"])
        discount = money(price * quantity * Decimal(rng.choice([0, 0, 0, 5, 10])) / 100)
        items.append(
            {
                "order_item_id": item_id,
                "order_id": order_id,
                "product_id": product["product_id"],
                "quantity": quantity,
                "unit_price_net": product["unit_price_net"],
                "vat_rate": product["vat_rate"],
                "discount_amount_net": f"{discount:.2f}",
                "created_at": created_at,
                "updated_at": None,
            }
        )
    history = [
        {
            "order_status_history_id": None,
            "order_id": order_id,
            "order_status": "created",
            "changed_at": created_at,
        }
    ]
    return order, items, history


def apply_transition(
    order: dict[str, Any],
    next_status: str,
    changed_at: str,
    allocate: Any,
    has_successful_payment: bool,
) -> dict[str, Any]:
    previous = order["order_status"]
    if next_status not in ORDER_TRANSITIONS[previous]:
        raise ValueError(f"Invalid order transition {previous!r} -> {next_status!r}")
    if next_status == "processing" and not has_successful_payment:
        raise ValueError("An order cannot enter processing before a successful payment")
    order["order_status"] = next_status
    order["updated_at"] = changed_at
    if next_status == "delivered":
        order["completed_at"] = changed_at
    if next_status == "cancelled":
        order["cancelled_at"] = changed_at
    return {
        "order_status_history_id": allocate("order_status_history"),
        "order_id": order["order_id"],
        "order_status": next_status,
        "changed_at": changed_at,
    }
