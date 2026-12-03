"""Payment and refund row factories."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


REFUND_STATUSES = {"pending", "succeeded", "failed", "cancelled"}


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
    if Decimal(amount_gross) <= 0:
        raise ValueError("Refund amount must be positive")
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


def process_refund(
    row: dict[str, Any],
    status: str,
    changed_at: str,
    payment_amount: str,
    refunds: list[dict[str, Any]],
) -> None:
    if row["refund_status"] != "pending":
        raise ValueError(f"Refund {row['refund_id']} was processed more than once")
    if status not in REFUND_STATUSES.difference({"pending"}):
        raise ValueError(f"Unsupported final refund status: {status}")
    if status == "succeeded":
        already_refunded = sum(
            (
                Decimal(refund["amount_gross"])
                for refund in refunds
                if refund["payment_id"] == row["payment_id"]
                and refund["refund_status"] == "succeeded"
            ),
            Decimal("0.00"),
        )
        if already_refunded + Decimal(row["amount_gross"]) > Decimal(payment_amount):
            raise ValueError(
                f"Successful refunds exceed the refundable amount for payment "
                f"{row['payment_id']}"
            )
    row["refund_status"] = status
    row["processed_at"] = changed_at
    row["updated_at"] = changed_at
