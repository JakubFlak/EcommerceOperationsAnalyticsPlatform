from __future__ import annotations

import csv
import copy
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ecommerce_ops.synthetic_data.catalog import _select_products
from ecommerce_ops.synthetic_data.config import (
    ALLOWED_VAT_RATES,
    AnomalyConfig,
    PRODUCT_CATEGORIES,
    PRODUCT_SUBCATEGORIES,
    GeneratorConfig,
)
from ecommerce_ops.synthetic_data.anomalies import selected
from ecommerce_ops.synthetic_data.generator import (
    SyntheticDataGenerator,
    WARSAW,
    _return_items_gross,
)
from ecommerce_ops.synthetic_data.fulfillment import (
    SHIPMENT_TRANSITIONS,
    apply_shipment_transition,
)
from ecommerce_ops.synthetic_data.inventory import can_reserve, reserve, update_reservations
from ecommerce_ops.synthetic_data.orders import ORDER_TRANSITIONS, line_gross, order_gross
from ecommerce_ops.synthetic_data.output import ENTITY_COLUMNS, verify_batch
from ecommerce_ops.synthetic_data.payments import new_refund, process_refund
from ecommerce_ops.synthetic_data.returns import new_return, new_return_item, transition
from ecommerce_ops.synthetic_data.validation import (
    DatasetValidationError,
    load_dataset,
    validate_dataset,
)


def small_config(output_dir: Path, **overrides: object) -> GeneratorConfig:
    values: dict[str, object] = {
        "start_date": date(2026, 1, 1),
        "end_date": date(2026, 1, 5),
        "customer_count": 8,
        "product_count": 6,
        "warehouse_count": 2,
        "order_count": 6,
        "order_item_count": 12,
        "seed": 42,
        "product_subcategory_to_vat_rate": {
            subcategory: Decimal("23.00") for subcategory in PRODUCT_SUBCATEGORIES
        },
        "output_dir": output_dir,
    }
    values.update(overrides)
    return GeneratorConfig(**values)


def _batch_files(path: Path) -> dict[str, bytes]:
    return {
        str(file.relative_to(path)): file.read_bytes()
        for file in path.rglob("*")
        if file.is_file()
    }


def test_same_seed_generates_identical_batches_and_manifest(tmp_path: Path) -> None:
    left = tmp_path / "left"
    right = tmp_path / "right"
    config_left = small_config(left)
    config_right = small_config(right)

    SyntheticDataGenerator(config_left).run(date(2026, 1, 12))
    SyntheticDataGenerator(config_right).run(date(2026, 1, 12))

    assert _batch_files(left / "batches") == _batch_files(right / "batches")


def test_anomalies_are_disabled_by_default_and_require_valid_explicit_rates(
    tmp_path: Path,
) -> None:
    config = small_config(tmp_path / "default-anomalies")
    assert config.anomalies.enabled == set()
    assert config.anomalies.rates == {}
    SyntheticDataGenerator(config).run(date(2026, 1, 12))
    _, default_anomalies = load_dataset(config.output_dir)
    assert default_anomalies == []

    with pytest.raises(ValueError, match="explicit rate"):
        AnomalyConfig(enabled={"delayed_shipments"})
    with pytest.raises(ValueError, match="explicit rate"):
        AnomalyConfig(
            enabled={"delayed_shipments"},
            rates={"delayed_shipments": Decimal("0.5"), "partial_returns": Decimal("0.2")},
        )
    with pytest.raises(ValueError, match="Unknown anomaly"):
        AnomalyConfig(enabled={"new_category"}, rates={"new_category": Decimal("0.5")})
    for rate in ("0", "-0.1", "1.01", "NaN", "Infinity", "-Infinity"):
        with pytest.raises(ValueError, match="rate"):
            AnomalyConfig(
                enabled={"delayed_shipments"},
                rates={"delayed_shipments": Decimal(rate)},
            )


def test_anomaly_selection_is_stable_for_a_seed_and_key() -> None:
    anomaly_config = AnomalyConfig(
        enabled={"failed_payment_attempts"},
        rates={"failed_payment_attempts": Decimal("0.5")},
    )
    first = selected(anomaly_config, 42, "failed_payment_attempts", "order-17")
    assert selected(anomaly_config, 42, "failed_payment_attempts", "order-17") is first


def test_resume_matches_uninterrupted_generation(tmp_path: Path) -> None:
    resumed_dir = tmp_path / "resumed"
    uninterrupted_dir = tmp_path / "uninterrupted"
    config_resumed = small_config(resumed_dir)
    config_uninterrupted = small_config(uninterrupted_dir)

    SyntheticDataGenerator(config_resumed).run(date(2026, 1, 3))
    SyntheticDataGenerator(config_resumed).run(date(2026, 1, 12))
    SyntheticDataGenerator(config_uninterrupted).run(date(2026, 1, 12))

    assert _batch_files(resumed_dir / "batches") == _batch_files(
        uninterrupted_dir / "batches"
    )
    assert (resumed_dir / "state.json").read_bytes() == (
        uninterrupted_dir / "state.json"
    ).read_bytes()
    resumed_data, _ = load_dataset(resumed_dir)
    assert len(resumed_data["orders"]) == 14
    assert len(resumed_data["customers"]) == 19
    replenishments = [
        row
        for row in resumed_data["inventory_movements"]
        if row["reference_type"] == "scheduled_replenishment"
    ]
    replenishment_keys = {
        (row["warehouse_id"], row["product_id"], row["occurred_at"])
        for row in replenishments
    }
    assert len(replenishment_keys) == len(replenishments)
    assert {
        datetime.fromisoformat(row["occurred_at"].replace("Z", "+00:00"))
        .astimezone(WARSAW)
        .date()
        for row in replenishments
    } == {date(2026, 1, 1), date(2026, 1, 8)}


def test_return_generation_is_deterministic_and_resumable(tmp_path: Path) -> None:
    anomalies = {"enabled": ["partial_returns"], "rates": {"partial_returns": "1"}}
    resumed_dir = tmp_path / "returns-resumed"
    uninterrupted_dir = tmp_path / "returns-uninterrupted"
    resumed_config = small_config(
        resumed_dir,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        customer_count=3,
        order_count=3,
        order_item_count=6,
        incremental_orders_per_day=Decimal("0.5"),
        incremental_customers_per_day=Decimal("0"),
        anomalies=anomalies,
    )
    uninterrupted_config = small_config(
        uninterrupted_dir,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        customer_count=3,
        order_count=3,
        order_item_count=6,
        incremental_orders_per_day=Decimal("0.5"),
        incremental_customers_per_day=Decimal("0"),
        anomalies=anomalies,
    )

    SyntheticDataGenerator(resumed_config).run(date(2026, 1, 12))
    SyntheticDataGenerator(resumed_config).run(date(2026, 2, 5))
    SyntheticDataGenerator(uninterrupted_config).run(date(2026, 2, 5))

    assert _batch_files(resumed_dir / "batches") == _batch_files(
        uninterrupted_dir / "batches"
    )
    assert (resumed_dir / "state.json").read_bytes() == (
        uninterrupted_dir / "state.json"
    ).read_bytes()
    data, anomalies_emitted = load_dataset(resumed_dir)
    validate_dataset(data, anomalies_emitted)
    assert len(data["returns"]) >= 3
    order_items = {row["order_item_id"]: row for row in data["order_items"]}
    returns = {row["return_id"]: row for row in data["returns"]}
    payments = {row["payment_id"]: row for row in data["payments"]}
    returned_by_order: dict[int, int] = {}
    purchased_by_order: dict[int, int] = {}
    for order_item in data["order_items"]:
        purchased_by_order[order_item["order_id"]] = (
            purchased_by_order.get(order_item["order_id"], 0) + order_item["quantity"]
        )
    for return_item in data["return_items"]:
        order_item = order_items[return_item["order_item_id"]]
        assert returns[return_item["return_id"]]["order_id"] == order_item["order_id"]
        assert 0 < return_item["quantity"] <= order_item["quantity"]
        returned_by_order[order_item["order_id"]] = (
            returned_by_order.get(order_item["order_id"], 0) + return_item["quantity"]
        )
    assert all(
        returned_by_order[order_id] < purchased_by_order[order_id]
        for order_id in returned_by_order
    )
    return_items = {row["return_item_id"]: row for row in data["return_items"]}
    return_movements = [
        row
        for row in data["inventory_movements"]
        if row["reference_type"] == "return"
    ]
    movement_counts: dict[int, int] = {}
    for movement in return_movements:
        movement_counts[movement["reference_id"]] = (
            movement_counts.get(movement["reference_id"], 0) + 1
        )
    assert all(
        movement_counts.get(item["return_item_id"], 0)
        == int(item["restockable"] and item["inspection_status"] == "accepted")
        for item in return_items.values()
    )
    assert data["refunds"]
    assert all(
        refund["refund_status"] == "succeeded"
        and refund["return_id"] in returns
        and refund["payment_id"] in payments
        and Decimal(refund["amount_gross"])
        <= Decimal(payments[refund["payment_id"]]["amount_gross"])
        for refund in data["refunds"]
    )


def test_generated_refund_for_low_value_return_uses_returned_item_value(
    tmp_path: Path,
) -> None:
    generator = SyntheticDataGenerator(small_config(tmp_path / "low-value-return"))
    low_value_item = {
        "order_item_id": 10,
        "product_id": 1,
        "quantity": 1,
        "unit_price_net": "3.00",
        "vat_rate": "23.00",
        "discount_amount_net": "0.50",
    }
    expensive_item = {
        "order_item_id": 11,
        "product_id": 2,
        "quantity": 1,
        "unit_price_net": "1000.00",
        "vat_rate": "23.00",
        "discount_amount_net": "0.00",
    }
    order_items = [low_value_item, expensive_item]
    selection_rng = generator._rng("return", 1)
    selection_rng.choice(
        ["changed_mind", "wrong_product", "damaged", "not_as_described", "other"]
    )
    if selection_rng.choice(order_items) is not low_value_item:
        order_items.reverse()

    payment_amount = order_gross(order_items, "5.00", "23.00")
    generator.state["orders"]["1"] = {
        "items": order_items,
        "gross_total": f"{payment_amount:.2f}",
        "successful_payment_id": 1,
        "return_id": None,
    }
    generator.state["payments"]["1"] = {
        "payment_id": 1,
        "order_id": 1,
        "payment_status": "succeeded",
        "amount_gross": f"{payment_amount:.2f}",
    }
    at = datetime(2026, 1, 10, tzinfo=timezone.utc)

    generator._handle_return_requested(1, at)

    refund_event = next(event for event in generator.queue if event[2] == "refund_requested")
    returned_item = generator.state["orders"]["1"]["return_items"][0]
    assert returned_item["order_item_id"] == low_value_item["order_item_id"]
    assert Decimal(refund_event[3]["amount_gross"]) == Decimal("3.08")
    assert Decimal(refund_event[3]["amount_gross"]) < payment_amount


