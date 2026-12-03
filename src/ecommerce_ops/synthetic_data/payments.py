"""Payment and refund row factories."""

from __future__ import annotations

from typing import Any


def new_payment(
    payment_id: int,
    order_id: int,
    amount_gross: str,
    created_at: str,
    method: str,
) -> dict[str, Any]:
    return {
        "payment_id": payment_id,
        "order_id": order_id,
        "payment_method": method,
        "amount_gross": amount_gross,
        "payment_status": "pending",
        "provider_reference": f"PAY-{payment_id:012d}",
        "created_at": created_at,
        "processed_at": None,
        "updated_at": None,
    }


def new_refund(
    refund_id: int,
    payment_id: int,
    return_id: int | None,
    amount_gross: str,
    requested_at: str,
) -> dict[str, Any]:
    return {
        "refund_id": refund_id,
        "payment_id": payment_id,
        "return_id": return_id,
        "amount_gross": amount_gross,
        "refund_status": "pending",
        "reason": "customer_return" if return_id is not None else "other",
        "requested_at": requested_at,
        "processed_at": None,
        "updated_at": None,
    }
