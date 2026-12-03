"""Source-schema relationship, lifecycle, and inventory validation."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from .output import ENTITY_COLUMNS, PRIMARY_KEYS
from .orders import ORDER_TRANSITIONS, order_gross
from .returns import RETURN_TRANSITIONS
from .fulfillment import SHIPMENT_TRANSITIONS


ORDER_STATUSES = set(ORDER_TRANSITIONS)
PAYMENT_STATUSES = {"pending", "succeeded", "failed", "cancelled"}
REFUND_STATUSES = {"pending", "succeeded", "failed", "cancelled"}
RESERVATION_STATUSES = {"active", "released", "fulfilled", "cancelled"}

FOREIGN_KEYS = {
    ("orders", "customer_id"): "customers",
    ("order_items", "order_id"): "orders",
    ("order_items", "product_id"): "products",
    ("order_status_history", "order_id"): "orders",
    ("payments", "order_id"): "orders",
    ("refunds", "payment_id"): "payments",
    ("refunds", "return_id"): "returns",
    ("inventory_movements", "warehouse_id"): "warehouses",
    ("inventory_movements", "product_id"): "products",
    ("inventory_reservations", "order_id"): "orders",
    ("inventory_reservations", "warehouse_id"): "warehouses",
    ("inventory_reservations", "product_id"): "products",
    ("shipments", "order_id"): "orders",
    ("shipments", "warehouse_id"): "warehouses",
    ("shipment_events", "shipment_id"): "shipments",
    ("returns", "order_id"): "orders",
    ("return_items", "return_id"): "returns",
    ("return_items", "order_item_id"): "order_items",
}


class DatasetValidationError(ValueError):
    """Raised with all source-data validation issues found."""

    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__("Synthetic dataset validation failed:\n- " + "\n- ".join(issues))


INTEGER_COLUMNS = {
    "customer_id", "product_id", "warehouse_id", "order_id", "order_item_id",
    "order_status_history_id", "payment_id", "refund_id", "movement_id",
    "quantity_change", "reservation_id", "quantity", "shipment_id",
    "shipment_event_id", "return_id", "return_item_id", "reference_id",
}
BOOLEAN_COLUMNS = {"is_active", "restockable"}


def load_dataset(output_dir: Path | str) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Load generated batches, applying upsert semantics to mutable source entities."""
    root = Path(output_dir) / "batches"
    loaded: dict[str, list[dict[str, Any]]] = {entity: [] for entity in ENTITY_COLUMNS}
    anomalies: list[dict[str, Any]] = []
    mutable = {
        "customers", "products", "orders", "payments", "refunds",
        "inventory_reservations", "shipments", "returns", "return_items",
    }
    current: dict[str, dict[int, dict[str, Any]]] = {entity: {} for entity in mutable}
    for batch_path in sorted(path for path in root.iterdir() if path.is_dir()):
        for entity in ENTITY_COLUMNS:
            file_path = batch_path / f"{entity}.csv"
            if not file_path.exists():
                continue
            with file_path.open("r", newline="", encoding="utf-8") as stream:
                for raw in csv.DictReader(stream):
                    row: dict[str, Any] = {}
                    for column, value in raw.items():
                        if value == r"\N":
                            row[column] = None
                        elif column in INTEGER_COLUMNS:
                            row[column] = int(value)
                        elif column in BOOLEAN_COLUMNS:
                            row[column] = value == "true"
                        else:
                            row[column] = value
                    if entity in mutable:
                        key = PRIMARY_KEYS[entity]
                        current[entity][row[key]] = row
                    else:
                        loaded[entity].append(row)
        anomaly_path = batch_path / "anomalies.json"
        if anomaly_path.exists():
            anomalies.extend(json.loads(anomaly_path.read_text(encoding="utf-8")))
    for entity, rows in current.items():
        loaded[entity] = list(rows.values())
    return loaded, anomalies


