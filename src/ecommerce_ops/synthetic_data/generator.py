"""Chronological, resumable synthetic source-data generation."""

from __future__ import annotations

import hashlib
import heapq
import json
import math
import random
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from faker import Faker

from . import catalog, fulfillment, inventory, orders, payments, returns
from .anomalies import describe, selected
from .config import GeneratorConfig
from .output import (
    ENTITY_COLUMNS,
    PRIMARY_KEYS,
    load_state,
    save_state,
    verify_batch,
    write_batch,
)
from .validation import validate_batch


WARSAW = ZoneInfo("Europe/Warsaw")
UTC = timezone.utc
STATE_VERSION = 1


def _format_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=WARSAW)
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _timestamp_key(value: datetime) -> int:
    return int(value.astimezone(UTC).timestamp() * 1_000_000)


def _from_timestamp_key(value: int) -> datetime:
    return datetime.fromtimestamp(value / 1_000_000, tz=UTC)


def _local_datetime(day: date, hour: int = 0, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour=hour, minute=minute), tzinfo=WARSAW)


def _add_local_days(value: datetime, days: int) -> datetime:
    local = value.astimezone(WARSAW)
    target_day = local.date() + timedelta(days=days)
    return datetime.combine(target_day, local.timetz().replace(tzinfo=None), tzinfo=WARSAW)


def _config_fingerprint(config: GeneratorConfig) -> str:
    values = config.model_dump(mode="json")
    values.pop("output_dir", None)
    values["anomalies"]["enabled"] = sorted(values["anomalies"]["enabled"])
    serialized = json.dumps(values, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _stable_random(seed: int, *parts: object) -> random.Random:
    text = ":".join([str(seed), *(str(part) for part in parts)])
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:16], "big"))