def test_return_refund_sums_multiple_item_gross_values_with_discount_and_vat() -> None:
    order_items = [
        {
            "order_item_id": 1,
            "quantity": 2,
            "unit_price_net": "3.00",
            "discount_amount_net": "1.00",
            "vat_rate": "23.00",
        },
        {
            "order_item_id": 2,
            "quantity": 1,
            "unit_price_net": "7.00",
            "discount_amount_net": "1.00",
            "vat_rate": "8.00",
        },
    ]
    return_items = [
        {"order_item_id": 1, "quantity": 1},
        {"order_item_id": 2, "quantity": 1},
    ]

    assert _return_items_gross(return_items, order_items) == Decimal("9.56")


def test_event_queue_uses_insertion_sequence_for_ties(tmp_path: Path) -> None:
    generator = SyntheticDataGenerator(small_config(tmp_path / "ties"))
    instant = datetime(2030, 1, 1, tzinfo=timezone.utc)
    for label in ("first", "second", "third"):
        generator._schedule(instant, "tie_test", {"label": label})

    tied = sorted(
        event for event in generator.queue if event[0] == int(instant.timestamp() * 1_000_000)
    )
    assert [event[3]["label"] for event in tied] == ["first", "second", "third"]


def test_reservations_are_all_or_nothing_and_retry_after_stock_arrives(
    tmp_path: Path,
) -> None:
    config = small_config(
        tmp_path / "stock",
        order_count=0,
        order_item_count=0,
        customer_count=0,
        product_count=2,
        warehouse_count=1,
        assortment_share=Decimal("1.0"),
        opening_stock_quantity=1,
        replenishment_share=Decimal("1.0"),
        replenishment_quantity=2,
    )
    generator = SyntheticDataGenerator(config)
    product_ids = list(map(int, generator.state["catalog"]["products"]))
    order_id = 1
    order = {
        "order_id": order_id,
        "order_status": "confirmed",
        "updated_at": "2026-01-01T00:00:00Z",
        "completed_at": None,
        "cancelled_at": None,
    }
    items = [
        {"order_item_id": 1, "order_id": order_id, "product_id": product_ids[0], "quantity": 2},
        {"order_item_id": 2, "order_id": order_id, "product_id": product_ids[1], "quantity": 1},
    ]
    generator.state["orders"][str(order_id)] = {
        "order": order,
        "items": items,
        "warehouse_id": 1,
        "gross_total": "10.00",
        "attempt_count": 0,
        "successful_payment_id": 1,
        "shipment_id": None,
        "return_id": None,
    }
    context = generator.state["orders"][str(order_id)]
    generator.state["on_hand"] = {
        f"1:{product_ids[0]}": 1,
        f"1:{product_ids[1]}": 10,
    }
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    context["successful_payment_id"] = None
    assert not generator._attempt_reservation(order_id, at)
    assert order["order_status"] == "confirmed"
    assert generator.state["waiting_orders"] == []

    context["successful_payment_id"] = 1
    assert not can_reserve(items, 1, generator.state["on_hand"], {})
    on_hand_before = dict(generator.state["on_hand"])
    assert not generator._attempt_reservation(order_id, at)
    assert order["order_status"] == "confirmed"
    assert generator.state["active_reservations"] == {}
    assert generator.state["waiting_orders"] == [order_id]
    assert generator.state["on_hand"] == on_hand_before

    generator._handle_replenishment(at)
    reservations = generator.state["active_reservations"][str(order_id)]
    assert len(reservations) == 2
    assert all(row["reservation_status"] == "active" for row in reservations)
    assert order["order_status"] == "processing"
    assert generator.state["waiting_orders"] == []
    assert generator.state["on_hand"] == {
        key: on_hand_before.get(key, 0)
        + sum(
            row["quantity_change"]
            for row in generator.current_records["inventory_movements"].values()
            if key == f"{row['warehouse_id']}:{row['product_id']}"
        )
        for key in generator.state["on_hand"]
    }
    assert generator.state["active_reserved"] == {
        f"1:{product_ids[0]}": 2,
        f"1:{product_ids[1]}": 1,
    }
    assert not can_reserve(
        items,
        1,
        generator.state["on_hand"],
        generator.state["active_reserved"],
    )
    assert any(
        row["movement_type"] == "inbound"
        and row["reference_type"] == "scheduled_replenishment"
        for row in generator.current_records["inventory_movements"].values()
    )


def test_shipment_transition_matrix_and_dispatch_timestamp(tmp_path: Path) -> None:
    assert SHIPMENT_TRANSITIONS["in_transit"] == {
        "out_for_delivery",
        "delivery_failed",
        "returned_to_sender",
    }


@pytest.mark.parametrize(
    ("previous", "next_status"),
    [
        ("created", "label_created"),
        ("created", "cancelled"),
        ("label_created", "in_transit"),
        ("label_created", "cancelled"),
        ("in_transit", "out_for_delivery"),
        ("in_transit", "delivery_failed"),
        ("in_transit", "returned_to_sender"),
        ("out_for_delivery", "delivered"),
        ("out_for_delivery", "delivery_failed"),
        ("delivery_failed", "out_for_delivery"),
        ("delivery_failed", "returned_to_sender"),
    ],
)
def test_documented_shipment_transitions(
    previous: str,
    next_status: str,
) -> None:
    shipment = {
        "shipment_status": previous,
        "shipped_at": (
            "2026-01-02T11:00:00Z"
            if previous in {
                "label_created",
                "in_transit",
                "out_for_delivery",
                "delivery_failed",
            }
            else None
        ),
        "updated_at": None,
    }
    apply_shipment_transition(
        shipment,
        next_status,
        "2026-01-02T12:00:00Z",
    )
    assert shipment["shipment_status"] == next_status
    assert shipment["updated_at"] == "2026-01-02T12:00:00Z"


@pytest.mark.parametrize(
    ("terminal_status", "next_status"),
    [
        ("delivered", "in_transit"),
        ("delivered", "cancelled"),
        ("returned_to_sender", "in_transit"),
        ("returned_to_sender", "delivered"),
        ("cancelled", "label_created"),
        ("cancelled", "in_transit"),
    ],
)
def test_terminal_shipment_statuses_reject_transitions(
    terminal_status: str,
    next_status: str,
) -> None:
    shipment = {
        "shipment_status": terminal_status,
        "shipped_at": "2026-01-02T11:00:00Z",
        "updated_at": None,
    }
    with pytest.raises(ValueError, match="Invalid shipment transition"):
        apply_shipment_transition(
            shipment,
            next_status,
            "2026-01-02T12:00:00Z",
        )


def test_actual_generator_rejects_cancellation_after_dispatch(tmp_path: Path) -> None:
    generator = SyntheticDataGenerator(
        small_config(tmp_path / "cancel-after-dispatch")
    )
    at = datetime(2026, 1, 2, 12, tzinfo=timezone.utc)
    shipment = {
        "shipment_id": 1,
        "order_id": 1,
        "warehouse_id": 1,
        "carrier": "InPost",
        "shipment_status": "in_transit",
        "shipped_at": "2026-01-02T11:00:00Z",
        "delivered_at": None,
        "created_at": "2026-01-02T09:00:00Z",
        "updated_at": "2026-01-02T11:00:00Z",
    }
    generator.state["orders"]["1"] = {
        "order": {
            "order_id": 1,
            "order_status": "shipped",
        },
        "items": [],
        "warehouse_id": 1,
        "successful_payment_id": 1,
        "shipment_id": 1,
        "shipment": shipment,
    }

    with pytest.raises(ValueError, match="cannot be cancelled after dispatch"):
        generator._handle_shipment_cancelled(1, at)

    assert shipment["shipment_status"] == "in_transit"


def test_dispatch_is_idempotent_for_reservation_stock_and_movement(tmp_path: Path) -> None:
    generator = SyntheticDataGenerator(
        small_config(tmp_path / "dispatch-idempotency")
    )
    at = datetime(2026, 1, 2, 12, tzinfo=timezone.utc)
    generator.state["orders"]["1"] = {
        "order": {
            "order_id": 1,
            "order_status": "processing",
            "updated_at": "2026-01-02T11:00:00Z",
            "cancelled_at": None,
            "completed_at": None,
        },
        "items": [
            {"order_item_id": 1, "order_id": 1, "product_id": 1, "quantity": 2}
        ],
        "warehouse_id": 1,
        "successful_payment_id": 1,
        "shipment_id": 1,
        "shipment": {
            "shipment_id": 1,
            "order_id": 1,
            "warehouse_id": 1,
            "carrier": "InPost",
            "shipment_status": "label_created",
            "promised_delivery_at": "2026-01-05T12:00:00Z",
            "shipped_at": None,
            "delivered_at": None,
            "created_at": "2026-01-02T09:00:00Z",
            "updated_at": "2026-01-02T11:00:00Z",
        },
        "reservations": [],
    }
    reservation = {
        "reservation_id": 1,
        "order_id": 1,
        "warehouse_id": 1,
        "product_id": 1,
        "quantity": 2,
        "reservation_status": "active",
        "created_at": "2026-01-02T10:00:00Z",
        "updated_at": None,
        "released_at": None,
    }
    generator.state["active_reservations"]["1"] = [reservation]
    generator.state["active_reserved"]["1:1"] = 2
    generator.state["on_hand"]["1:1"] = 10

    generator._handle_shipment_dispatched(1, at)

    assert reservation["reservation_status"] == "fulfilled"
    assert generator.state["active_reservations"] == {}
    assert generator.state["active_reserved"] == {}
    outbound_before = [
        row
        for row in generator.current_records["inventory_movements"].values()
        if row["movement_type"] == "outbound"
    ]
    assert len(outbound_before) == 1
    assert outbound_before[0]["quantity_change"] == -2
    on_hand_after_first_dispatch = generator.state["on_hand"]["1:1"]

    with pytest.raises(ValueError, match="was dispatched twice"):
        generator._handle_shipment_dispatched(1, at + timedelta(minutes=1))

    outbound_after = [
        row
        for row in generator.current_records["inventory_movements"].values()
        if row["movement_type"] == "outbound"
    ]
    assert len(outbound_after) == 1
    assert reservation["reservation_status"] == "fulfilled"
    assert generator.state["on_hand"]["1:1"] == on_hand_after_first_dispatch


