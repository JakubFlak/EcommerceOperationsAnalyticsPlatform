from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from ecommerce_ops.synthetic_data.config import GeneratorConfig
from ecommerce_ops.synthetic_data.generator import SyntheticDataGenerator, WARSAW
from ecommerce_ops.synthetic_data.inventory import can_reserve
from ecommerce_ops.synthetic_data.output import ENTITY_COLUMNS, verify_batch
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
        "product_categories": ["provisional-category-a", "provisional-category-b"],
        "category_to_vat_rate": {
            "provisional-category-a": Decimal("23.00"),
            "provisional-category-b": Decimal("0.00"),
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
    generator.state["on_hand"] = {
        f"1:{product_ids[0]}": 1,
        f"1:{product_ids[1]}": 10,
    }
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    assert not can_reserve(items, 1, generator.state["on_hand"], {})
    assert not generator._attempt_reservation(order_id, at)
    assert order["order_status"] == "confirmed"
    assert generator.state["active_reservations"] == {}
    assert generator.state["waiting_orders"] == [order_id]

    generator._handle_replenishment(at)
    reservations = generator.state["active_reservations"][str(order_id)]
    assert len(reservations) == 2
    assert all(row["reservation_status"] == "active" for row in reservations)
    assert order["order_status"] == "processing"
    assert generator.state["waiting_orders"] == []
    assert any(
        row["movement_type"] == "inbound"
        and row["reference_type"] == "scheduled_replenishment"
        for row in generator.current_records["inventory_movements"].values()
    )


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
    assert any(item["category"] == "partial_returns" for item in anomaly_records)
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
    assert len(
        {
            (
                row["reference_id"],
                row["warehouse_id"],
                row["product_id"],
            )
            for row in outbound
        }
    ) == len(outbound)
    return_movements = [
        row
        for row in data["inventory_movements"]
        if row["movement_type"] == "inbound" and row["reference_type"] == "return"
    ]
    return_items = {row["return_item_id"]: row for row in data["return_items"]}
    assert all(
        return_items[row["reference_id"]]["inspection_status"] == "accepted"
        and return_items[row["reference_id"]]["restockable"]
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


def test_repeated_target_verifies_and_skips_completed_batch(tmp_path: Path) -> None:
    output_dir = tmp_path / "idempotent"
    generator = SyntheticDataGenerator(small_config(output_dir))
    generator.run(date(2026, 1, 2))
    previous_state = (output_dir / "state.json").read_bytes()

    assert generator.run(date(2026, 1, 2)) == []
    assert (output_dir / "state.json").read_bytes() == previous_state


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


def test_catalogue_generation_requires_explicit_vat_categories(tmp_path: Path) -> None:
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

    with pytest.raises(ValueError, match="Configure product_categories"):
        SyntheticDataGenerator(config)