def _money_text(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01')):.2f}"


def _return_items_gross(
    return_items: list[dict[str, Any]], order_items: list[dict[str, Any]]
) -> Decimal:
    source_items = {item["order_item_id"]: item for item in order_items}
    amount = Decimal("0.00")
    for return_item in return_items:
        source_item = source_items.get(return_item["order_item_id"])
        if source_item is None:
            raise ValueError(
                f"Return item references unknown order item {return_item['order_item_id']}"
            )
        quantity = return_item["quantity"]
        source_quantity = source_item["quantity"]
        if quantity <= 0 or source_quantity <= 0 or quantity > source_quantity:
            raise ValueError(
                f"Invalid returned quantity {quantity} for order item "
                f"{return_item['order_item_id']}"
            )
        prorated_discount = (
            Decimal(source_item["discount_amount_net"])
            * Decimal(quantity)
            / Decimal(source_quantity)
        )
        returned_line = {
            **source_item,
            "quantity": quantity,
            "discount_amount_net": prorated_discount,
        }
        amount += orders.line_gross(returned_line)
    return orders.money(amount)


class SyntheticDataGenerator:
    """Generate source entities in UTC event order and commit resumable Warsaw-day batches."""

    def __init__(self, config: GeneratorConfig, output_dir: Path | str | None = None):
        config.validate_for_generation()
        self.config = config
        self.output_dir = Path(output_dir) if output_dir is not None else config.output_dir
        self.output_dir = self.output_dir.resolve()
        self.state_path = self.output_dir / "state.json"
        self.fingerprint = _config_fingerprint(config)
        self.queue: list[tuple[int, int, str, dict[str, Any]]] = []
        if self.state_path.exists():
            self.state = load_state(self.state_path)
            self._check_state_compatibility()
        else:
            self.state = self._new_state()
        self.queue = [
            (int(item[0]), int(item[1]), str(item[2]), item[3])
            for item in self.state["queue"]
        ]
        heapq.heapify(self.queue)
        self.known_id_max = dict(self.state["known_id_max"])
        self.current_records: dict[str, dict[int, dict[str, Any]]] = {}
        self.current_anomalies: list[dict[str, Any]] = []
        self.current_late_arrival_count = 0

    def _new_state(self) -> dict[str, Any]:
        state: dict[str, Any] = {
            "version": STATE_VERSION,
            "config_fingerprint": self.fingerprint,
            "last_completed_date": None,
            "last_incremental_date": self.config.end_date.isoformat(),
            "next_ids": {entity: 1 for entity in ENTITY_COLUMNS},
            "queue": [],
            "next_sequence": 0,
            "known_id_max": {entity: 0 for entity in ENTITY_COLUMNS},
            "initial_rows": {entity: [] for entity in ENTITY_COLUMNS},
            "catalog": {},
            "customers": {},
            "available_customer_ids": [],
            "orders_scheduled": 0,
            "orders": {},
            "payments": {},
            "refunds": {},
            "returns": {},
            "restocked_return_item_ids": [],
            "active_reservations": {},
            "active_reserved": {},
            "waiting_orders": [],
            "on_hand": {},
        }
        self.state = state
        warehouses, products, assortments = catalog.generate_catalog(
            self.config, self._allocate, _format_timestamp, self._rng
        )
        self.state["catalog"] = {
            "warehouses": {str(row["warehouse_id"]): row for row in warehouses},
            "products": {str(row["product_id"]): row for row in products},
            "assortments": assortments,
        }
        for row in warehouses:
            self.state["initial_rows"]["warehouses"].append(row)
        for row in products:
            self.state["initial_rows"]["products"].append(row)

        first_event = _local_datetime(self.config.start_date)
        self._schedule(first_event, "opening_stock", {})

        total_days = (self.config.end_date - self.config.start_date).days + 1
        for day_index in range(total_days):
            day = self.config.start_date + timedelta(days=day_index)
            customers_for_day = self._day_count(
                self.config.customer_count, day_index, total_days
            )
            orders_for_day = self._day_count(self.config.order_count, day_index, total_days)
            self._schedule(
                _local_datetime(day),
                "generate_day",
                {
                    "day": day.isoformat(),
                    "customer_count": customers_for_day,
                    "order_count": orders_for_day,
                    "incremental": False,
                },
            )
        self._schedule(
            _local_datetime(self.config.start_date, 4),
            "replenishment",
            {"day": self.config.start_date.isoformat()},
        )
        state["queue"] = [list(event) for event in self.queue]
        return state

    def _check_state_compatibility(self) -> None:
        if self.state.get("version") != STATE_VERSION:
            raise ValueError("Unsupported synthetic generator state version")
        if self.state.get("config_fingerprint") != self.fingerprint:
            raise ValueError(
                "Saved state uses a different configuration; use a new output directory "
                "for a new generation lineage."
            )

    def _allocate(self, entity: str) -> int:
        identifier = self.state["next_ids"][entity]
        self.state["next_ids"][entity] += 1
        return identifier

    def _rng(self, *parts: object) -> random.Random:
        return _stable_random(self.config.seed, *parts)

    def _schedule(self, at: datetime, kind: str, payload: dict[str, Any]) -> None:
        sequence = self.state["next_sequence"]
        self.state["next_sequence"] += 1
        heapq.heappush(self.queue, (_timestamp_key(at), sequence, kind, payload))

    def _emit(self, entity: str, row: dict[str, Any]) -> None:
        key = PRIMARY_KEYS[entity]
        self.current_records.setdefault(entity, {})[int(row[key])] = row

    def _emit_tracking_event(
        self,
        row: dict[str, Any],
        occurred_at: datetime,
        anomaly_key: str,
    ) -> None:
        is_late = selected(
            self.config.anomalies, self.config.seed, "late_arriving_updates", anomaly_key
        )
        is_duplicate = selected(
            self.config.anomalies, self.config.seed, "duplicate_events", anomaly_key
        )
        if is_late:
            emitted_at = _add_local_days(occurred_at, 1)
            row["created_at"] = _format_timestamp(emitted_at)
            anomaly_records = [
                describe(
                    "late_arriving_updates",
                    "shipment_events",
                    row["shipment_event_id"],
                    "Tracking event emitted one Warsaw day after occurrence",
                )
            ]
            duplicate = None
            if is_duplicate:
                duplicate = dict(row)
                duplicate["shipment_event_id"] = self._allocate("shipment_events")
                anomaly_records.append(
                    describe(
                        "duplicate_events",
                        "shipment_events",
                        duplicate["shipment_event_id"],
                        f"Duplicate content of event {row['shipment_event_id']}",
                        related_source_id=row["shipment_event_id"],
                    )
                )
            self._schedule(
                emitted_at,
                "emit_late_row",
                {
                    "entity": "shipment_events",
                    "row": row,
                    "duplicate": duplicate,
                    "anomalies": anomaly_records,
                },
            )
            return
        self._emit("shipment_events", row)
        if is_duplicate:
            duplicate = dict(row)
            duplicate["shipment_event_id"] = self._allocate("shipment_events")
            self._emit("shipment_events", duplicate)
            self.current_anomalies.append(
                describe(
                    "duplicate_events",
                    "shipment_events",
                    duplicate["shipment_event_id"],
                    f"Duplicate content of event {row['shipment_event_id']}",
                    related_source_id=row["shipment_event_id"],
                )
            )

    def _record_movement(
        self,
        *,
        warehouse_id: int,
        product_id: int,
        movement_type: str,
        quantity_change: int,
        reference_type: str | None,
        reference_id: int | None,
        occurred_at: datetime,
        key: str,
    ) -> None:
        row = inventory.movement(
            movement_id=self._allocate("inventory_movements"),
            warehouse_id=warehouse_id,
            product_id=product_id,
            movement_type=movement_type,
            quantity_change=quantity_change,
            reference_type=reference_type,
            reference_id=reference_id,
            occurred_at=_format_timestamp(occurred_at),
            created_at=_format_timestamp(occurred_at),
        )
        balance_key = f"{warehouse_id}:{product_id}"
        self.state["on_hand"][balance_key] = (
            self.state["on_hand"].get(balance_key, 0) + quantity_change
        )
        if selected(
            self.config.anomalies, self.config.seed, "late_arriving_updates", key
        ):
            emitted_at = _add_local_days(occurred_at, 1)
            row["created_at"] = _format_timestamp(emitted_at)
            self._schedule(
                emitted_at,
                "emit_late_row",
                {
                    "entity": "inventory_movements",
                    "row": row,
                    "anomalies": [
                        describe(
                            "late_arriving_updates",
                            "inventory_movements",
                            row["movement_id"],
                            "Movement emitted one Warsaw day after occurrence",
                        )
                    ],
                },
            )
        else:
            self._emit("inventory_movements", row)

    def _day_count(self, total: int, index: int, days: int) -> int:
        return ((index + 1) * total // days) - (index * total // days)

    def _handle_generate_day(self, payload: dict[str, Any]) -> None:
        day = date.fromisoformat(payload["day"])
        customer_count = payload["customer_count"]
        order_count = payload["order_count"]

        for _ in range(customer_count):
            customer_id = self._allocate("customers")
            rng = self._rng("customer-time", customer_id)
            created_at = _local_datetime(day, rng.randint(8, 18), rng.randint(0, 59))
            row = catalog.generate_customer(
                customer_id, _format_timestamp(created_at), self.config.seed
            )
            self.state["customers"][str(customer_id)] = row
            self._schedule(created_at, "customer_created", {"customer_id": customer_id})

        total_items = self.config.order_item_count
        order_base, order_remainder = divmod(total_items, max(1, self.config.order_count))
        for _ in range(order_count):
            self.state["orders_scheduled"] += 1
            order_index = self.state["orders_scheduled"]
            order_id = self._allocate("orders")
            if payload["incremental"]:
                item_count = max(1, order_base)
            else:
                item_count = order_base + (1 if order_index <= order_remainder else 0)
            rng = self._rng("order-time", order_index)
            created_at = _local_datetime(day, rng.randint(9, 21), rng.randint(0, 59))
            self._schedule(
                created_at,
                "order_created",
                {
                    "order_id": order_id,
                    "order_index": order_index,
                    "item_count": item_count,
                },
            )

    def _incremental_count(self, entity: str, day_index: int) -> int:
        history_days = (self.config.end_date - self.config.start_date).days + 1
        if entity == "orders":
            configured_rate = self.config.incremental_orders_per_day
            historical_total = self.config.order_count
        else:
            configured_rate = self.config.incremental_customers_per_day
            historical_total = self.config.customer_count
        rate = (
            configured_rate
            if configured_rate is not None
            else Decimal(historical_total) / Decimal(history_days)
        )
        current_total = (rate * Decimal(day_index + 1)).to_integral_value(
            rounding=ROUND_FLOOR
        )
        previous_total = (rate * Decimal(day_index)).to_integral_value(
            rounding=ROUND_FLOOR
        )
        return int(current_total - previous_total)

    def _schedule_incremental_day(self, day: date) -> None:
        if day <= self.config.end_date:
            return
        last_incremental = date.fromisoformat(self.state["last_incremental_date"])
        if day <= last_incremental:
            return
        day_index = (day - self.config.end_date).days - 1
        self._schedule(
            _local_datetime(day),
            "generate_day",
            {
                "day": day.isoformat(),
                "customer_count": self._incremental_count("customers", day_index),
                "order_count": self._incremental_count("orders", day_index),
                "incremental": True,
            },
        )
        self.state["last_incremental_date"] = day.isoformat()

    def _handle_opening_stock(self, at: datetime) -> None:
        for warehouse_id in sorted(int(key) for key in self.state["catalog"]["warehouses"]):
            for product_id in self.state["catalog"]["assortments"][str(warehouse_id)]:
                self._record_movement(
                    warehouse_id=warehouse_id,
                    product_id=product_id,
                    movement_type="inbound",
                    quantity_change=self.config.opening_stock_quantity,
                    reference_type="opening_stock",
                    reference_id=None,
                    occurred_at=at,
                    key=f"opening:{warehouse_id}:{product_id}",
                )

    def _handle_replenishment(self, at: datetime) -> None:
        for warehouse_id in sorted(int(key) for key in self.state["catalog"]["warehouses"]):
            assortment = self.state["catalog"]["assortments"][str(warehouse_id)]
            count = max(1, math.ceil(len(assortment) * float(self.config.replenishment_share)))
            rng = self._rng("replenishment", _format_timestamp(at), warehouse_id)
            products = sorted(rng.sample(assortment, min(count, len(assortment))))
            for product_id in products:
                self._record_movement(
                    warehouse_id=warehouse_id,
                    product_id=product_id,
                    movement_type="inbound",
                    quantity_change=self.config.replenishment_quantity,
                    reference_type="scheduled_replenishment",
                    reference_id=None,
                    occurred_at=at,
                    key=f"replenishment:{warehouse_id}:{product_id}:{_format_timestamp(at)}",
                )
        next_at = _add_local_days(at, self.config.replenishment_interval_days)
        self._schedule(next_at, "replenishment", {"day": next_at.astimezone(WARSAW).date().isoformat()})
        self._retry_waiting_orders(at)

    def _handle_customer_created(self, payload: dict[str, Any]) -> None:
        customer_id = payload["customer_id"]
        self._emit("customers", self.state["customers"][str(customer_id)])
        del self.state["customers"][str(customer_id)]
        self.state["available_customer_ids"].append(customer_id)

    def _handle_order_created(self, payload: dict[str, Any], at: datetime) -> None:
        order_id = payload["order_id"]
        order_index = payload["order_index"]
        item_count = payload["item_count"]
        rng = self._rng("order", order_index)
        warehouse_ids = sorted(int(key) for key in self.state["catalog"]["warehouses"])
        warehouse_id = rng.choice(warehouse_ids)
        assortment = self.state["catalog"]["assortments"][str(warehouse_id)]
        if item_count > len(assortment):
            product_ids = [rng.choice(assortment) for _ in range(item_count)]
        else:
            product_ids = rng.sample(assortment, item_count)
        products_by_id = self.state["catalog"]["products"]
        selected_products = [products_by_id[str(product_id)] for product_id in product_ids]

        if "guest" not in payload:
            payload["guest"] = (
                Decimal(str(rng.random())) < self.config.guest_order_rate
            )
        guest = payload["guest"]
        if not guest and not self.state["available_customer_ids"]:
            next_customer_at = None
            for customer in self.state["customers"].values():
                customer_created_at = datetime.fromisoformat(
                    customer["created_at"].replace("Z", "+00:00")
                )
                if (
                    customer_created_at >= at
                    and (
                        next_customer_at is None
                        or customer_created_at < next_customer_at
                    )
                ):
                    next_customer_at = customer_created_at
            if next_customer_at is None:
                next_customer_day = min(
                    (
                        _from_timestamp_key(event[0])
                        for event in self.queue
                        if event[2] == "generate_day"
                        and event[3]["customer_count"] > 0
                        and event[0] >= _timestamp_key(at)
                    ),
                    default=None,
                )
                next_customer_at = next_customer_day
            if next_customer_at is None:
                incremental_customer_rate = (
                    self.config.incremental_customers_per_day
                    if self.config.incremental_customers_per_day is not None
                    else Decimal(self.config.customer_count)
                    / Decimal((self.config.end_date - self.config.start_date).days + 1)
                )
                if incremental_customer_rate > 0:
                    next_customer_day = max(
                        at.astimezone(WARSAW).date() + timedelta(days=1),
                        self.config.end_date + timedelta(days=1),
                    )
                    next_customer_at = _local_datetime(next_customer_day)
            if next_customer_at is None:
                raise ValueError(
                    f"Registered order {order_id} cannot be created because no "
                    "customer is available or scheduled for creation."
                )
            self._schedule(next_customer_at, "order_created", payload)
            return

        customer_id: int | None = None
        if not guest and self.state["available_customer_ids"]:
            customer_id = rng.choice(self.state["available_customer_ids"])
        fake = Faker("pl_PL")
        fake.seed_instance(self.config.seed + order_index * 104729)
        item_ids = [self._allocate("order_items") for _ in range(item_count)]
        created_at = _format_timestamp(at)
        order_row, item_rows, history_rows = orders.create_order_rows(
            order_id=order_id,
            customer_id=customer_id,
            created_at=created_at,
            warehouse_id=warehouse_id,
            product_choices=selected_products,
            item_ids=item_ids,
            shipping_vat_rate=self.config.shipping_vat_rate,
            rng=rng,
            fake=fake,
        )
        history_rows[0]["order_status_history_id"] = self._allocate("order_status_history")
        gross = orders.order_gross(
            item_rows, order_row["shipping_fee_net"], order_row["shipping_vat_rate"]
        )
        self.state["orders"][str(order_id)] = {
            "order": order_row,
            "items": item_rows,
            "warehouse_id": warehouse_id,
            "gross_total": _money_text(gross),
            "attempt_count": 0,
            "successful_payment_id": None,
            "shipment_id": None,
            "return_id": None,
        }
        self._emit("orders", order_row)
        for item in item_rows:
            self._emit("order_items", item)
        self._emit("order_status_history", history_rows[0])

        self._schedule(at + timedelta(minutes=5), "confirm_order", {"order_id": order_id})
        self._schedule(at + timedelta(minutes=10), "payment_attempt", {"order_id": order_id})

    def _transition_order(self, order_id: int, next_status: str, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        changed_at = _format_timestamp(at)
        history = orders.apply_transition(
            context["order"],
            next_status,
            changed_at,
            self._allocate,
            context["successful_payment_id"] is not None,
        )
        self._emit("orders", context["order"])
        self._emit("order_status_history", history)

    def _handle_payment_attempt(self, order_id: int, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        context["attempt_count"] += 1
        attempt = context["attempt_count"]
        payment_id = self._allocate("payments")
        rng = self._rng("payment", order_id, attempt)
        row = payments.new_payment(
            payment_id,
            order_id,
            context["gross_total"],
            _format_timestamp(at),
            rng.choice(["card", "blik", "bank_transfer"]),
        )
        self.state["payments"][str(payment_id)] = row
        self._emit("payments", row)
        failed = attempt == 1 and selected(
            self.config.anomalies,
            self.config.seed,
            "failed_payment_attempts",
            str(order_id),
        )
        delay = timedelta(minutes=rng.randint(10, 45))
        self._schedule(
            at + delay,
            "payment_processed",
            {
                "order_id": order_id,
                "payment_id": payment_id,
                "attempt": attempt,
                "status": "failed" if failed else "succeeded",
            },
        )

    def _handle_payment_processed(self, payload: dict[str, Any], at: datetime) -> None:
        order_id = payload["order_id"]
        payment_id = payload["payment_id"]
        row = self.state["payments"][str(payment_id)]
        if row["payment_status"] != "pending":
            raise ValueError(f"Payment {payment_id} was processed more than once")
        row["payment_status"] = payload["status"]
        row["processed_at"] = _format_timestamp(at)
        row["updated_at"] = _format_timestamp(at)
        self._emit("payments", row)
        if payload["status"] == "succeeded":
            context = self.state["orders"][str(order_id)]
            if context["successful_payment_id"] is not None:
                raise ValueError(f"Order {order_id} already has a successful payment")
            context["successful_payment_id"] = payment_id
            self._schedule(at + timedelta(minutes=1), "reserve_order", {"order_id": order_id})
            return

        self.current_anomalies.append(
            describe(
                "failed_payment_attempts",
                "payments",
                payment_id,
                f"Payment attempt {payload['attempt']} failed and remains retryable",
            )
        )
        if payload["attempt"] < 2:
            self._schedule(
                at + timedelta(days=1),
                "payment_attempt",
                {"order_id": order_id},
            )
        del self.state["payments"][str(payment_id)]

    def _attempt_reservation(self, order_id: int, at: datetime) -> bool:
        context = self.state["orders"][str(order_id)]
        if context["order"]["order_status"] != "confirmed":
            return False
        if context["successful_payment_id"] is None:
            return False
        if context.get("reservations"):
            return True

        warehouse_id = context["warehouse_id"]
        required_by_product: dict[int, int] = {}
        for item in context["items"]:
            product_id = item["product_id"]
            required_by_product[product_id] = (
                required_by_product.get(product_id, 0) + item["quantity"]
            )
        shortage_by_product = {
            product_id: quantity
            - (
                self.state["on_hand"].get(f"{warehouse_id}:{product_id}", 0)
                - self.state["active_reserved"].get(f"{warehouse_id}:{product_id}", 0)
            )
            for product_id, quantity in required_by_product.items()
        }
        shortage_products = {
            product_id: shortage
            for product_id, shortage in shortage_by_product.items()
            if shortage > 0
        }
        inconsistent = bool(shortage_products) and selected(
            self.config.anomalies,
            self.config.seed,
            "reservation_inconsistencies",
            str(order_id),
        )
        if shortage_products and not inconsistent:
            if order_id not in self.state["waiting_orders"]:
                self.state["waiting_orders"].append(order_id)
            return False

        reservation_ids = [
            self._allocate("inventory_reservations") for _ in context["items"]
        ]
        rows = inventory.reserve(
            reservation_ids,
            order_id,
            warehouse_id,
            context["items"],
            _format_timestamp(at),
        )
        context["reservations"] = rows
        self.state["active_reservations"][str(order_id)] = rows
        for row in rows:
            key = f"{warehouse_id}:{row['product_id']}"
            self.state["active_reserved"][key] = (
                self.state["active_reserved"].get(key, 0) + row["quantity"]
            )
            self._emit("inventory_reservations", row)
        if order_id in self.state["waiting_orders"]:
            self.state["waiting_orders"].remove(order_id)
        if inconsistent:
            for row in rows:
                shortage = shortage_products.get(row["product_id"])
                if shortage is None:
                    continue
                self.current_anomalies.append(
                    describe(
                        "reservation_inconsistencies",
                        "inventory_reservations",
                        row["reservation_id"],
                        f"Reserved {row['quantity']} units with a {shortage}-unit "
                        "shortfall for this product and warehouse",
                    )
                )
        self._transition_order(order_id, "processing", at + timedelta(minutes=1))
        self._schedule(
            at + timedelta(minutes=10),
            "create_shipment",
            {"order_id": order_id},
        )
        return True

    def _retry_waiting_orders(self, at: datetime) -> None:
        for order_id in sorted(self.state["waiting_orders"]):
            self._attempt_reservation(order_id, at)

    def _handle_create_shipment(self, order_id: int, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        if context["order"]["order_status"] != "processing":
            return
        if context["successful_payment_id"] is None:
            raise ValueError(f"Order {order_id} cannot be shipped without a successful payment")
        if not self.state["active_reservations"].get(str(order_id)):
            raise ValueError(f"Order {order_id} cannot be shipped without an active reservation")
        if context["shipment_id"] is not None:
            raise ValueError(f"Order {order_id} already has a shipment")
        rng = self._rng("shipment", order_id)
        dispatch_at = at + timedelta(hours=rng.randint(1, 4))
        promised_at = _add_local_days(dispatch_at, rng.randint(2, 4))
        shipment_id = self._allocate("shipments")
        carriers = ["InPost", "DPD", "DHL", "Poczta Polska"]
        row = fulfillment.new_shipment(
            shipment_id,
            order_id,
            context["warehouse_id"],
            rng.choice(carriers),
            f"TRK-{shipment_id:012d}",
            _format_timestamp(promised_at),
            _format_timestamp(at),
        )
        context["shipment_id"] = shipment_id
        context["shipment"] = row
        self._emit("shipments", row)
        self._schedule(at + timedelta(minutes=30), "shipment_labelled", {"order_id": order_id})
        self._schedule(dispatch_at, "shipment_dispatched", {"order_id": order_id})
        out_for_delivery_at = _add_local_days(promised_at, 0) - timedelta(hours=4)
        self._schedule(
            out_for_delivery_at,
            "shipment_out_for_delivery",
            {"order_id": order_id},
        )
        delay_days = rng.randint(0, 2)
        delayed = selected(
            self.config.anomalies, self.config.seed, "delayed_shipments", str(order_id)
        )
        if delayed:
            delay_days += rng.randint(2, 5)
        delivery_at = _add_local_days(promised_at, delay_days)
        if delayed:
            self.current_anomalies.append(
                describe(
                    "delayed_shipments",
                    "shipments",
                    shipment_id,
                    f"Delivery scheduled for {_format_timestamp(delivery_at)}, after "
                    f"the original promise {_format_timestamp(promised_at)}",
                )
            )
        self._schedule(delivery_at, "shipment_delivered", {"order_id": order_id})

    def _shipment_event(
        self, shipment_id: int, status: str, at: datetime, location: str | None
    ) -> None:
        row = fulfillment.new_shipment_event(
            self._allocate("shipment_events"),
            shipment_id,
            status,
            location,
            _format_timestamp(at),
            _format_timestamp(at),
        )
        self._emit_tracking_event(row, at, f"{shipment_id}:{status}")

    def _handle_shipment_labelled(self, order_id: int, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        shipment = context.get("shipment")
        if shipment is None:
            shipment = self._shipment_for(order_id)
        fulfillment.apply_shipment_transition(
            shipment, "label_created", _format_timestamp(at)
        )
        self._emit("shipments", shipment)
        self._shipment_event(shipment["shipment_id"], "label_created", at, None)

    def _shipment_for(self, order_id: int) -> dict[str, Any]:
        context = self.state["orders"][str(order_id)]
        if "shipment" not in context:
            raise ValueError(f"Order {order_id} has no created shipment")
        return context["shipment"]

    def _handle_shipment_dispatched(self, order_id: int, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        shipment = self._shipment_for(order_id)
        if shipment["shipped_at"] is not None:
            raise ValueError(f"Shipment {shipment['shipment_id']} was dispatched twice")
        reservation_rows = self.state["active_reservations"].get(str(order_id))
        if not reservation_rows:
            raise ValueError(f"Shipment for order {order_id} has no active reservation")
        shipment["shipped_at"] = _format_timestamp(at)
        fulfillment.apply_shipment_transition(
            shipment, "in_transit", _format_timestamp(at)
        )
        self._emit("shipments", shipment)
        reservation_rows = inventory.update_reservations(
            reservation_rows, "fulfilled", _format_timestamp(at)
        )
        context["reservations"] = reservation_rows
        warehouse_id = context["warehouse_id"]
        for reservation in reservation_rows:
            key = f"{warehouse_id}:{reservation['product_id']}"
            self.state["active_reserved"][key] -= reservation["quantity"]
            if self.state["active_reserved"][key] == 0:
                del self.state["active_reserved"][key]
            self._emit("inventory_reservations", reservation)
        del self.state["active_reservations"][str(order_id)]

        quantities: dict[int, int] = {}
        for item in context["items"]:
            product_id = item["product_id"]
            quantities[product_id] = quantities.get(product_id, 0) + item["quantity"]
        for product_id, quantity in sorted(quantities.items()):
            self._record_movement(
                warehouse_id=warehouse_id,
                product_id=product_id,
                movement_type="outbound",
                quantity_change=-quantity,
                reference_type="order",
                reference_id=order_id,
                occurred_at=at,
                key=f"dispatch:{order_id}:{product_id}",
            )
        self._shipment_event(shipment["shipment_id"], "in_transit", at, shipment["carrier"])
        self._transition_order(order_id, "shipped", at)

    def _handle_shipment_out_for_delivery(self, order_id: int, at: datetime) -> None:
        shipment = self._shipment_for(order_id)
        if shipment["shipment_status"] != "in_transit":
            return
        fulfillment.apply_shipment_transition(
            shipment, "out_for_delivery", _format_timestamp(at)
        )
        self._emit("shipments", shipment)
        self._shipment_event(shipment["shipment_id"], "out_for_delivery", at, shipment["carrier"])

    def _handle_shipment_delivered(self, order_id: int, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        shipment = self._shipment_for(order_id)
        if shipment["shipment_status"] not in {"out_for_delivery", "delivery_failed"}:
            return
        shipment["delivered_at"] = _format_timestamp(at)
        fulfillment.apply_shipment_transition(
            shipment, "delivered", _format_timestamp(at)
        )
        self._emit("shipments", shipment)
        self._shipment_event(shipment["shipment_id"], "delivered", at, shipment["carrier"])
        self._transition_order(order_id, "delivered", at)
        partial_return_selected = selected(
            self.config.anomalies, self.config.seed, "partial_returns", str(order_id)
        ) and sum(item["quantity"] for item in context["items"]) > 1
        if partial_return_selected:
            self._schedule(
                _add_local_days(at, 2),
                "return_requested",
                {"order_id": order_id},
            )
        else:
            del self.state["orders"][str(order_id)]

    def _handle_shipment_delivery_failed(self, order_id: int, at: datetime) -> None:
        shipment = self._shipment_for(order_id)
        if shipment["shipment_status"] not in {"in_transit", "out_for_delivery"}:
            return
        fulfillment.apply_shipment_transition(
            shipment, "delivery_failed", _format_timestamp(at)
        )
        self._emit("shipments", shipment)
        self._shipment_event(
            shipment["shipment_id"], "delivery_failed", at, shipment["carrier"]
        )

    def _handle_shipment_returned(self, order_id: int, at: datetime) -> None:
        shipment = self._shipment_for(order_id)
        if shipment["shipment_status"] not in {"in_transit", "delivery_failed"}:
            return
        fulfillment.apply_shipment_transition(
            shipment, "returned_to_sender", _format_timestamp(at)
        )
        self._emit("shipments", shipment)
        self._shipment_event(
            shipment["shipment_id"], "returned_to_sender", at, shipment["carrier"]
        )

    def _handle_shipment_cancelled(self, order_id: int, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        shipment = self._shipment_for(order_id)
        if shipment["shipment_status"] not in {"created", "label_created"}:
            raise ValueError(
                f"Shipment {shipment['shipment_id']} cannot be cancelled after dispatch"
            )
        fulfillment.apply_shipment_transition(
            shipment, "cancelled", _format_timestamp(at)
        )
        self._emit("shipments", shipment)
        self._shipment_event(shipment["shipment_id"], "cancelled", at, None)

        reservation_rows = self.state["active_reservations"].pop(str(order_id), None)
        if reservation_rows:
            reservation_rows = inventory.update_reservations(
                reservation_rows, "released", _format_timestamp(at)
            )
            context["reservations"] = reservation_rows
            warehouse_id = context["warehouse_id"]
            for reservation in reservation_rows:
                key = f"{warehouse_id}:{reservation['product_id']}"
                self.state["active_reserved"][key] -= reservation["quantity"]
                if self.state["active_reserved"][key] == 0:
                    del self.state["active_reserved"][key]
                self._emit("inventory_reservations", reservation)
        if context["order"]["order_status"] in {"confirmed", "processing"}:
            self._transition_order(order_id, "cancelled", at)

    def _handle_return_requested(self, order_id: int, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        if context["return_id"] is not None:
            return
        return_id = self._allocate("returns")
        rng = self._rng("return", order_id)
        reason = rng.choice(
            ["changed_mind", "wrong_product", "damaged", "not_as_described", "other"]
        )
        row = returns.new_return(return_id, order_id, _format_timestamp(at), reason)
        context["return_id"] = return_id
        context["return"] = row
        self.state.setdefault("returns", {})[str(return_id)] = row
        candidate_items = context["items"]
        selected_item = rng.choice(candidate_items)
        total_quantity = sum(item["quantity"] for item in candidate_items)
        maximum_return_quantity = min(selected_item["quantity"], total_quantity - 1)
        if maximum_return_quantity < 1:
            raise ValueError("A partial return requires more than one purchased unit")
        return_quantity = rng.randint(1, maximum_return_quantity)
        selected_items = [(selected_item, return_quantity)]
        return_item_rows: list[dict[str, Any]] = []
        for item, quantity in selected_items:
            condition = rng.choice(["unopened", "opened", "damaged"])
            return_item = returns.new_return_item(
                self._allocate("return_items"),
                return_id,
                item["order_item_id"],
                quantity,
                condition,
                _format_timestamp(at),
            )
            return_item_rows.append(return_item)
            self._emit("return_items", return_item)
        context["return_items"] = return_item_rows
        self._emit("returns", row)
        self.current_anomalies.append(
            describe(
                "partial_returns",
                "returns",
                return_id,
                f"Returned {return_quantity} of {total_quantity} purchased units",
            )
        )
        self._schedule(at + timedelta(days=1), "return_approved", {"order_id": order_id})
        payment_id = context["successful_payment_id"]
        if payment_id is not None:
            refund_rng = self._rng("return-refund", order_id)
            if refund_rng.random() < 0.5:
                payment = self.state["payments"].get(str(payment_id))
                if payment is None or payment["payment_status"] != "succeeded":
                    raise ValueError(f"Refund has no successful payment {payment_id}")
                refund_amount = _return_items_gross(return_item_rows, candidate_items)
                payment_amount = Decimal(payment["amount_gross"])
                if refund_amount <= 0 or refund_amount > payment_amount:
                    raise ValueError(
                        f"Return refund amount {refund_amount} is outside the refundable "
                        f"amount for payment {payment_id}"
                    )
                self._schedule(
                    at + timedelta(days=4),
                    "refund_requested",
                    {
                        "order_id": order_id,
                        "return_id": return_id,
                        "payment_id": payment_id,
                        "amount_gross": _money_text(refund_amount),
                    },
                )

    def _handle_return_approved(self, order_id: int, at: datetime) -> None:
        self._transition_return(order_id, "approved", at)
        self._schedule(at + timedelta(days=1), "return_received", {"order_id": order_id})

    def _transition_return(self, order_id: int, status: str, at: datetime) -> None:
        row = self.state["orders"][str(order_id)]["return"]
        returns.transition(row, status, _format_timestamp(at))
        self.state.setdefault("returns", {})[str(row["return_id"])] = row
        self._emit("returns", row)

    def _handle_return_received(self, order_id: int, at: datetime) -> None:
        self._transition_return(order_id, "received", at)
        self._schedule(at + timedelta(days=1), "return_inspected", {"order_id": order_id})

    def _handle_return_inspected(self, order_id: int, at: datetime) -> None:
        context = self.state["orders"][str(order_id)]
        self._transition_return(order_id, "inspected", at)
        for item in context["return_items"]:
            accepted = item["item_condition"] != "damaged"
            item["inspection_status"] = "accepted" if accepted else "rejected"
            item["restockable"] = item["item_condition"] == "unopened"
            item["updated_at"] = _format_timestamp(at)
            self._emit("return_items", item)
            if accepted and item["restockable"]:
                self._schedule(
                    at,
                    "return_restock",
                    {
                        "order_id": order_id,
                        "return_item_id": item["return_item_id"],
                    },
                )
        self._schedule(at + timedelta(minutes=1), "return_completed", {"order_id": order_id})

    def _handle_return_restock(self, payload: dict[str, Any], at: datetime) -> None:
        return_item_id = payload["return_item_id"]
        restocked_ids = self.state.setdefault("restocked_return_item_ids", [])
        if return_item_id in restocked_ids:
            return
        context = self.state["orders"][str(payload["order_id"])]
        return_item = next(
            item
            for item in context["return_items"]
            if item["return_item_id"] == return_item_id
        )
        if (
            return_item["inspection_status"] != "accepted"
            or not return_item["restockable"]
        ):
            raise ValueError(f"Return item {return_item_id} is not eligible for restocking")
        source_item = next(
            item
            for item in context["items"]
            if item["order_item_id"] == return_item["order_item_id"]
        )
        self._record_movement(
            warehouse_id=context["warehouse_id"],
            product_id=source_item["product_id"],
            movement_type="inbound",
            quantity_change=return_item["quantity"],
            reference_type="return",
            reference_id=return_item_id,
            occurred_at=at,
            key=f"return-restock:{return_item_id}",
        )
        restocked_ids.append(return_item_id)

    def _handle_return_completed(self, order_id: int, at: datetime) -> None:
        self._transition_return(order_id, "completed", at)
        del self.state["orders"][str(order_id)]

    def _handle_refund_requested(self, payload: dict[str, Any], at: datetime) -> None:
        payment = self.state["payments"].get(str(payload["payment_id"]))
        if payment is None or payment["payment_status"] != "succeeded":
            raise ValueError(f"Refund has no successful payment {payload['payment_id']}")
        return_id = payload["return_id"]
        if return_id is not None:
            return_row = self.state.get("returns", {}).get(str(return_id))
            if return_row is None:
                return_row = next(
                    (
                        context.get("return")
                        for context in self.state["orders"].values()
                        if context.get("return_id") == return_id
                    ),
                    None,
                )
            if return_row is None or return_row["order_id"] != payment["order_id"]:
                raise ValueError(
                    f"Refund references an unknown or mismatched return {return_id}"
                )
        refund_id = self._allocate("refunds")
        row = payments.new_refund(
            refund_id,
            payload["payment_id"],
            return_id,
            payload["amount_gross"],
            _format_timestamp(at),
        )
        self.state.setdefault("refunds", {})[str(refund_id)] = row
        self._emit("refunds", row)
        self._schedule(
            at + timedelta(hours=1),
            "refund_processed",
            {"refund_id": refund_id, "status": "succeeded"},
        )

    def _handle_refund_processed(self, payload: dict[str, Any], at: datetime) -> None:
        row = self.state["refunds"][str(payload["refund_id"])]
        payment = self.state["payments"].get(str(row["payment_id"]))
        if payment is None or payment["payment_status"] != "succeeded":
            raise ValueError(f"Refund {row['refund_id']} has no successful payment")
        payments.process_refund(
            row,
            payload["status"],
            _format_timestamp(at),
            payment["amount_gross"],
            list(self.state["refunds"].values()),
        )
        self._emit("refunds", row)

    def _process_event(
        self, kind: str, payload: dict[str, Any], at: datetime
    ) -> None:
        if kind == "generate_day":
            self._handle_generate_day(payload)
        elif kind == "opening_stock":
            self._handle_opening_stock(at)
        elif kind == "replenishment":
            self._handle_replenishment(at)
        elif kind == "customer_created":
            self._handle_customer_created(payload)
        elif kind == "order_created":
            self._handle_order_created(payload, at)
        elif kind == "confirm_order":
            self._transition_order(payload["order_id"], "confirmed", at)
        elif kind == "payment_attempt":
            self._handle_payment_attempt(payload["order_id"], at)
        elif kind == "payment_processed":
            self._handle_payment_processed(payload, at)
        elif kind == "reserve_order":
            self._attempt_reservation(payload["order_id"], at)
        elif kind == "create_shipment":
            self._handle_create_shipment(payload["order_id"], at)
        elif kind == "shipment_labelled":
            self._handle_shipment_labelled(payload["order_id"], at)
        elif kind == "shipment_dispatched":
            self._handle_shipment_dispatched(payload["order_id"], at)
        elif kind == "shipment_out_for_delivery":
            self._handle_shipment_out_for_delivery(payload["order_id"], at)
        elif kind == "shipment_delivered":
            self._handle_shipment_delivered(payload["order_id"], at)
        elif kind == "shipment_delivery_failed":
            self._handle_shipment_delivery_failed(payload["order_id"], at)
        elif kind == "shipment_returned":
            self._handle_shipment_returned(payload["order_id"], at)
        elif kind == "shipment_cancelled":
            self._handle_shipment_cancelled(payload["order_id"], at)
        elif kind == "return_requested":
            self._handle_return_requested(payload["order_id"], at)
        elif kind == "return_approved":
            self._handle_return_approved(payload["order_id"], at)
        elif kind == "return_received":
            self._handle_return_received(payload["order_id"], at)
        elif kind == "return_inspected":
            self._handle_return_inspected(payload["order_id"], at)
        elif kind == "return_restock":
            self._handle_return_restock(payload, at)
        elif kind == "return_completed":
            self._handle_return_completed(payload["order_id"], at)
        elif kind == "refund_requested":
            self._handle_refund_requested(payload, at)
        elif kind == "refund_processed":
            self._handle_refund_processed(payload, at)
        elif kind == "emit_late_row":
            self._emit(payload["entity"], payload["row"])
            if payload.get("duplicate") is not None:
                self._emit(payload["entity"], payload["duplicate"])
            self.current_late_arrival_count += 1
            self.current_anomalies.extend(payload["anomalies"])
        else:
            raise ValueError(f"Unknown scheduled generator event: {kind}")

    def _initialize_day(self, day: date) -> None:
        if day == self.config.start_date:
            for entity, rows in self.state["initial_rows"].items():
                for row in rows:
                    self._emit(entity, row)
            self.state["initial_rows"] = {entity: [] for entity in ENTITY_COLUMNS}

    def run(self, target_date: date) -> list[Path]:
        """Generate through the inclusive Warsaw target day and return committed batch paths."""
        if target_date < self.config.start_date:
            raise ValueError("target_date must be on or after start_date")
        last_completed = self.state["last_completed_date"]
        first_day = (
            self.config.start_date
            if last_completed is None
            else date.fromisoformat(last_completed) + timedelta(days=1)
        )
        if last_completed is not None and target_date == date.fromisoformat(last_completed):
            batch_path = self.output_dir / "batches" / last_completed
            verify_batch(batch_path, self.fingerprint)
            return []
        if target_date < first_day:
            raise ValueError(
                f"target_date {target_date} precedes the next ungenerated day {first_day}"
            )

        batch_paths: list[Path] = []
        day = first_day
        while day <= target_date:
            self.current_records = {}
            self.current_anomalies = []
            self.current_late_arrival_count = 0
            self._schedule_incremental_day(day)
            self._initialize_day(day)
            cutoff = _local_datetime(day + timedelta(days=1)).astimezone(UTC)
            cutoff_key = _timestamp_key(cutoff)
            while self.queue and self.queue[0][0] < cutoff_key:
                timestamp_key, _, kind, payload = heapq.heappop(self.queue)
                at = _from_timestamp_key(timestamp_key)
                self._process_event(kind, payload, at)

            rows = {
                entity: list(self.current_records.get(entity, {}).values())
                for entity in ENTITY_COLUMNS
            }
            validate_batch(rows, self.known_id_max)
            for entity, entity_rows in rows.items():
                key = PRIMARY_KEYS[entity]
                if entity_rows:
                    maximum = max(row[key] for row in entity_rows)
                    self.known_id_max[entity] = max(self.known_id_max[entity], maximum)
            self.state["known_id_max"] = self.known_id_max

            path = self.output_dir / "batches" / day.isoformat()
            if path.exists() and (path / "manifest.json").exists():
                verify_batch(path, self.fingerprint)
            else:
                path = write_batch(
                    self.output_dir,
                    day.isoformat(),
                    self.current_records,
                    config_fingerprint=self.fingerprint,
                    anomalies=self.current_anomalies,
                    late_arrival_count=self.current_late_arrival_count,
                )
            self.state["last_completed_date"] = day.isoformat()
            self.state["queue"] = [list(event) for event in self.queue]
            save_state(self.state_path, self.state)
            batch_paths.append(path)
            day += timedelta(days=1)
        return batch_paths