@pytest.mark.parametrize(
    ("status", "handler_name"),
    [
        ("delivery_failed", "_handle_shipment_delivery_failed"),
        ("returned_to_sender", "_handle_shipment_returned"),
    ],
)
def test_shipment_exception_handlers_have_no_inventory_or_refund_side_effects(
    tmp_path: Path,
    status: str,
    handler_name: str,
) -> None:
    generator = SyntheticDataGenerator(
        small_config(tmp_path / f"exception-{status}")
    )
    at = datetime(2026, 1, 3, 12, tzinfo=timezone.utc)
    shipment = {
        "shipment_id": 1,
        "order_id": 1,
        "warehouse_id": 1,
        "carrier": "InPost",
        "shipment_status": "out_for_delivery" if status == "delivery_failed" else "delivery_failed",
        "promised_delivery_at": "2026-01-05T12:00:00Z",
        "shipped_at": "2026-01-02T12:00:00Z",
        "delivered_at": None,
        "created_at": "2026-01-02T09:00:00Z",
        "updated_at": "2026-01-02T12:00:00Z",
    }
    generator.state["orders"]["1"] = {
        "order": {
            "order_id": 1,
            "order_status": "shipped",
        },
        "items": [],
        "warehouse_id": 1,
        "successful_payment_id": 1,
        "shipment_id": 1,
        "shipment": shipment,
    }
    generator.state["payments"]["1"] = {
        "payment_id": 1,
        "order_id": 1,
        "payment_status": "succeeded",
    }
    generator.state["refunds"] = {}
    generator.current_records = {}

    getattr(generator, handler_name)(1, at)

    assert shipment["shipment_status"] == status
    events = generator.current_records["shipment_events"].values()
    event = max(
        events,
        key=lambda row: (row["occurred_at"], row["shipment_event_id"]),
    )
    assert event["shipment_id"] == shipment["shipment_id"]
    assert event["event_type"] == status
    assert "inventory_movements" not in generator.current_records
    assert generator.state["refunds"] == {}
    assert generator.state["payments"]["1"]["payment_status"] == "succeeded"


def test_generated_shipment_consistency_and_inventory_dispatch(tmp_path: Path) -> None:
    output_dir = tmp_path / "shipment-consistency"
    config = small_config(
        output_dir,
        order_count=8,
        order_item_count=16,
        opening_stock_quantity=100,
    )
    SyntheticDataGenerator(config).run(date(2026, 1, 12))
    data, anomalies = load_dataset(output_dir)
    validate_dataset(data, anomalies)

    successful_orders = {
        payment["order_id"]
        for payment in data["payments"]
        if payment["payment_status"] == "succeeded"
    }
    shipment_by_order: dict[int, list[dict[str, Any]]] = {}
    for shipment in data["shipments"]:
        shipment_by_order.setdefault(shipment["order_id"], []).append(shipment)

    assert all(len(rows) == 1 for rows in shipment_by_order.values())
    assert set(shipment_by_order).issubset(successful_orders)
    assert all(row["order_status"] in {"processing", "shipped", "delivered"} for row in data["orders"] if row["order_id"] in shipment_by_order)

    order_ids = {row["order_id"] for row in data["orders"]}
    warehouse_ids = {row["warehouse_id"] for row in data["warehouses"]}
    for shipment in data["shipments"]:
        assert shipment["order_id"] in order_ids
        assert shipment["warehouse_id"] in warehouse_ids
        assert shipment["promised_delivery_at"] is not None
        created = datetime.fromisoformat(shipment["created_at"].replace("Z", "+00:00"))
        promised = datetime.fromisoformat(
            shipment["promised_delivery_at"].replace("Z", "+00:00")
        )
        assert promised >= created
        if shipment["shipped_at"] is not None:
            shipped = datetime.fromisoformat(
                shipment["shipped_at"].replace("Z", "+00:00")
            )
            assert shipped >= created
        if shipment["delivered_at"] is not None:
            delivered = datetime.fromisoformat(
                shipment["delivered_at"].replace("Z", "+00:00")
            )
            assert delivered >= datetime.fromisoformat(
                shipment["shipped_at"].replace("Z", "+00:00")
            )

    events_by_shipment: dict[int, list[dict[str, Any]]] = {}
    for event in data["shipment_events"]:
        events_by_shipment.setdefault(event["shipment_id"], []).append(event)
    for shipment in data["shipments"]:
        events = events_by_shipment.get(shipment["shipment_id"], [])
        assert events
        latest = max(
            events,
            key=lambda row: (row["occurred_at"], row["shipment_event_id"]),
        )
        assert latest["event_type"] == shipment["shipment_status"]
        previous = "created"
        for event in sorted(events, key=lambda row: (row["occurred_at"], row["shipment_event_id"])):
            status = event["event_type"]
            assert status in SHIPMENT_TRANSITIONS[previous]
            previous = status

    outbound_by_order: dict[int, list[dict[str, Any]]] = {}
    for movement in data["inventory_movements"]:
        if movement["movement_type"] == "outbound":
            outbound_by_order.setdefault(movement["reference_id"], []).append(movement)
    for shipment in data["shipments"]:
        if shipment["shipped_at"] is not None:
            assert outbound_by_order.get(shipment["order_id"])
            assert all(
                movement["occurred_at"] == shipment["shipped_at"]
                for movement in outbound_by_order[shipment["order_id"]]
            )


def test_opening_movements_define_initial_physical_stock(tmp_path: Path) -> None:
    config = small_config(
        tmp_path / "opening-stock",
        order_count=0,
        order_item_count=0,
        customer_count=0,
        product_count=4,
        warehouse_count=2,
        assortment_share=Decimal("1.0"),
        opening_stock_quantity=7,
    )
    generator = SyntheticDataGenerator(config)

    generator._handle_opening_stock(datetime(2026, 1, 1, tzinfo=timezone.utc))

    movements = list(generator.current_records["inventory_movements"].values())
    expected_pairs = {
        (warehouse_id, product_id)
        for warehouse_id, assortment in (
            (int(key), values)
            for key, values in generator.state["catalog"]["assortments"].items()
        )
        for product_id in assortment
    }
    assert {
        (row["warehouse_id"], row["product_id"]) for row in movements
    } == expected_pairs
    assert all(
        row["movement_type"] == "inbound"
        and row["reference_type"] == "opening_stock"
        and row["quantity_change"] == config.opening_stock_quantity
        for row in movements
    )
    assert generator.state["on_hand"] == {
        f"{warehouse_id}:{product_id}": sum(
            row["quantity_change"]
            for row in movements
            if row["warehouse_id"] == warehouse_id
            and row["product_id"] == product_id
        )
        for warehouse_id, product_id in expected_pairs
    }


@pytest.mark.parametrize("quantity", [0, -1])
def test_reservations_reject_non_positive_quantities(quantity: int) -> None:
    items = [{"product_id": 1, "quantity": quantity}]

    with pytest.raises(ValueError, match="quantities must be positive"):
        can_reserve(items, 1, {"1:1": 10}, {})
    with pytest.raises(ValueError, match="quantities must be positive"):
        reserve([1], 1, 1, items, "2026-01-01T00:00:00Z")


@pytest.mark.parametrize("status", ["released", "fulfilled", "cancelled"])
def test_finalized_reservations_leave_active_status(status: str) -> None:
    rows = reserve(
        [1],
        1,
        1,
        [{"product_id": 1, "quantity": 2}],
        "2026-01-01T00:00:00Z",
    )

    update_reservations(rows, status, "2026-01-02T00:00:00Z")

    assert rows[0]["reservation_status"] == status
    assert rows[0]["updated_at"] == "2026-01-02T00:00:00Z"
    assert rows[0]["released_at"] == "2026-01-02T00:00:00Z"


@pytest.mark.parametrize(
    ("current_status", "next_status"),
    [
        ("requested", "received"),
        ("approved", "completed"),
        ("received", "cancelled"),
        ("inspected", "received"),
        ("rejected", "approved"),
        ("completed", "cancelled"),
        ("cancelled", "approved"),
        ("unknown", "requested"),
    ],
)
def test_return_transition_rejects_invalid_and_terminal_transitions(
    current_status: str, next_status: str
) -> None:
    row = new_return(1, 1, "2026-01-01T00:00:00Z", "other")
    row["return_status"] = current_status

    with pytest.raises(ValueError, match="Invalid return transition"):
        transition(row, next_status, "2026-01-02T00:00:00Z")