def validate_batch(
    records: dict[str, list[dict[str, Any]]],
    known_id_max: dict[str, int] | None = None,
) -> None:
    issues: list[str] = []
    batch_ids: dict[str, set[int]] = {}
    for entity, rows in records.items():
        if entity not in ENTITY_COLUMNS:
            issues.append(f"Unknown entity {entity}")
            continue
        key = PRIMARY_KEYS[entity]
        seen: set[int] = set()
        for row in rows:
            source_id = row[key]
            if source_id in seen:
                issues.append(f"Duplicate {entity}.{key}={source_id} in a batch")
            seen.add(source_id)
        batch_ids.setdefault(entity, set()).update(seen)

    for (entity, column), parent in FOREIGN_KEYS.items():
        for row in records.get(entity, []):
            value = row.get(column)
            if (
                value is not None
                and value not in batch_ids.get(parent, set())
                and not 1 <= value <= (known_id_max or {}).get(parent, 0)
            ):
                issues.append(f"{entity}.{column}={value} has no {parent} parent")
    if issues:
        raise DatasetValidationError(issues)


def _timestamp(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _can_reach(start: str, target: str, transitions: dict[str, set[str]]) -> bool:
    pending = [start]
    visited: set[str] = set()
    while pending:
        status = pending.pop()
        if status == target:
            return True
        if status in visited:
            continue
        visited.add(status)
        pending.extend(transitions.get(status, set()))
    return False


def _latest(rows: list[dict[str, Any]], key: str, updated_field: str) -> dict[int, dict[str, Any]]:
    latest: dict[int, dict[str, Any]] = {}
    for row in rows:
        identifier = int(row[key])
        previous = latest.get(identifier)
        if previous is None or (row.get(updated_field) or row.get("created_at") or "") >= (
            previous.get(updated_field) or previous.get("created_at") or ""
        ):
            latest[identifier] = row
    return latest


def validate_dataset(
    data: dict[str, list[dict[str, Any]]],
    anomaly_records: list[dict[str, Any]] | None = None,
) -> None:
    """Validate a full logical dataset; repeated current-state rows are treated as upserts."""
    issues: list[str] = []
    anomalies = anomaly_records or []
    tables = {
        entity: list(data.get(entity, []))
        for entity in ENTITY_COLUMNS
    }
    mutable = {
        "customers": "updated_at",
        "products": "updated_at",
        "orders": "updated_at",
        "payments": "updated_at",
        "refunds": "updated_at",
        "inventory_reservations": "updated_at",
        "shipments": "updated_at",
        "returns": "updated_at",
        "return_items": "updated_at",
    }
    current: dict[str, list[dict[str, Any]]] = {}
    for entity, rows in tables.items():
        key = PRIMARY_KEYS[entity]
        if entity in mutable:
            current[entity] = list(_latest(rows, key, mutable[entity]).values())
        else:
            ids = [row[key] for row in rows]
            if len(ids) != len(set(ids)):
                issues.append(f"{entity} contains duplicate primary keys")
            current[entity] = rows

    ids_by_entity = {
        entity: {row[PRIMARY_KEYS[entity]] for row in rows}
        for entity, rows in current.items()
    }
    for (entity, column), parent in FOREIGN_KEYS.items():
        for row in current[entity]:
            value = row.get(column)
            if value is not None and value not in ids_by_entity[parent]:
                issues.append(f"{entity}.{column}={value} has no {parent} parent")

    customers = current["customers"]
    customer_ids = [row["customer_id"] for row in customers]
    if len(customer_ids) != len(set(customer_ids)):
        issues.append("customers contains duplicate IDs")
    product_skus = [row["sku"] for row in current["products"]]
    if len(product_skus) != len(set(product_skus)):
        issues.append("products contains duplicate SKUs")

    orders = {row["order_id"]: row for row in current["orders"]}
    item_by_id = {row["order_item_id"]: row for row in current["order_items"]}
    items_by_order: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in current["order_items"]:
        items_by_order[item["order_id"]].append(item)
    history_by_order: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in tables["order_status_history"]:
        history_by_order[row["order_id"]].append(row)
    successful_by_order: dict[int, list[dict[str, Any]]] = defaultdict(list)
    payments = {row["payment_id"]: row for row in current["payments"]}
    for payment in current["payments"]:
        status = payment["payment_status"]
        order = orders.get(payment["order_id"])
        created_at = _timestamp(payment["created_at"])
        processed_at = _timestamp(payment["processed_at"])
        updated_at = _timestamp(payment["updated_at"])
        if status not in PAYMENT_STATUSES:
            issues.append(f"payment {payment['payment_id']} has invalid status {status}")
        if status == "pending" and payment["processed_at"] is not None:
            issues.append(f"pending payment {payment['payment_id']} has processed_at")
        if status != "pending" and payment["processed_at"] is None:
            issues.append(f"final payment {payment['payment_id']} lacks processed_at")
        if order is not None:
            order_created_at = _timestamp(order["created_at"])
            expected_amount = order_gross(
                items_by_order[payment["order_id"]],
                order["shipping_fee_net"],
                order["shipping_vat_rate"],
            )
            if Decimal(payment["amount_gross"]) != expected_amount:
                issues.append(
                    f"payment {payment['payment_id']} amount does not match order "
                    f"{payment['order_id']} gross total"
                )
            if (
                created_at is not None
                and order_created_at is not None
                and created_at < order_created_at
            ):
                issues.append(
                    f"payment {payment['payment_id']} was created before its order"
                )
        if created_at is not None and processed_at is not None and processed_at < created_at:
            issues.append(
                f"payment {payment['payment_id']} was processed before it was created"
            )
        if created_at is not None and updated_at is not None and updated_at < created_at:
            issues.append(
                f"payment {payment['payment_id']} was updated before it was created"
            )
        if processed_at is not None and updated_at is not None and updated_at < processed_at:
            issues.append(
                f"payment {payment['payment_id']} was updated before it was processed"
            )
        if Decimal(payment["amount_gross"]) <= 0:
            issues.append(f"payment {payment['payment_id']} amount must be positive")
        if status == "succeeded":
            successful_by_order[payment["order_id"]].append(payment)
    for order_id, successful in successful_by_order.items():
        if len(successful) > 1:
            issues.append(f"order {order_id} has more than one successful payment")

    for order in current["orders"]:
        if order["order_status"] not in ORDER_STATUSES:
            issues.append(f"order {order['order_id']} has invalid status {order['order_status']}")
    for item in current["order_items"]:
        if item["quantity"] <= 0:
            issues.append(f"order item {item['order_item_id']} quantity must be positive")
        gross_line_net = (
            Decimal(item["quantity"]) * Decimal(item["unit_price_net"])
            - Decimal(item["discount_amount_net"])
        )
        if gross_line_net < 0:
            issues.append(f"order item {item['order_item_id']} discount exceeds line value")

    for order_id, history in history_by_order.items():
        ordered_history = sorted(history, key=lambda row: row["changed_at"])
        previous: str | None = None
        for row in ordered_history:
            status = row["order_status"]
            if status not in ORDER_STATUSES:
                issues.append(f"order {order_id} has invalid lifecycle status {status}")
            if previous is not None:
                allowed = ORDER_TRANSITIONS.get(previous, set())
                if status not in allowed:
                    issues.append(f"order {order_id} has invalid transition {previous} -> {status}")
            if previous is None and status != "created":
                issues.append(f"order {order_id} history does not start in created")
            if status == "processing":
                successful = successful_by_order.get(order_id, [])
                if not any(
                    _timestamp(payment["processed_at"]) is not None
                    and _timestamp(payment["processed_at"]) <= _timestamp(row["changed_at"])
                    for payment in successful
                ):
                    issues.append(f"order {order_id} entered processing before successful payment")
            previous = status
        if order_id in orders and ordered_history and ordered_history[-1]["order_status"] != orders[
            order_id
        ]["order_status"]:
            issues.append(f"order {order_id} current status disagrees with status history")

    shipment_by_order: dict[int, list[dict[str, Any]]] = defaultdict(list)
    shipments = {row["shipment_id"]: row for row in current["shipments"]}
    for shipment in current["shipments"]:
        shipment_by_order[shipment["order_id"]].append(shipment)
        if shipment["shipment_status"] not in SHIPMENT_TRANSITIONS:
            issues.append(
                f"shipment {shipment['shipment_id']} has invalid status {shipment['shipment_status']}"
            )
        created_at = _timestamp(shipment["created_at"])
        promised_at = _timestamp(shipment["promised_delivery_at"])
        shipped_at = _timestamp(shipment["shipped_at"])
        delivered_at = _timestamp(shipment["delivered_at"])
        if promised_at is not None and created_at is not None and promised_at < created_at:
            issues.append(
                f"shipment {shipment['shipment_id']} promise precedes creation"
            )
        if shipped_at is not None:
            if created_at is not None and shipped_at < created_at:
                issues.append(
                    f"shipment {shipment['shipment_id']} was dispatched before creation"
                )
            if shipment["shipment_status"] not in {
                "in_transit",
                "out_for_delivery",
                "delivered",
                "delivery_failed",
                "returned_to_sender",
            }:
                issues.append(
                    f"shipment {shipment['shipment_id']} has shipped_at before dispatch"
                )
        if delivered_at is not None:
            if shipped_at is not None and delivered_at < shipped_at:
                issues.append(
                    f"shipment {shipment['shipment_id']} was delivered before dispatch"
                )
            if shipment["shipment_status"] != "delivered":
                issues.append(
                    f"shipment {shipment['shipment_id']} has delivered_at but is not delivered"
                )
        if shipment["shipped_at"] and not any(
            reservation["order_id"] == shipment["order_id"]
            and reservation["reservation_status"] == "fulfilled"
            for reservation in current["inventory_reservations"]
        ):
            issues.append(f"dispatched shipment {shipment['shipment_id']} lacks fulfilled reservation")
    for order_id, shipments_for_order in shipment_by_order.items():
        if len(shipments_for_order) > 1:
            issues.append(f"order {order_id} has more than one shipment")
        order = orders.get(order_id)
        for shipment in shipments_for_order:
            if shipment["shipped_at"] and order and order["order_status"] not in {
                "shipped",
                "delivered",
            }:
                issues.append(
                    f"dispatched shipment {shipment['shipment_id']} disagrees with order status"
                )
    event_by_shipment: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for event in tables["shipment_events"]:
        event_by_shipment[event["shipment_id"]].append(event)
    for shipment_id, events in event_by_shipment.items():
        previous = "created"
        seen_event_content: set[tuple[str, str, str | None]] = set()
        for event in sorted(events, key=lambda row: (row["occurred_at"], row["shipment_event_id"])):
            signature = (
                event["event_type"],
                event["occurred_at"],
                event["event_location"],
            )
            if signature in seen_event_content:
                continue
            seen_event_content.add(signature)
            status = event["event_type"]
            if status not in SHIPMENT_TRANSITIONS:
                issues.append(f"shipment {shipment_id} has unknown event type {status}")
            elif status not in SHIPMENT_TRANSITIONS[previous]:
                issues.append(
                    f"shipment {shipment_id} has invalid transition {previous} -> {status}"
                )
            else:
                previous = status
        shipment = shipments.get(shipment_id)
        if shipment and events:
            latest_event = max(events, key=lambda row: (row["occurred_at"], row["shipment_event_id"]))
            if latest_event["event_type"] != shipment["shipment_status"]:
                issues.append(f"shipment {shipment_id} status disagrees with latest event")
        elif shipment and shipment["shipment_status"] != "created":
            issues.append(f"shipment {shipment_id} has a progressed status but no events")

    returns = {row["return_id"]: row for row in current["returns"]}
    returned_by_item: dict[int, int] = defaultdict(int)
    return_items_by_return: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for return_row in current["returns"]:
        if return_row["return_status"] not in RETURN_TRANSITIONS:
            issues.append(
                f"return {return_row['return_id']} has invalid status {return_row['return_status']}"
            )
        received = _timestamp(return_row["received_at"])
        completed = _timestamp(return_row["completed_at"])
        requested = _timestamp(return_row["requested_at"])
        created = _timestamp(return_row["created_at"])
        updated = _timestamp(return_row["updated_at"])
        if requested and created and created < requested:
            issues.append(f"return {return_row['return_id']} was created before request")
        if received and requested and received < requested:
            issues.append(f"return {return_row['return_id']} was received before request")
        if completed and received and completed < received:
            issues.append(f"return {return_row['return_id']} completed before receipt")
        status = return_row["return_status"]
        if status in {"received", "inspected", "completed"} and received is None:
            issues.append(f"return {return_row['return_id']} lacks received_at")
        if status == "completed" and completed is None:
            issues.append(f"completed return {return_row['return_id']} lacks completed_at")
        if status != "completed" and completed is not None:
            issues.append(f"non-completed return {return_row['return_id']} has completed_at")
        if updated and created and updated < created:
            issues.append(f"return {return_row['return_id']} was updated before creation")
        if updated and received and updated < received:
            issues.append(f"return {return_row['return_id']} was updated before receipt")
        if updated and completed and updated < completed:
            issues.append(f"return {return_row['return_id']} was updated before completion")
    for item in current["return_items"]:
        source_item = item_by_id.get(item["order_item_id"])
        return_row = returns.get(item["return_id"])
        return_items_by_return[item["return_id"]].append(item)
        if source_item and return_row and source_item["order_id"] != return_row["order_id"]:
            issues.append(f"return item {item['return_item_id']} references another order's item")
        returned_by_item[item["order_item_id"]] += item["quantity"]
        if item["quantity"] <= 0:
            issues.append(f"return item {item['return_item_id']} quantity must be positive")
        if item["inspection_status"] not in {"pending", "accepted", "rejected"}:
            issues.append(
                f"return item {item['return_item_id']} has invalid inspection status "
                f"{item['inspection_status']}"
            )
        if item["restockable"] and item["inspection_status"] != "accepted":
            issues.append(f"return item {item['return_item_id']} is restockable without acceptance")
        created = _timestamp(item["created_at"])
        updated = _timestamp(item["updated_at"])
        return_requested = _timestamp(return_row["requested_at"]) if return_row else None
        return_received = _timestamp(return_row["received_at"]) if return_row else None
        if created and return_requested and created < return_requested:
            issues.append(f"return item {item['return_item_id']} was created before request")
        if updated and created and updated < created:
            issues.append(f"return item {item['return_item_id']} was updated before creation")
        if item["inspection_status"] != "pending":
            if return_row and return_row["return_status"] not in {"inspected", "completed"}:
                issues.append(
                    f"return item {item['return_item_id']} was inspected before the return"
                )
            if updated and return_received and updated < return_received:
                issues.append(
                    f"return item {item['return_item_id']} was inspected before receipt"
                )
    for return_id, return_row in returns.items():
        return_items = return_items_by_return.get(return_id, [])
        if not return_items:
            issues.append(f"return {return_id} has no return items")
        if return_row["return_status"] in {"inspected", "completed"} and any(
            item["inspection_status"] == "pending" for item in return_items
        ):
            issues.append(f"return {return_id} was not fully inspected")
        order_item_ids = [item["order_item_id"] for item in return_items]
        if len(order_item_ids) != len(set(order_item_ids)):
            issues.append(f"return {return_id} contains duplicate order items")
    for order_item_id, quantity in returned_by_item.items():
        if order_item_id in item_by_id and quantity > item_by_id[order_item_id]["quantity"]:
            issues.append(f"returned quantity exceeds purchased quantity for item {order_item_id}")

    refund_totals: dict[int, Decimal] = defaultdict(Decimal)
    for refund in current["refunds"]:
        status = refund["refund_status"]
        requested_at = _timestamp(refund["requested_at"])
        processed_at = _timestamp(refund["processed_at"])
        updated_at = _timestamp(refund["updated_at"])
        if status not in REFUND_STATUSES:
            issues.append(f"refund {refund['refund_id']} has invalid status {status}")
        payment = payments.get(refund["payment_id"])
        if payment is None or payment["payment_status"] != "succeeded":
            issues.append(f"refund {refund['refund_id']} does not reference a successful payment")
        elif requested_at is not None:
            payment_processed_at = _timestamp(payment["processed_at"])
            if payment_processed_at is not None and requested_at < payment_processed_at:
                issues.append(
                    f"refund {refund['refund_id']} was requested before its payment succeeded"
                )
        return_id = refund["return_id"]
        if return_id is not None:
            return_row = returns.get(return_id)
            if payment is not None and return_row and payment["order_id"] != return_row["order_id"]:
                issues.append(
                    f"refund {refund['refund_id']} references a return for another order"
                )
            return_requested_at = (
                _timestamp(return_row["requested_at"]) if return_row else None
            )
            if (
                requested_at is not None
                and return_requested_at is not None
                and requested_at < return_requested_at
            ):
                issues.append(
                    f"refund {refund['refund_id']} was requested before its return"
                )
        if status == "succeeded":
            refund_totals[refund["payment_id"]] += Decimal(refund["amount_gross"])
        if status == "pending" and refund["processed_at"] is not None:
            issues.append(f"pending refund {refund['refund_id']} has processed_at")
        if status != "pending" and refund["processed_at"] is None:
            issues.append(f"final refund {refund['refund_id']} lacks processed_at")
        if requested_at is not None and processed_at is not None and processed_at < requested_at:
            issues.append(
                f"refund {refund['refund_id']} was processed before it was requested"
            )
        if requested_at is not None and updated_at is not None and updated_at < requested_at:
            issues.append(
                f"refund {refund['refund_id']} was updated before it was requested"
            )
        if processed_at is not None and updated_at is not None and updated_at < processed_at:
            issues.append(
                f"refund {refund['refund_id']} was updated before it was processed"
            )
        if Decimal(refund["amount_gross"]) <= 0:
            issues.append(f"refund {refund['refund_id']} amount must be positive")
    for payment_id, total in refund_totals.items():
        if payment_id in payments and total > Decimal(payments[payment_id]["amount_gross"]):
            issues.append(f"successful refunds exceed payment {payment_id}")

    reservation_anomaly_ids = {
        int(item["source_id"])
        for item in anomalies
        if item.get("category") == "reservation_inconsistencies"
        and item.get("entity") == "inventory_reservations"
    }
    reservation_by_id = {
        row["reservation_id"]: row for row in current["inventory_reservations"]
    }
    anomaly_order_ids = {
        reservation_by_id[reservation_id]["order_id"]
        for reservation_id in reservation_anomaly_ids
        if reservation_id in reservation_by_id
    }
    stock: dict[tuple[int, int], int] = defaultdict(int)
    movement_refs: set[tuple[str, int, int, int, int]] = set()
    movements_by_return_item: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for movement_row in tables["inventory_movements"]:
        quantity = movement_row["quantity_change"]
        movement_type = movement_row["movement_type"]
        if quantity == 0:
            issues.append(f"movement {movement_row['movement_id']} has zero quantity")
        if movement_type == "outbound" and quantity >= 0:
            issues.append(f"outbound movement {movement_row['movement_id']} does not reduce stock")
        if movement_type == "inbound" and quantity <= 0:
            issues.append(f"inbound movement {movement_row['movement_id']} does not increase stock")
        if movement_type not in {"inbound", "outbound", "adjustment"}:
            issues.append(
                f"movement {movement_row['movement_id']} has invalid type {movement_type}"
            )
        reference_type = movement_row["reference_type"]
        reference_id = movement_row["reference_id"]
        if reference_type == "order" and reference_id not in ids_by_entity["orders"]:
            issues.append(f"movement {movement_row['movement_id']} references an unknown order")
        if reference_type == "return" and reference_id not in ids_by_entity["return_items"]:
            issues.append(f"movement {movement_row['movement_id']} references an unknown return item")
        if reference_type == "return" and reference_id is not None:
            movements_by_return_item[reference_id].append(movement_row)
        stock[(movement_row["warehouse_id"], movement_row["product_id"])] += quantity
        if movement_row["reference_type"] and movement_row["reference_id"] is not None:
            reference = (
                movement_row["movement_type"],
                movement_row["reference_type"],
                movement_row["reference_id"],
                movement_row["warehouse_id"],
                movement_row["product_id"],
            )
            if reference in movement_refs and movement_row["movement_type"] == "outbound":
                issues.append(f"duplicate outbound movement reference {reference}")
            movement_refs.add(reference)

    running_stock: dict[tuple[int, int], int] = defaultdict(int)
    anomaly_shortage_pairs: set[tuple[int, int]] = set()
    for movement_row in sorted(
        tables["inventory_movements"],
        key=lambda row: (row["occurred_at"], row["movement_id"]),
    ):
        pair = (movement_row["warehouse_id"], movement_row["product_id"])
        running_stock[pair] += movement_row["quantity_change"]
        if running_stock[pair] < 0:
            is_anomaly_dispatch = (
                movement_row["reference_type"] == "order"
                and movement_row["reference_id"] in anomaly_order_ids
            )
            if is_anomaly_dispatch:
                anomaly_shortage_pairs.add(pair)
            elif pair not in anomaly_shortage_pairs:
                issues.append(f"negative on-hand stock for warehouse/product {pair}")
                running_stock[pair] = 0
        elif running_stock[pair] >= 0:
            anomaly_shortage_pairs.discard(pair)

    reserved: dict[tuple[int, int], int] = defaultdict(int)
    anomalous_reserved: dict[tuple[int, int], int] = defaultdict(int)
    for reservation in current["inventory_reservations"]:
        if reservation["reservation_status"] not in RESERVATION_STATUSES:
            issues.append(
                f"reservation {reservation['reservation_id']} has invalid status "
                f"{reservation['reservation_status']}"
            )
        if reservation["quantity"] <= 0:
            issues.append(f"reservation {reservation['reservation_id']} quantity must be positive")
        if reservation["reservation_status"] == "active":
            pair = (reservation["warehouse_id"], reservation["product_id"])
            reserved[pair] += reservation["quantity"]
            if reservation["reservation_id"] in reservation_anomaly_ids:
                anomalous_reserved[pair] += reservation["quantity"]
    for pair, quantity in reserved.items():
        if quantity - anomalous_reserved[pair] > stock.get(pair, 0):
            issues.append(f"active reservations exceed on-hand stock for {pair}")

    item_quantities: dict[tuple[int, int], int] = defaultdict(int)
    for item in current["order_items"]:
        key = (item["order_id"], item["product_id"])
        item_quantities[key] += item["quantity"]
    reservation_quantities: dict[tuple[int, int], int] = defaultdict(int)
    for reservation in current["inventory_reservations"]:
        key = (reservation["order_id"], reservation["product_id"])
        reservation_quantities[key] += reservation["quantity"]
    reserved_orders = {key[0] for key in reservation_quantities}
    for order_id in reserved_orders:
        expected = {
            (line_order_id, product_id): quantity
            for (line_order_id, product_id), quantity in item_quantities.items()
            if line_order_id == order_id
        }
        actual = {
            key: quantity
            for key, quantity in reservation_quantities.items()
            if key[0] == order_id
        }
        if actual != expected:
            issues.append(f"order {order_id} has a partial or excess reservation")
    for history in tables["order_status_history"]:
        if history["order_status"] == "processing" and history["order_id"] not in reserved_orders:
            issues.append(
                f"order {history['order_id']} entered processing without a complete reservation"
            )

    for item in current["return_items"]:
        movements = movements_by_return_item.get(item["return_item_id"], [])
        eligible = item["restockable"] and item["inspection_status"] == "accepted"
        source_item = item_by_id.get(item["order_item_id"])
        if eligible:
            if len(movements) != 1:
                issues.append(
                    f"accepted restockable return item {item['return_item_id']} must have "
                    "exactly one inventory movement"
                )
            elif (
                movements[0]["movement_type"] != "inbound"
                or movements[0]["quantity_change"] != item["quantity"]
                or source_item is None
                or movements[0]["product_id"] != source_item["product_id"]
            ):
                issues.append(
                    f"accepted restockable return item {item['return_item_id']} has an "
                    "invalid inventory movement"
                )
            elif (
                _timestamp(movements[0]["occurred_at"]) is None
                or _timestamp(item["updated_at"]) is None
                or _timestamp(movements[0]["occurred_at"])
                < _timestamp(item["updated_at"])
            ):
                issues.append(
                    f"accepted restockable return item {item['return_item_id']} was "
                    "restocked before inspection"
                )
        elif movements:
            issues.append(
                f"non-restockable return item {item['return_item_id']} has an inventory movement"
            )
    if issues:
        raise DatasetValidationError(issues)
