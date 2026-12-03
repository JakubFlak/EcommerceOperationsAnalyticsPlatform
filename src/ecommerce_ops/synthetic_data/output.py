"""Atomic, checksummed CSV batches and JSON manifests."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


ENTITY_COLUMNS: dict[str, tuple[str, ...]] = {
    "customers": (
        "customer_id", "first_name", "last_name", "email", "phone", "city",
        "postal_code", "customer_type", "company_name", "tax_id", "created_at",
        "updated_at",
    ),
    "products": (
        "product_id", "sku", "product_name", "category", "brand", "unit_price_net",
        "vat_rate", "is_active", "created_at", "updated_at",
    ),
    "warehouses": ("warehouse_id", "warehouse_name", "city", "is_active", "created_at"),
    "orders": (
        "order_id", "customer_id", "created_at", "order_status", "shipping_city",
        "shipping_postal_code", "shipping_address", "shipping_fee_net",
        "shipping_vat_rate", "cancelled_at", "completed_at", "updated_at",
    ),
    "order_items": (
        "order_item_id", "order_id", "product_id", "quantity", "unit_price_net",
        "vat_rate", "discount_amount_net", "created_at", "updated_at",
    ),
    "order_status_history": (
        "order_status_history_id", "order_id", "order_status", "changed_at",
    ),
    "payments": (
        "payment_id", "order_id", "payment_method", "amount_gross", "payment_status",
        "provider_reference", "created_at", "processed_at", "updated_at",
    ),
    "refunds": (
        "refund_id", "payment_id", "return_id", "amount_gross", "refund_status",
        "reason", "requested_at", "processed_at", "updated_at",
    ),
    "inventory_movements": (
        "movement_id", "warehouse_id", "product_id", "movement_type",
        "quantity_change", "reference_type", "reference_id", "occurred_at", "created_at",
    ),
    "inventory_reservations": (
        "reservation_id", "order_id", "warehouse_id", "product_id", "quantity",
        "reservation_status", "created_at", "updated_at", "released_at",
    ),
    "shipments": (
        "shipment_id", "order_id", "warehouse_id", "carrier", "tracking_number",
        "shipment_status", "promised_delivery_at", "shipped_at", "delivered_at",
        "created_at", "updated_at",
    ),
    "shipment_events": (
        "shipment_event_id", "shipment_id", "event_type", "event_description",
        "event_location", "occurred_at", "created_at",
    ),
    "returns": (
        "return_id", "order_id", "return_status", "return_reason", "requested_at",
        "received_at", "completed_at", "created_at", "updated_at",
    ),
    "return_items": (
        "return_item_id", "return_id", "order_item_id", "quantity", "item_condition",
        "restockable", "inspection_status", "created_at", "updated_at",
    ),
}

PRIMARY_KEYS = {
    "customers": "customer_id",
    "products": "product_id",
    "warehouses": "warehouse_id",
    "orders": "order_id",
    "order_items": "order_item_id",
    "order_status_history": "order_status_history_id",
    "payments": "payment_id",
    "refunds": "refund_id",
    "inventory_movements": "movement_id",
    "inventory_reservations": "reservation_id",
    "shipments": "shipment_id",
    "shipment_events": "shipment_event_id",
    "returns": "return_id",
    "return_items": "return_item_id",
}


def _csv_value(value: Any) -> str:
    if value is None:
        return r"\N"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_batch(
    output_dir: Path,
    batch_date: str,
    records: dict[str, dict[str, dict[str, Any]]],
    *,
    config_fingerprint: str,
    anomalies: list[dict[str, Any]],
    late_arrival_count: int,
) -> Path:
    destination = output_dir / "batches" / batch_date
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {}

    for entity, columns in ENTITY_COLUMNS.items():
        file_name = f"{entity}.csv"
        final_path = destination / file_name
        fd, temporary_name = tempfile.mkstemp(prefix=f".{file_name}.", dir=destination)
        try:
            with os.fdopen(fd, "w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(
                    stream,
                    fieldnames=columns,
                    extrasaction="raise",
                    lineterminator="\n",
                )
                writer.writeheader()
                rows = sorted(
                    records.get(entity, {}).values(),
                    key=lambda row: row[PRIMARY_KEYS[entity]],
                )
                for row in rows:
                    writer.writerow({column: _csv_value(row.get(column)) for column in columns})
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_name, final_path)
        except Exception:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
            raise
        files[file_name] = {
            "rows": len(records.get(entity, {})),
            "sha256": _sha256(final_path),
        }

    anomaly_path = destination / "anomalies.json"
    _write_json_atomic(anomaly_path, anomalies)
    files["anomalies.json"] = {
        "rows": len(anomalies),
        "sha256": _sha256(anomaly_path),
    }
    manifest = {
        "batch_date": batch_date,
        "config_fingerprint": config_fingerprint,
        "late_arrival_count": late_arrival_count,
        "row_counts": {entity: data["rows"] for entity, data in files.items()},
        "files": files,
    }
    _write_json_atomic(destination / "manifest.json", manifest)
    return destination


def verify_batch(path: Path, expected_fingerprint: str) -> None:
    manifest_path = path / "manifest.json"
    if not manifest_path.exists():
        raise ValueError(f"Incomplete batch directory found: {path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid batch manifest: {manifest_path}") from exc
    if not isinstance(manifest, dict):
        raise ValueError(f"Invalid batch manifest: {manifest_path}")
    if manifest.get("config_fingerprint") != expected_fingerprint:
        raise ValueError(f"Batch configuration does not match: {path}")
    if manifest.get("batch_date") != path.name:
        raise ValueError(f"Batch date does not match directory: {path}")

    expected_files = {f"{entity}.csv" for entity in ENTITY_COLUMNS}
    expected_files.add("anomalies.json")
    files = manifest.get("files")
    row_counts = manifest.get("row_counts")
    if not isinstance(files, dict) or set(files) != expected_files:
        raise ValueError(f"Batch manifest has an incomplete file set: {path}")
    if not isinstance(row_counts, dict) or set(row_counts) != expected_files:
        raise ValueError(f"Batch manifest has an inconsistent row-count set: {path}")

    for file_name in sorted(expected_files):
        metadata = files[file_name]
        if not isinstance(metadata, dict):
            raise ValueError(f"Invalid file metadata in batch manifest: {file_name}")
        expected_rows = metadata.get("rows")
        if (
            not isinstance(expected_rows, int)
            or isinstance(expected_rows, bool)
            or expected_rows < 0
            or not isinstance(row_counts[file_name], int)
            or isinstance(row_counts[file_name], bool)
            or row_counts[file_name] != expected_rows
        ):
            raise ValueError(f"Invalid row count in batch manifest: {file_name}")
        file_path = path / file_name
        if not file_path.is_file():
            raise ValueError(f"Batch checksum mismatch: {file_path}")
        if _sha256(file_path) != metadata.get("sha256"):
            raise ValueError(f"Batch checksum mismatch: {file_path}")

        if file_name == "anomalies.json":
            try:
                contents = json.loads(file_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"Invalid batch file: {file_path}") from exc
            if not isinstance(contents, list):
                raise ValueError(f"Invalid batch file: {file_path}")
            actual_rows = len(contents)
        else:
            entity = file_name[:-4]
            try:
                with file_path.open("r", newline="", encoding="utf-8") as stream:
                    reader = csv.reader(stream)
                    header = next(reader, None)
                    if header != list(ENTITY_COLUMNS[entity]):
                        raise ValueError(f"Invalid batch CSV header: {file_path}")
                    actual_rows = sum(1 for _ in reader)
            except (OSError, csv.Error) as exc:
                raise ValueError(f"Invalid batch file: {file_path}") from exc
        if actual_rows != expected_rows:
            raise ValueError(f"Batch row count mismatch: {file_path}")


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads((path / "manifest.json").read_text(encoding="utf-8"))


def save_state(path: Path, state: dict[str, Any]) -> None:
    _write_json_atomic(path, state)


def load_state(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    except Exception:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)
        raise