def test_return_receipt_inspection_restock_and_refund_are_independent(
    tmp_path: Path,
) -> None:
    generator = SyntheticDataGenerator(small_config(tmp_path / "return-independence"))
    requested_at = "2026-01-01T00:00:00Z"
    return_row = new_return(1, 1, requested_at, "other")
    transition(return_row, "approved", "2026-01-01T01:00:00Z")
    item = new_return_item(1, 1, 10, 2, "unopened", requested_at)
    generator.state["orders"]["1"] = {
        "order": {"order_id": 1, "order_status": "delivered"},
        "items": [{"order_item_id": 10, "product_id": 20}],
        "warehouse_id": 1,
        "successful_payment_id": 1,
        "return_id": 1,
        "return": return_row,
        "return_items": [item],
    }
    generator.state["payments"]["1"] = {
        "payment_id": 1,
        "order_id": 1,
        "amount_gross": "100.00",
        "payment_status": "succeeded",
    }
    generator.state["on_hand"]["1:20"] = 7
    generator.current_records = {}
    received_at = datetime(2026, 1, 2, tzinfo=timezone.utc)
    inspected_at = received_at + timedelta(days=1)

    generator._handle_return_received(1, received_at)
    assert generator.state["on_hand"]["1:20"] == 7
    assert "inventory_movements" not in generator.current_records

    generator._handle_return_inspected(1, inspected_at)
    assert generator.state["on_hand"]["1:20"] == 7
    assert "refunds" not in generator.current_records
    assert item["inspection_status"] == "accepted"
    assert item["restockable"] is True

    restock_payload = {"order_id": 1, "return_item_id": item["return_item_id"]}
    generator._handle_return_restock(restock_payload, inspected_at)
    generator._handle_return_restock(restock_payload, inspected_at)
    movements = generator.current_records["inventory_movements"].values()
    return_movements = [
        row for row in movements if row["reference_type"] == "return"
    ]
    assert len(return_movements) == 1
    assert return_movements[0]["movement_type"] == "inbound"
    assert return_movements[0]["quantity_change"] == 2
    assert generator.state["on_hand"]["1:20"] == 9
    assert generator.state["refunds"] == {}

    generator._handle_refund_requested(
        {
            "payment_id": 1,
            "return_id": 1,
            "amount_gross": "25.00",
        },
        inspected_at + timedelta(days=1),
    )
    refund_id = next(iter(generator.state["refunds"]))
    generator._handle_refund_processed(
        {"refund_id": int(refund_id), "status": "succeeded"},
        inspected_at + timedelta(days=1, hours=1),
    )
    assert generator.state["on_hand"]["1:20"] == 9
    assert len(
        [
            row
            for row in generator.current_records["inventory_movements"].values()
            if row["reference_type"] == "return"
        ]
    ) == 1

    nonrestockable_return = new_return(2, 2, requested_at, "other")
    transition(nonrestockable_return, "approved", "2026-01-01T01:00:00Z")
    nonrestockable_item = new_return_item(
        2, 2, 20, 1, "opened", requested_at
    )
    generator.state["orders"]["2"] = {
        "order": {"order_id": 2, "order_status": "delivered"},
        "items": [{"order_item_id": 20, "product_id": 21}],
        "warehouse_id": 1,
        "successful_payment_id": 1,
        "return_id": 2,
        "return": nonrestockable_return,
        "return_items": [nonrestockable_item],
    }
    generator.state["payments"]["2"] = {
        "payment_id": 2,
        "order_id": 2,
        "amount_gross": "100.00",
        "payment_status": "succeeded",
    }
    generator.state["on_hand"]["1:21"] = 5
    generator._handle_return_received(2, received_at)
    generator._handle_return_inspected(2, inspected_at)
    assert nonrestockable_item["inspection_status"] == "accepted"
    assert nonrestockable_item["restockable"] is False
    assert generator.state["on_hand"]["1:21"] == 5

    generator._handle_refund_requested(
        {
            "payment_id": 2,
            "return_id": 2,
            "amount_gross": "25.00",
        },
        inspected_at + timedelta(days=1),
    )
    second_refund_id = max(int(refund_id) for refund_id in generator.state["refunds"])
    generator._handle_refund_processed(
        {"refund_id": second_refund_id, "status": "succeeded"},
        inspected_at + timedelta(days=1, hours=1),
    )
    assert generator.state["on_hand"]["1:21"] == 5
    assert not any(
        row["reference_id"] == nonrestockable_item["return_item_id"]
        for row in generator.current_records["inventory_movements"].values()
    )


def test_refunds_count_only_successful_amounts_and_allow_null_return_links() -> None:
    failed = new_refund(1, 1, None, "100.00", "2026-01-02T00:00:00Z")
    refunds = [failed]
    process_refund(
        failed,
        "failed",
        "2026-01-02T01:00:00Z",
        "100.00",
        refunds,
    )
    first_partial = new_refund(2, 1, None, "60.00", "2026-01-03T00:00:00Z")
    refunds.append(first_partial)
    process_refund(
        first_partial,
        "succeeded",
        "2026-01-03T01:00:00Z",
        "100.00",
        refunds,
    )
    second_partial = new_refund(3, 1, None, "40.00", "2026-01-04T00:00:00Z")
    refunds.append(second_partial)
    process_refund(
        second_partial,
        "succeeded",
        "2026-01-04T01:00:00Z",
        "100.00",
        refunds,
    )
    excess = new_refund(4, 1, None, "0.01", "2026-01-05T00:00:00Z")
    refunds.append(excess)

    with pytest.raises(ValueError, match="Successful refunds exceed"):
        process_refund(
            excess,
            "succeeded",
            "2026-01-05T01:00:00Z",
            "100.00",
            refunds,
        )

    assert failed["refund_status"] == "failed"
    assert first_partial["refund_status"] == "succeeded"
    assert second_partial["refund_status"] == "succeeded"
    assert excess["refund_status"] == "pending"
    assert all(refund["return_id"] is None for refund in refunds)


def test_full_lifecycle_late_arrivals_returns_and_manifest_validation(
    tmp_path: Path,
) -> None:
    anomalies = {
        "enabled": [
            "failed_payment_attempts",
            "delayed_shipments",
            "late_arriving_updates",
            "duplicate_events",
            "partial_returns",
        ],
        "rates": {
            "failed_payment_attempts": "1",
            "delayed_shipments": "1",
            "late_arriving_updates": "1",
            "duplicate_events": "1",
            "partial_returns": "1",
        },
    }
    output_dir = tmp_path / "lifecycle"
    config = small_config(
        output_dir,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        customer_count=3,
        product_count=4,
        warehouse_count=1,
        order_count=3,
        order_item_count=6,
        incremental_orders_per_day=Decimal("0"),
        incremental_customers_per_day=Decimal("0"),
        anomalies=anomalies,
    )
    generator = SyntheticDataGenerator(config)
    generator.run(date(2026, 2, 5))

    data, anomaly_records = load_dataset(output_dir)
    validate_dataset(data, anomaly_records)
    history_by_order: dict[int, list[dict[str, Any]]] = {}
    for history in data["order_status_history"]:
        history_by_order.setdefault(history["order_id"], []).append(history)
    for order in data["orders"]:
        history = sorted(
            history_by_order[order["order_id"]],
            key=lambda row: row["changed_at"],
        )
        assert history[0]["order_status"] == "created"
        assert history[-1]["order_status"] == order["order_status"]
        assert all(row["changed_at"] >= order["created_at"] for row in history)
        assert all(
            row["order_status"] in ORDER_TRANSITIONS[previous["order_status"]]
            for previous, row in zip(history, history[1:])
        )
        assert order["updated_at"] == history[-1]["changed_at"]
        if order["completed_at"] is not None:
            assert order["completed_at"] == next(
                row["changed_at"]
                for row in history
                if row["order_status"] == "delivered"
            )
    assert len(data["orders"]) == 3
    assert len(data["order_items"]) == 6
    assert len(data["customers"]) == 3
    assert len(data["products"]) == 4
    assert len(data["warehouses"]) == 1
    assert all(
        any(
            payment["order_id"] == order["order_id"]
            and payment["payment_status"] == "succeeded"
            for payment in data["payments"]
        )
        for order in data["orders"]
    )
    assert all(order["order_status"] == "delivered" for order in data["orders"])
    assert any(item["category"] == "failed_payment_attempts" for item in anomaly_records)
    assert {
        "delayed_shipments",
        "late_arriving_updates",
        "duplicate_events",
        "partial_returns",
    }.issubset({item["category"] for item in anomaly_records})
    shipments_by_id = {row["shipment_id"]: row for row in data["shipments"]}
    assert all(
        datetime.fromisoformat(shipments_by_id[item["source_id"]]["delivered_at"].replace("Z", "+00:00"))
        > datetime.fromisoformat(shipments_by_id[item["source_id"]]["promised_delivery_at"].replace("Z", "+00:00"))
        for item in anomaly_records
        if item["category"] == "delayed_shipments"
    )
    events_by_id = {row["shipment_event_id"]: row for row in data["shipment_events"]}
    for item in anomaly_records:
        if item["category"] == "duplicate_events":
            duplicate = events_by_id[item["source_id"]]
            original = events_by_id[item["related_source_id"]]
            assert {
                key: value for key, value in duplicate.items() if key != "shipment_event_id"
            } == {
                key: value for key, value in original.items() if key != "shipment_event_id"
            }
        elif item["category"] == "late_arriving_updates":
            source = (
                events_by_id[item["source_id"]]
                if item["entity"] == "shipment_events"
                else next(
                    row
                    for row in data["inventory_movements"]
                    if row["movement_id"] == item["source_id"]
                )
            )
            assert source["created_at"] > source["occurred_at"]
    original_quantities = {}
    for item in data["order_items"]:
        original_quantities[item["order_id"]] = (
            original_quantities.get(item["order_id"], 0) + item["quantity"]
        )
    returned_quantities = {}
    for return_row in data["returns"]:
        returned_quantities[return_row["order_id"]] = sum(
            item["quantity"]
            for item in data["return_items"]
            if item["return_id"] == return_row["return_id"]
        )
    assert all(
        returned_quantities[order_id] < original_quantities[order_id]
        for order_id in returned_quantities
    )
    partial_return_ids = {
        item["source_id"]
        for item in anomaly_records
        if item["category"] == "partial_returns"
    }
    assert partial_return_ids == {row["return_id"] for row in data["returns"]}

    late_movements = [
        row
        for row in data["inventory_movements"]
        if row["created_at"] > row["occurred_at"]
    ]
    assert late_movements
    for movement in late_movements:
        emitted_day = datetime.fromisoformat(movement["created_at"].replace("Z", "+00:00"))
        occurred_day = datetime.fromisoformat(movement["occurred_at"].replace("Z", "+00:00"))
        assert emitted_day.astimezone(WARSAW).date() > occurred_day.astimezone(WARSAW).date()

    outbound = [row for row in data["inventory_movements"] if row["movement_type"] == "outbound"]
    assert outbound
    outbound_by_key = {
        (row["reference_id"], row["warehouse_id"], row["product_id"]): row
        for row in outbound
    }
    assert len(outbound_by_key) == len(outbound)
    expected_outbound: dict[tuple[int, int, int], int] = {}
    warehouse_by_order = {
        row["order_id"]: row["warehouse_id"] for row in data["shipments"]
    }
    for item in data["order_items"]:
        key = (
            item["order_id"],
            warehouse_by_order[item["order_id"]],
            item["product_id"],
        )
        expected_outbound[key] = expected_outbound.get(key, 0) + item["quantity"]
    assert set(outbound_by_key) == set(expected_outbound)
    for key, quantity in expected_outbound.items():
        movement = outbound_by_key[key]
        shipment = next(row for row in data["shipments"] if row["order_id"] == key[0])
        assert movement["quantity_change"] == -quantity
        assert movement["occurred_at"] == shipment["shipped_at"]
    return_movements = [
        row
        for row in data["inventory_movements"]
        if row["movement_type"] == "inbound" and row["reference_type"] == "return"
    ]
    return_items = {row["return_item_id"]: row for row in data["return_items"]}
    assert all(
        return_items[row["reference_id"]]["inspection_status"] == "accepted"
        and return_items[row["reference_id"]]["restockable"]
        and row["occurred_at"] >= return_items[row["reference_id"]]["updated_at"]
        for row in return_movements
    )

    first_batch = output_dir / "batches" / "2026-01-01"
    verify_batch(first_batch, generator.fingerprint)
    manifest = json.loads((first_batch / "manifest.json").read_text(encoding="utf-8"))
    assert {f"{entity}.csv" for entity in ENTITY_COLUMNS}.issubset(
        manifest["row_counts"]
    )
    for entity, columns in ENTITY_COLUMNS.items():
        file_path = first_batch / f"{entity}.csv"
        with file_path.open("r", newline="", encoding="utf-8") as stream:
            reader = csv.reader(stream)
            assert tuple(next(reader)) == columns
            assert sum(1 for _ in reader) == manifest["row_counts"][f"{entity}.csv"]

    reservation_ids = [row["reservation_id"] for row in data["inventory_reservations"]]
    assert len(reservation_ids) == len(set(reservation_ids))


def test_validation_rejects_broken_relationships(tmp_path: Path) -> None:
    output_dir = tmp_path / "invalid"
    config = small_config(output_dir, order_count=1, order_item_count=2)
    SyntheticDataGenerator(config).run(date(2026, 1, 10))
    data, anomalies = load_dataset(output_dir)
    data["order_items"][0]["product_id"] = 999_999

    with pytest.raises(DatasetValidationError, match="has no products parent"):
        validate_dataset(data, anomalies)


def test_return_validation_catches_cross_order_quantities_and_restock_errors(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "return-validation"
    config = small_config(
        output_dir,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
        customer_count=2,
        order_count=2,
        order_item_count=4,
        incremental_orders_per_day=Decimal("0"),
        incremental_customers_per_day=Decimal("0"),
        anomalies={"enabled": ["partial_returns"], "rates": {"partial_returns": "1"}},
    )
    SyntheticDataGenerator(config).run(date(2026, 2, 1))
    data, anomalies = load_dataset(output_dir)
    validate_dataset(data, anomalies)
    assert data["returns"] and data["return_items"]

    cross_order = copy.deepcopy(data)
    return_item = cross_order["return_items"][0]
    return_order = next(
        row["order_id"]
        for row in cross_order["returns"]
        if row["return_id"] == return_item["return_id"]
    )
    return_item["order_item_id"] = next(
        row["order_item_id"]
        for row in cross_order["order_items"]
        if row["order_id"] != return_order
    )
    with pytest.raises(DatasetValidationError, match="another order's item"):
        validate_dataset(cross_order, anomalies)

    invalid_return_refund = copy.deepcopy(data)
    successful_payment = next(
        row
        for row in invalid_return_refund["payments"]
        if row["payment_status"] == "succeeded"
    )
    invalid_return_refund["refunds"].append(
        {
            "refund_id": max(
                (row["refund_id"] for row in invalid_return_refund["refunds"]),
                default=0,
            )
            + 1,
            "payment_id": successful_payment["payment_id"],
            "return_id": 999_999,
            "amount_gross": "0.01",
            "refund_status": "pending",
            "reason": "customer_return",
            "requested_at": "2026-03-01T00:00:00Z",
            "processed_at": None,
            "updated_at": None,
        }
    )
    with pytest.raises(DatasetValidationError, match="has no returns parent"):
        validate_dataset(invalid_return_refund, anomalies)

    invalid_return_time = copy.deepcopy(data)
    invalid_return_time["returns"][0]["requested_at"] = "2026-03-01T00:00:00Z"
    with pytest.raises(DatasetValidationError, match="received before request"):
        validate_dataset(invalid_return_time, anomalies)

    excessive = copy.deepcopy(data)
    base_item = excessive["return_items"][0]
    source_item = next(
        row for row in excessive["order_items"]
        if row["order_item_id"] == base_item["order_item_id"]
    )
    original_return = next(
        row for row in excessive["returns"]
        if row["return_id"] == base_item["return_id"]
    )
    new_return_id = max(row["return_id"] for row in excessive["returns"]) + 1
    new_return_item_id = max(row["return_item_id"] for row in excessive["return_items"]) + 1
    excessive["returns"].append(
        {
            **original_return,
            "return_id": new_return_id,
            "return_status": "requested",
            "received_at": None,
            "completed_at": None,
            "updated_at": None,
        }
    )
    excessive["return_items"].append(
        {
            **base_item,
            "return_item_id": new_return_item_id,
            "return_id": new_return_id,
            "quantity": source_item["quantity"],
            "inspection_status": "pending",
            "restockable": False,
            "updated_at": None,
        }
    )
    with pytest.raises(DatasetValidationError, match="returned quantity exceeds"):
        validate_dataset(excessive, anomalies)

    invalid_restock = copy.deepcopy(data)
    eligible_item = invalid_restock["return_items"][0]
    eligible_item["inspection_status"] = "accepted"
    eligible_item["restockable"] = True
    order_item = next(
        row
        for row in invalid_restock["order_items"]
        if row["order_item_id"] == eligible_item["order_item_id"]
    )
    return_row = next(
        row
        for row in invalid_restock["returns"]
        if row["return_id"] == eligible_item["return_id"]
    )
    eligible_item["updated_at"] = return_row["updated_at"]
    warehouse_id = next(
        row["warehouse_id"]
        for row in invalid_restock["shipments"]
        if row["order_id"] == return_row["order_id"]
    )
    invalid_restock["inventory_movements"].append(
        {
            "movement_id": max(
                row["movement_id"] for row in invalid_restock["inventory_movements"]
            )
            + 1,
            "warehouse_id": warehouse_id,
            "product_id": order_item["product_id"],
            "movement_type": "inbound",
            "quantity_change": eligible_item["quantity"] + 1,
            "reference_type": "return",
            "reference_id": eligible_item["return_item_id"],
            "occurred_at": eligible_item["updated_at"],
            "created_at": eligible_item["updated_at"],
        }
    )
    with pytest.raises(DatasetValidationError, match="invalid inventory movement"):
        validate_dataset(invalid_restock, anomalies)


def _reservation_validation_fixture() -> tuple[
    dict[str, list[dict[str, Any]]], list[dict[str, Any]]
]:
    data: dict[str, list[dict[str, Any]]] = {
        entity: [] for entity in ENTITY_COLUMNS
    }
    data["products"] = [{"product_id": 1, "sku": "SKU-1"}]
    data["warehouses"] = [{"warehouse_id": 1}]
    data["orders"] = [
        {
            "order_id": 1,
            "customer_id": None,
            "created_at": "2026-01-01T00:00:00Z",
            "order_status": "confirmed",
            "cancelled_at": None,
            "completed_at": None,
            "updated_at": "2026-01-01T00:10:00Z",
        }
    ]
    data["order_items"] = [
        {
            "order_item_id": 1,
            "order_id": 1,
            "product_id": 1,
            "quantity": 5,
            "unit_price_net": "10.00",
            "vat_rate": "23.00",
            "discount_amount_net": "0.00",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": None,
        }
    ]
    data["order_status_history"] = [
        {
            "order_status_history_id": 1,
            "order_id": 1,
            "order_status": "created",
            "changed_at": "2026-01-01T00:00:00Z",
        },
        {
            "order_status_history_id": 2,
            "order_id": 1,
            "order_status": "confirmed",
            "changed_at": "2026-01-01T00:10:00Z",
        },
    ]
    data["inventory_reservations"] = [
        {
            "reservation_id": 1,
            "order_id": 1,
            "warehouse_id": 1,
            "product_id": 1,
            "quantity": 5,
            "reservation_status": "fulfilled",
            "created_at": "2026-01-01T00:20:00Z",
            "updated_at": "2026-01-01T00:40:00Z",
            "released_at": "2026-01-01T00:40:00Z",
        }
    ]
    data["inventory_movements"] = [
        {
            "movement_id": 1,
            "warehouse_id": 1,
            "product_id": 1,
            "movement_type": "outbound",
            "quantity_change": -5,
            "reference_type": "order",
            "reference_id": 1,
            "occurred_at": "2026-01-01T00:40:00Z",
            "created_at": "2026-01-01T00:40:00Z",
        },
        {
            "movement_id": 2,
            "warehouse_id": 1,
            "product_id": 1,
            "movement_type": "inbound",
            "quantity_change": 5,
            "reference_type": "scheduled_replenishment",
            "reference_id": None,
            "occurred_at": "2026-01-01T00:50:00Z",
            "created_at": "2026-01-01T00:50:00Z",
        },
    ]
    anomalies = [
        {
            "category": "reservation_inconsistencies",
            "entity": "inventory_reservations",
            "source_id": 1,
            "detail": "Reserved 5 units with a 5-unit shortfall",
        }
    ]
    return data, anomalies


def test_reservation_allowance_expires_after_replenishment() -> None:
    data, anomalies = _reservation_validation_fixture()
    validate_dataset(data, anomalies)

    data["inventory_movements"].append(
        {
            "movement_id": 3,
            "warehouse_id": 1,
            "product_id": 1,
            "movement_type": "outbound",
            "quantity_change": -1,
            "reference_type": None,
            "reference_id": None,
            "occurred_at": "2026-01-01T01:00:00Z",
            "created_at": "2026-01-01T01:00:00Z",
        }
    )
    with pytest.raises(DatasetValidationError, match="negative on-hand stock"):
        validate_dataset(data, anomalies)


@pytest.mark.parametrize("terminal_status", ["fulfilled", "released", "cancelled"])
def test_terminal_anomalous_reservation_does_not_exempt_active_reservations(
    terminal_status: str,
) -> None:
    data, anomalies = _reservation_validation_fixture()
    data["inventory_reservations"][0]["reservation_status"] = terminal_status
    data["orders"].append(
        {
            "order_id": 2,
            "customer_id": None,
            "created_at": "2026-01-01T01:00:00Z",
            "order_status": "confirmed",
            "cancelled_at": None,
            "completed_at": None,
            "updated_at": "2026-01-01T01:10:00Z",
        }
    )
    data["order_items"].append(
        {
            "order_item_id": 2,
            "order_id": 2,
            "product_id": 1,
            "quantity": 2,
            "unit_price_net": "10.00",
            "vat_rate": "23.00",
            "discount_amount_net": "0.00",
            "created_at": "2026-01-01T01:00:00Z",
            "updated_at": None,
        }
    )
    data["order_status_history"].extend(
        [
            {
                "order_status_history_id": 3,
                "order_id": 2,
                "order_status": "created",
                "changed_at": "2026-01-01T01:00:00Z",
            },
            {
                "order_status_history_id": 4,
                "order_id": 2,
                "order_status": "confirmed",
                "changed_at": "2026-01-01T01:10:00Z",
            },
        ]
    )
    data["inventory_reservations"].append(
        {
            "reservation_id": 2,
            "order_id": 2,
            "warehouse_id": 1,
            "product_id": 1,
            "quantity": 2,
            "reservation_status": "active",
            "created_at": "2026-01-01T01:20:00Z",
            "updated_at": None,
            "released_at": None,
        }
    )

    with pytest.raises(
        DatasetValidationError, match="active reservations exceed on-hand stock"
    ):
        validate_dataset(data, anomalies)


def test_reservation_anomaly_is_scoped_to_the_actual_shortage(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "reservation-anomaly"
    config = small_config(
        output_dir,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
        customer_count=0,
        product_count=1,
        warehouse_count=1,
        assortment_share=Decimal("1"),
        opening_stock_quantity=1,
        order_count=30,
        order_item_count=30,
        guest_order_rate=Decimal("1"),
        incremental_orders_per_day=Decimal("0"),
        incremental_customers_per_day=Decimal("0"),
        anomalies={
            "enabled": ["reservation_inconsistencies"],
            "rates": {"reservation_inconsistencies": "1"},
        },
    )
    SyntheticDataGenerator(config).run(date(2026, 1, 3))
    data, anomalies = load_dataset(output_dir)
    reservation_anomalies = [
        item for item in anomalies if item["category"] == "reservation_inconsistencies"
    ]
    assert reservation_anomalies
    validate_dataset(data, anomalies)

    excessive_outbound = copy.deepcopy(data)
    anomalous_reservations = {
        item["source_id"] for item in reservation_anomalies
    }
    reservation_by_id = {
        row["reservation_id"]: row for row in data["inventory_reservations"]
    }
    anomalous_pairs = {
        (reservation_by_id[reservation_id]["warehouse_id"],
         reservation_by_id[reservation_id]["product_id"])
        for reservation_id in anomalous_reservations
    }
    affected_movement = next(
        row
        for row in reversed(excessive_outbound["inventory_movements"])
        if row["movement_type"] == "outbound"
        and (row["warehouse_id"], row["product_id"]) in anomalous_pairs
    )
    affected_movement["quantity_change"] -= 1
    with pytest.raises(DatasetValidationError, match="negative on-hand stock"):
        validate_dataset(excessive_outbound, anomalies)

    corrupted = copy.deepcopy(data)
    corrupted["order_items"][0]["product_id"] = 999_999
    with pytest.raises(DatasetValidationError, match="has no products parent"):
        validate_dataset(corrupted, anomalies)

    marked_ids = {item["source_id"] for item in reservation_anomalies}
    unmarked_reservation = next(
        row for row in data["inventory_reservations"] if row["reservation_id"] not in marked_ids
    )
    invalid_marker = copy.deepcopy(anomalies)
    invalid_marker.append(
        {
            "category": "reservation_inconsistencies",
            "entity": "inventory_reservations",
            "source_id": unmarked_reservation["reservation_id"],
            "detail": "invalidly excused reservation",
        }
    )
    with pytest.raises(DatasetValidationError, match="does not identify a real stock shortfall"):
        validate_dataset(data, invalid_marker)


def test_duplicate_tracking_events_need_explicit_anomaly_link(
    tmp_path: Path,
) -> None:
    anomalies_config = {
        "enabled": ["duplicate_events"],
        "rates": {"duplicate_events": "1"},
    }
    output_dir = tmp_path / "duplicate-events"
    config = small_config(output_dir, anomalies=anomalies_config)
    SyntheticDataGenerator(config).run(date(2026, 1, 12))
    data, anomalies = load_dataset(output_dir)
    duplicate_records = [
        item for item in anomalies if item["category"] == "duplicate_events"
    ]
    assert duplicate_records
    validate_dataset(data, anomalies)

    with pytest.raises(DatasetValidationError, match="without a matching duplicate_events"):
        validate_dataset(data, [item for item in anomalies if item["category"] != "duplicate_events"])


def test_partial_return_anomaly_skips_orders_with_only_one_unit(
    tmp_path: Path,
) -> None:
    config = small_config(
        tmp_path / "single-unit-return",
        anomalies={"enabled": ["partial_returns"], "rates": {"partial_returns": "1"}},
    )
    generator = SyntheticDataGenerator(config)
    shipment = {
        "shipment_id": 1,
        "order_id": 1,
        "warehouse_id": 1,
        "carrier": "InPost",
        "tracking_number": "TRK-1",
        "shipment_status": "out_for_delivery",
        "promised_delivery_at": "2026-01-05T12:00:00Z",
        "shipped_at": "2026-01-02T12:00:00Z",
        "delivered_at": None,
        "created_at": "2026-01-02T09:00:00Z",
        "updated_at": "2026-01-04T12:00:00Z",
    }
    generator.state["orders"]["1"] = {
        "order": {
            "order_id": 1,
            "order_status": "shipped",
            "created_at": "2026-01-02T09:00:00Z",
            "updated_at": "2026-01-02T12:00:00Z",
            "completed_at": None,
        },
        "items": [{"order_item_id": 1, "product_id": 1, "quantity": 1}],
        "successful_payment_id": 1,
        "shipment_id": 1,
        "shipment": shipment,
        "return_id": None,
    }
    generator.current_records = {}

    generator._handle_shipment_delivered(1, datetime(2026, 1, 5, 12, tzinfo=timezone.utc))

    assert "1" not in generator.state["orders"]
    assert not any(event[2] == "return_requested" for event in generator.queue)


def test_repeated_target_verifies_and_skips_completed_batch(tmp_path: Path) -> None:
    output_dir = tmp_path / "idempotent"
    generator = SyntheticDataGenerator(small_config(output_dir))
    generator.run(date(2026, 1, 2))
    previous_batches = _batch_files(output_dir / "batches")
    previous_state = (output_dir / "state.json").read_bytes()

    assert generator.run(date(2026, 1, 2)) == []
    assert _batch_files(output_dir / "batches") == previous_batches
    assert (output_dir / "state.json").read_bytes() == previous_state


def test_completed_batch_verification_rejects_corrupt_or_inconsistent_output(
    tmp_path: Path,
) -> None:
    for case in (
        "corrupt_file",
        "incorrect_row_count",
        "missing_entity_file",
        "missing_manifest_entry",
    ):
        output_dir = tmp_path / case
        generator = SyntheticDataGenerator(small_config(output_dir))
        generator.run(date(2026, 1, 1))
        batch_path = output_dir / "batches" / "2026-01-01"
        state_before = (output_dir / "state.json").read_bytes()

        if case == "corrupt_file":
            with (batch_path / "customers.csv").open("a", encoding="utf-8") as stream:
                stream.write("corruption\n")
            message = "checksum mismatch"
        elif case == "incorrect_row_count":
            manifest_path = batch_path / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["row_counts"]["customers.csv"] += 1
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            message = "row count"
        elif case == "missing_manifest_entry":
            manifest_path = batch_path / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["files"].pop("customers.csv")
            manifest["row_counts"].pop("customers.csv")
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            message = "file set"
        else:
            (batch_path / "customers.csv").unlink()
            message = "checksum mismatch"

        with pytest.raises(ValueError, match=message):
            generator.run(date(2026, 1, 1))
        assert (output_dir / "state.json").read_bytes() == state_before


def test_empty_daily_batch_has_zero_rows_for_every_entity(tmp_path: Path) -> None:
    output_dir = tmp_path / "empty-batch"
    config = small_config(
        output_dir,
        customer_count=0,
        order_count=0,
        order_item_count=0,
        incremental_orders_per_day=Decimal("0"),
        incremental_customers_per_day=Decimal("0"),
    )
    generator = SyntheticDataGenerator(config)
    generator.run(date(2026, 1, 2))
    empty_batch = output_dir / "batches" / "2026-01-02"
    manifest = json.loads((empty_batch / "manifest.json").read_text(encoding="utf-8"))

    assert set(manifest["row_counts"]) == {
        *(f"{entity}.csv" for entity in ENTITY_COLUMNS),
        "anomalies.json",
    }
    assert all(count == 0 for count in manifest["row_counts"].values())
    verify_batch(empty_batch, generator.fingerprint)


def test_daily_batches_respect_warsaw_midnight_across_dst(
    tmp_path: Path,
) -> None:
    start_date = date(2026, 3, 29)
    output_dir = tmp_path / "warsaw-midnight"
    config = small_config(
        output_dir,
        start_date=start_date,
        end_date=start_date,
        customer_count=0,
        order_count=0,
        order_item_count=0,
        incremental_orders_per_day=Decimal("0"),
        incremental_customers_per_day=Decimal("0"),
    )
    generator = SyntheticDataGenerator(config)
    generator._schedule(
        datetime(2026, 3, 29, 23, 59, tzinfo=WARSAW),
        "opening_stock",
        {},
    )
    generator._schedule(
        datetime(2026, 3, 30, 0, 0, tzinfo=WARSAW),
        "opening_stock",
        {},
    )

    generator.run(date(2026, 3, 29))
    first_batch, _ = load_dataset(output_dir)
    assert any(
        movement["occurred_at"] == "2026-03-29T21:59:00.000000Z"
        for movement in first_batch["inventory_movements"]
    )
    assert not any(
        movement["occurred_at"] == "2026-03-29T22:00:00.000000Z"
        for movement in first_batch["inventory_movements"]
    )

    generator.run(date(2026, 3, 30))
    all_batches, _ = load_dataset(output_dir)
    assert any(
        movement["occurred_at"] == "2026-03-29T22:00:00.000000Z"
        for movement in all_batches["inventory_movements"]
    )


def test_incremental_target_generates_configured_daily_volumes(tmp_path: Path) -> None:
    output_dir = tmp_path / "incremental"
    config = small_config(
        output_dir,
        incremental_orders_per_day=Decimal("2"),
        incremental_customers_per_day=Decimal("1"),
    )
    SyntheticDataGenerator(config).run(date(2026, 1, 6))
    data, _ = load_dataset(output_dir)

    assert len(data["orders"]) == 8
    assert len(data["customers"]) == 9
    assert sum(order["created_at"].startswith("2026-01-05") for order in data["orders"]) == 2
    assert sum(order["created_at"].startswith("2026-01-06") for order in data["orders"]) == 2


def test_initial_order_item_count_is_exact_and_non_empty_per_order(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "item-distribution"
    config = small_config(output_dir, order_count=5, order_item_count=11)
    SyntheticDataGenerator(config).run(date(2026, 1, 5))
    data, _ = load_dataset(output_dir)

    item_counts: dict[int, int] = {}
    for item in data["order_items"]:
        item_counts[item["order_id"]] = item_counts.get(item["order_id"], 0) + 1

    assert len(data["orders"]) == 5
    assert len(data["order_items"]) == config.order_item_count
    assert set(item_counts) == {order["order_id"] for order in data["orders"]}
    assert sorted(item_counts.values()) == [2, 2, 2, 2, 3]
    assert {
        order["created_at"][:10] for order in data["orders"]
    } == {f"2026-01-0{day}" for day in range(1, 6)}


def test_guest_checkout_and_registered_customer_segments(tmp_path: Path) -> None:
    registered_dir = tmp_path / "registered-orders"
    registered_config = small_config(
        registered_dir,
        customer_count=10,
        order_count=30,
        order_item_count=30,
        guest_order_rate=Decimal("0"),
    )
    registered_generator = SyntheticDataGenerator(registered_config)
    customer_rng = registered_generator._rng("customer-time", 1)
    first_customer_at = datetime.combine(
        date(2026, 1, 1),
        time(customer_rng.randint(8, 18), customer_rng.randint(0, 59)),
        tzinfo=WARSAW,
    )
    order_rng = registered_generator._rng("order-time", 1)
    first_order_at = datetime.combine(
        date(2026, 1, 1),
        time(order_rng.randint(9, 21), order_rng.randint(0, 59)),
        tzinfo=WARSAW,
    )
    assert first_order_at < first_customer_at

    registered_generator.run(date(2026, 1, 5))
    registered_data, _ = load_dataset(registered_dir)

    customer_by_id = {
        customer["customer_id"]: customer for customer in registered_data["customers"]
    }
    assert all(order["customer_id"] is not None for order in registered_data["orders"])
    assert {
        customer_by_id[order["customer_id"]]["customer_type"]
        for order in registered_data["orders"]
    } == {"individual", "business"}
    assert all(
        customer_by_id[order["customer_id"]]["created_at"] <= order["created_at"]
        for order in registered_data["orders"]
    )

    guest_dir = tmp_path / "guest-orders"
    guest_config = small_config(
        guest_dir,
        customer_count=2,
        order_count=6,
        order_item_count=6,
        guest_order_rate=Decimal("1"),
    )
    SyntheticDataGenerator(guest_config).run(date(2026, 1, 5))
    guest_data, _ = load_dataset(guest_dir)
    assert len(guest_data["orders"]) == guest_config.order_count
    assert all(order["customer_id"] is None for order in guest_data["orders"])


def test_registered_orders_wait_for_customers_created_later(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "later-customer"
    config = small_config(
        output_dir,
        customer_count=1,
        order_count=5,
        order_item_count=5,
        guest_order_rate=Decimal("0"),
    )
    SyntheticDataGenerator(config).run(date(2026, 1, 5))
    data, _ = load_dataset(output_dir)

    customer = data["customers"][0]
    assert customer["created_at"].startswith("2026-01-05")
    assert all(order["customer_id"] == customer["customer_id"] for order in data["orders"])
    assert all(order["created_at"] >= customer["created_at"] for order in data["orders"])


def test_registered_order_fails_when_no_customer_can_be_created(
    tmp_path: Path,
) -> None:
    config = small_config(
        tmp_path / "no-customers",
        customer_count=0,
        order_count=5,
        order_item_count=5,
        guest_order_rate=Decimal("0"),
    )

    with pytest.raises(
        ValueError,
        match="Registered order .* no customer is available or scheduled",
    ):
        SyntheticDataGenerator(config).run(date(2026, 1, 5))


def test_order_items_snapshot_catalog_and_apply_documented_rounding(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "order-financials"
    vat_mapping = {
        subcategory: Decimal("23.00") for subcategory in PRODUCT_SUBCATEGORIES
    }
    vat_mapping["Flour"] = Decimal("5.00")
    config = small_config(
        output_dir,
        order_count=2,
        order_item_count=3,
        product_subcategory_to_vat_rate=vat_mapping,
        shipping_vat_rate=Decimal("5.00"),
    )
    SyntheticDataGenerator(config).run(date(2026, 1, 12))
    data, anomalies = load_dataset(output_dir)
    validate_dataset(data, anomalies)

    products_by_id = {row["product_id"]: row for row in data["products"]}
    items_by_order: dict[int, list[dict[str, Any]]] = {}
    for item in data["order_items"]:
        product = products_by_id[item["product_id"]]
        assert item["unit_price_net"] == product["unit_price_net"]
        assert item["vat_rate"] == product["vat_rate"]
        assert 1 <= item["quantity"] <= 3
        line_net = (
            Decimal(item["quantity"]) * Decimal(item["unit_price_net"])
            - Decimal(item["discount_amount_net"])
        )
        assert Decimal("0.00") <= Decimal(item["discount_amount_net"])
        assert line_net >= 0
        items_by_order.setdefault(item["order_id"], []).append(item)

    orders_by_id = {row["order_id"]: row for row in data["orders"]}
    gross_by_order = {
        order_id: order_gross(
            items,
            orders_by_id[order_id]["shipping_fee_net"],
            orders_by_id[order_id]["shipping_vat_rate"],
        )
        for order_id, items in items_by_order.items()
    }
    assert all(
        Decimal(payment["amount_gross"]) == gross_by_order[payment["order_id"]]
        for payment in data["payments"]
    )
    assert line_gross(
        {
            "quantity": 1,
            "unit_price_net": "0.10",
            "discount_amount_net": "0.00",
            "vat_rate": "5.00",
        }
    ) == Decimal("0.11")
    assert order_gross(
        [
            {
                "quantity": 1,
                "unit_price_net": "0.10",
                "discount_amount_net": "0.00",
                "vat_rate": "5.00",
            }
        ],
        "0.10",
        "5.00",
    ) == Decimal("0.22")


def test_successful_payment_attempt_matches_order_and_timeline(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "successful-payment"
    config = small_config(
        output_dir,
        order_count=1,
        order_item_count=1,
        customer_count=1,
        product_count=2,
        warehouse_count=1,
        assortment_share=Decimal("1.0"),
    )

    SyntheticDataGenerator(config).run(date(2026, 1, 12))
    data, anomalies = load_dataset(output_dir)
    validate_dataset(data, anomalies)

    order = data["orders"][0]
    order_items = [
        item for item in data["order_items"] if item["order_id"] == order["order_id"]
    ]
    expected_gross = order_gross(
        order_items,
        order["shipping_fee_net"],
        order["shipping_vat_rate"],
    )
    payments = [
        payment
        for payment in data["payments"]
        if payment["order_id"] == order["order_id"]
    ]

    assert len(payments) == 1
    payment = payments[0]
    assert payment["payment_status"] == "succeeded"
    assert Decimal(payment["amount_gross"]) == expected_gross
    assert payment["provider_reference"] is not None
    assert datetime.fromisoformat(payment["created_at"].replace("Z", "+00:00")) >= (
        datetime.fromisoformat(order["created_at"].replace("Z", "+00:00"))
    )
    assert datetime.fromisoformat(payment["processed_at"].replace("Z", "+00:00")) >= (
        datetime.fromisoformat(payment["created_at"].replace("Z", "+00:00"))
    )


def test_failed_and_successful_attempts_cover_full_order_amount(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "payment-retry"
    anomalies = {
        "enabled": ["failed_payment_attempts"],
        "rates": {"failed_payment_attempts": "1"},
    }
    config = small_config(
        output_dir,
        order_count=1,
        order_item_count=1,
        customer_count=1,
        product_count=2,
        warehouse_count=1,
        assortment_share=Decimal("1.0"),
        anomalies=anomalies,
    )

    SyntheticDataGenerator(config).run(date(2026, 1, 12))
    data, anomaly_records = load_dataset(output_dir)
    validate_dataset(data, anomaly_records)

    order = data["orders"][0]
    order_items = [
        item for item in data["order_items"] if item["order_id"] == order["order_id"]
    ]
    expected_gross = order_gross(
        order_items,
        order["shipping_fee_net"],
        order["shipping_vat_rate"],
    )
    attempts = [
        payment
        for payment in data["payments"]
        if payment["order_id"] == order["order_id"]
    ]

    assert sorted(payment["payment_status"] for payment in attempts) == [
        "failed",
        "succeeded",
    ]
    assert len({payment["payment_id"] for payment in attempts}) == 2
    assert all(Decimal(payment["amount_gross"]) == expected_gross for payment in attempts)
    assert all(
        datetime.fromisoformat(payment["created_at"].replace("Z", "+00:00"))
        >= datetime.fromisoformat(order["created_at"].replace("Z", "+00:00"))
        for payment in attempts
    )
    assert all(
        payment["processed_at"] is not None
        and datetime.fromisoformat(payment["processed_at"].replace("Z", "+00:00"))
        >= datetime.fromisoformat(payment["created_at"].replace("Z", "+00:00"))
        for payment in attempts
    )


def test_payment_output_is_deterministic_across_historical_and_incremental_runs(
    tmp_path: Path,
) -> None:
    resumed_dir = tmp_path / "payment-resumed"
    uninterrupted_dir = tmp_path / "payment-uninterrupted"
    anomalies = {
        "enabled": ["failed_payment_attempts"],
        "rates": {"failed_payment_attempts": "0.5"},
    }
    resumed_config = small_config(resumed_dir, anomalies=anomalies)
    uninterrupted_config = small_config(uninterrupted_dir, anomalies=anomalies)

    SyntheticDataGenerator(resumed_config).run(date(2026, 1, 3))
    SyntheticDataGenerator(resumed_config).run(date(2026, 1, 12))
    SyntheticDataGenerator(uninterrupted_config).run(date(2026, 1, 12))

    resumed_data, _ = load_dataset(resumed_dir)
    uninterrupted_data, _ = load_dataset(uninterrupted_dir)
    resumed_payments = sorted(
        resumed_data["payments"],
        key=lambda row: row["payment_id"],
    )
    uninterrupted_payments = sorted(
        uninterrupted_data["payments"],
        key=lambda row: row["payment_id"],
    )

    assert resumed_payments == uninterrupted_payments
    assert all(
        payment["order_id"] in {
            order["order_id"] for order in resumed_data["orders"]
        }
        for payment in resumed_payments
    )


def test_validation_rejects_payment_amount_and_timestamp_inconsistencies(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "invalid-payment"
    config = small_config(
        output_dir,
        order_count=1,
        order_item_count=1,
        customer_count=1,
        product_count=2,
        warehouse_count=1,
        assortment_share=Decimal("1.0"),
    )
    SyntheticDataGenerator(config).run(date(2026, 1, 12))
    data, anomalies = load_dataset(output_dir)
    payment = data["payments"][0]
    payment["amount_gross"] = str(Decimal(payment["amount_gross"]) + Decimal("0.01"))
    created_at = datetime.fromisoformat(
        payment["created_at"].replace("Z", "+00:00")
    )
    payment["processed_at"] = (
        created_at - timedelta(seconds=1)
    ).isoformat().replace("+00:00", "Z")

    with pytest.raises(DatasetValidationError) as error:
        validate_dataset(data, anomalies)

    assert any("amount does not match order" in issue for issue in error.value.issues)
    assert any("processed before it was created" in issue for issue in error.value.issues)


def test_validation_rejects_refund_timestamps_before_payment_and_request(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "invalid-refund"
    config = small_config(
        output_dir,
        order_count=1,
        order_item_count=1,
        customer_count=1,
        product_count=2,
        warehouse_count=1,
        assortment_share=Decimal("1.0"),
    )
    SyntheticDataGenerator(config).run(date(2026, 1, 12))
    data, anomalies = load_dataset(output_dir)
    payment = next(row for row in data["payments"] if row["payment_status"] == "succeeded")
    refund = {
        "refund_id": max(
            (row["refund_id"] for row in data["refunds"]), default=0
        )
        + 1,
        "payment_id": payment["payment_id"],
        "return_id": None,
        "amount_gross": "1.00",
        "refund_status": "succeeded",
        "reason": "other",
        "requested_at": payment["created_at"],
        "processed_at": payment["created_at"],
        "updated_at": payment["created_at"],
    }
    data["refunds"].append(refund)

    with pytest.raises(DatasetValidationError) as error:
        validate_dataset(data, anomalies)

    assert any(
        "requested before its payment succeeded" in issue for issue in error.value.issues
    )

    refund["requested_at"] = payment["processed_at"]
    refund["processed_at"] = payment["created_at"]
    refund["updated_at"] = payment["processed_at"]
    with pytest.raises(DatasetValidationError) as error:
        validate_dataset(data, anomalies)

    assert any(
        "processed before it was requested" in issue for issue in error.value.issues
    )

    refund["processed_at"] = payment["processed_at"]
    refund["updated_at"] = payment["processed_at"]
    refund["amount_gross"] = str(Decimal(payment["amount_gross"]) + Decimal("0.01"))
    with pytest.raises(DatasetValidationError) as error:
        validate_dataset(data, anomalies)

    assert any("successful refunds exceed payment" in issue for issue in error.value.issues)
    refund["amount_gross"] = "0.01"
    validate_dataset(data, anomalies)


def _generated_catalog(
    output_dir: Path,
    *,
    seed: int = 42,
    product_count: int = 1_000,
    vat_mapping: dict[str, Decimal] | None = None,
) -> dict[str, Any]:
    mapping = (
        vat_mapping
        if vat_mapping is not None
        else {
            subcategory: tuple(sorted(ALLOWED_VAT_RATES))[index % len(ALLOWED_VAT_RATES)]
            for index, subcategory in enumerate(sorted(PRODUCT_SUBCATEGORIES))
        }
    )
    config = small_config(
        output_dir,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
        customer_count=0,
        product_count=product_count,
        warehouse_count=3,
        order_count=0,
        order_item_count=0,
        seed=seed,
        product_subcategory_to_vat_rate=mapping,
    )
    return SyntheticDataGenerator(config).state["catalog"]


def test_catalogue_baseline_has_pizzalab_categories_and_valid_products(
    tmp_path: Path,
) -> None:
    catalog = _generated_catalog(tmp_path / "baseline")
    products = list(catalog["products"].values())

    assert len(products) == 1_000
    assert {product["category"] for product in products} == set(PRODUCT_CATEGORIES)
    assert len({product["sku"] for product in products}) == len(products)
    assert all(product["product_name"].strip() for product in products)
    assert all(
        product["brand"].strip()
        and product["product_name"].startswith(f"{product['brand']} ")
        for product in products
    )
    assert all(Decimal(product["unit_price_net"]) > 0 for product in products)
    assert all(Decimal(product["vat_rate"]) in ALLOWED_VAT_RATES for product in products)
    assert all(
        set(product)
        == {
            "product_id",
            "sku",
            "product_name",
            "category",
            "brand",
            "unit_price_net",
            "vat_rate",
            "is_active",
            "created_at",
            "updated_at",
        }
        for product in products
    )
    assert {Decimal(product["vat_rate"]) for product in products} == ALLOWED_VAT_RATES
    assert sum(
        product["category"]
        in {"Flour & Dough", "Cheese & Dairy", "Sauces & Toppings"}
        for product in products
    ) == 580
    assert sum(product["category"] == "Ovens & Equipment" for product in products) == 100
    assert all(len(assortment) == 600 for assortment in catalog["assortments"].values())


def test_catalogue_seed_is_reproducible_and_changes_product_selection(
    tmp_path: Path,
) -> None:
    first = _generated_catalog(tmp_path / "first")
    repeated = _generated_catalog(tmp_path / "repeated")
    other_seed = _generated_catalog(tmp_path / "other-seed", seed=43)
    first_products = list(first["products"].values())
    other_products = list(other_seed["products"].values())

    assert first == repeated
    assert [product["sku"] for product in first_products] == [
        product["sku"] for product in other_products
    ]
    assert first_products != other_products


def test_catalogue_vat_mapping_is_configurable_by_subcategory(
    tmp_path: Path,
) -> None:
    base_mapping = {
        subcategory: Decimal("23.00") for subcategory in PRODUCT_SUBCATEGORIES
    }
    changed_mapping = dict(base_mapping)
    changed_mapping["Yeast"] = Decimal("8.00")
    base_products = _generated_catalog(
        tmp_path / "base-vat", vat_mapping=base_mapping
    )["products"]
    changed_products = _generated_catalog(
        tmp_path / "changed-vat", vat_mapping=changed_mapping
    )["products"]
    changed_rows = [
        (base_products[product_id], changed_products[product_id])
        for product_id in base_products
        if base_products[product_id]["vat_rate"] != changed_products[product_id]["vat_rate"]
    ]

    assert changed_rows
    assert all(previous["vat_rate"] == "23.00" for previous, _ in changed_rows)
    assert all(current["vat_rate"] == "8.00" for _, current in changed_rows)
    assert all(
        {
            key: value
            for key, value in previous.items()
            if key != "vat_rate"
        }
        == {
            key: value
            for key, value in current.items()
            if key != "vat_rate"
        }
        for previous, current in changed_rows
    )


def test_catalogue_products_use_configured_subcategory_vat_rates(
    tmp_path: Path,
) -> None:
    vat_mapping = {
        "Home Ovens": Decimal("23.00"),
        "Professional Ovens": Decimal("23.00"),
        "Dough Mixers": Decimal("23.00"),
        "Kitchen Equipment": Decimal("23.00"),
        "Flour": Decimal("5.00"),
        "Yeast": Decimal("8.00"),
        "Semolina": Decimal("5.00"),
        "Dough Ingredients": Decimal("8.00"),
        "Mozzarella": Decimal("5.00"),
        "Fior di Latte": Decimal("5.00"),
        "Other Cheese": Decimal("8.00"),
        "Tomatoes": Decimal("5.00"),
        "Salami & Meat": Decimal("8.00"),
        "Olives": Decimal("5.00"),
        "Oils & Sauces": Decimal("8.00"),
        "Spices": Decimal("8.00"),
        "Pizza Peels": Decimal("23.00"),
        "Cutters & Scrapers": Decimal("23.00"),
        "Baking Stones & Trays": Decimal("23.00"),
        "Dough Boxes": Decimal("23.00"),
        "Food Containers": Decimal("23.00"),
        "Packaging": Decimal("0.00"),
    }
    catalog = _generated_catalog(
        tmp_path / "subcategory-vat", vat_mapping=vat_mapping
    )
    products = list(catalog["products"].values())
    selected_products = _select_products(product_count=1_000, seed=42)

    assert len(products) == len(selected_products)
    assert all(
        product["vat_rate"] == f"{vat_mapping[candidate['subcategory']]:.2f}"
        for product, candidate in zip(products, selected_products, strict=True)
    )


def test_catalogue_generation_requires_explicit_subcategory_vat_mapping(
    tmp_path: Path,
) -> None:
    config = GeneratorConfig(
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
        product_count=1,
        warehouse_count=1,
        customer_count=0,
        order_count=0,
        order_item_count=0,
        output_dir=tmp_path,
    )

    with pytest.raises(
        ValueError, match="Configure product_subcategory_to_vat_rate"
    ):
        SyntheticDataGenerator(config)
