"""Load verified daily CSV batches into the PostgreSQL Raw schema."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Sequence

import psycopg
from psycopg import sql

from ecommerce_ops.synthetic_data.output import ENTITY_COLUMNS, PRIMARY_KEYS


LOGGER = logging.getLogger(__name__)
_ADVISORY_LOCK_NAMESPACE = 1_162_828_112
_ADVISORY_LOCK_KEY = 0
_SHA256_PATTERN = re.compile(r"[0-9a-f]{64}\Z")
_INTEGER_PATTERN = re.compile(r"-?(?:0|[1-9][0-9]*)\Z")
_DECIMAL_PATTERN = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?\Z")
_TIMESTAMP_COLUMNS = {
    "created_at",
    "updated_at",
    "changed_at",
    "processed_at",
    "requested_at",
    "received_at",
    "completed_at",
    "cancelled_at",
    "released_at",
    "promised_delivery_at",
    "shipped_at",
    "delivered_at",
    "occurred_at",
}
_INTEGER_COLUMNS = {
    "customer_id",
    "product_id",
    "warehouse_id",
    "order_id",
    "order_item_id",
    "order_status_history_id",
    "payment_id",
    "refund_id",
    "movement_id",
    "quantity_change",
    "reservation_id",
    "quantity",
    "shipment_id",
    "shipment_event_id",
    "return_id",
    "return_item_id",
    "reference_id",
}
_DECIMAL_COLUMNS = {
    "unit_price_net",
    "vat_rate",
    "shipping_fee_net",
    "shipping_vat_rate",
    "discount_amount_net",
    "amount_gross",
}
_BOOLEAN_COLUMNS = {"is_active", "restockable"}
_REQUIRED_TEXT_COLUMNS: dict[str, set[str]] = {
    "customers": {"first_name", "last_name", "email", "customer_type"},
    "products": {"sku", "product_name", "category"},
    "warehouses": {"warehouse_name", "city"},
    "orders": {
        "order_status",
        "shipping_city",
        "shipping_postal_code",
        "shipping_address",
    },
    "order_items": set(),
    "order_status_history": {"order_status"},
    "payments": {"payment_method", "payment_status"},
    "inventory_movements": {"movement_type"},
    "inventory_reservations": {"reservation_status"},
    "shipments": {"carrier", "shipment_status"},
    "shipment_events": {"event_type"},
    "returns": {"return_status", "return_reason"},
    "return_items": {"item_condition", "inspection_status"},
    "refunds": {"refund_status"},
}
_NULLABLE_COLUMNS: dict[str, set[str]] = {
    "customers": {"phone", "city", "postal_code", "company_name", "tax_id"},
    "products": {"brand"},
    "warehouses": set(),
    "orders": {"customer_id", "cancelled_at", "completed_at"},
    "order_items": {"updated_at"},
    "order_status_history": set(),
    "payments": {"provider_reference", "processed_at", "updated_at"},
    "inventory_movements": {"reference_type", "reference_id"},
    "inventory_reservations": {"updated_at", "released_at"},
    "shipments": {
        "tracking_number",
        "promised_delivery_at",
        "shipped_at",
        "delivered_at",
        "updated_at",
    },
    "shipment_events": {"event_description", "event_location"},
    "returns": {"received_at", "completed_at", "updated_at"},
    "return_items": {"updated_at"},
    "refunds": {"return_id", "reason", "processed_at", "updated_at"},
}
_LOAD_ORDER = (
    "customers",
    "products",
    "warehouses",
    "orders",
    "order_items",
    "order_status_history",
    "payments",
    "inventory_movements",
    "inventory_reservations",
    "shipments",
    "shipment_events",
    "returns",
    "return_items",
    "refunds",
)
_UPSERT_ENTITIES = {
    "customers",
    "products",
    "warehouses",
    "orders",
    "payments",
    "refunds",
    "inventory_reservations",
    "shipments",
    "returns",
    "return_items",
}
_MANIFEST_KEYS = {
    "batch_date",
    "config_fingerprint",
    "late_arrival_count",
    "row_counts",
    "files",
}


class IngestionError(Exception):
    """Base error for rejected or failed ingestion operations."""


class BatchValidationError(IngestionError):
    """The batch does not meet the generated-input contract."""


class BatchConflictError(IngestionError):
    """The batch conflicts with previously ingested source data."""


@dataclass(frozen=True)
class ParsedBatch:
    batch_date: date
    manifest_sha256: str
    rows: dict[str, list[dict[str, Any]]]


@dataclass(frozen=True)
class IngestionResult:
    batch_date: date
    manifest_sha256: str
    status: str
    ingestion_batch_id: int | None
    row_counts: dict[str, int]


def _parse_integer(value: str, entity: str, column: str) -> int:
    if not _INTEGER_PATTERN.fullmatch(value):
        raise BatchValidationError(
            f"{entity}.{column} must be an integer, got {value!r}"
        )
    parsed = int(value)
    if column == "quantity" and parsed <= 0:
        raise BatchValidationError(f"{entity}.{column} must be positive")
    if column == "quantity_change" and parsed == 0:
        raise BatchValidationError(f"{entity}.{column} must not be zero")
    if column.endswith("_id") and parsed <= 0:
        raise BatchValidationError(f"{entity}.{column} must be positive")
    if not -(2**63) <= parsed < 2**63:
        raise BatchValidationError(f"{entity}.{column} exceeds BIGINT range")
    if column in {"quantity", "quantity_change"} and not -(2**31) <= parsed < 2**31:
        raise BatchValidationError(f"{entity}.{column} exceeds INTEGER range")
    return parsed


def _parse_decimal(value: str, entity: str, column: str) -> Decimal:
    if not _DECIMAL_PATTERN.fullmatch(value):
        raise BatchValidationError(
            f"{entity}.{column} must be a decimal value, got {value!r}"
        )
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise BatchValidationError(
            f"{entity}.{column} must be a decimal value, got {value!r}"
        ) from exc
    if not parsed.is_finite():
        raise BatchValidationError(f"{entity}.{column} must be finite")
    precision = 4 if column in {"vat_rate", "shipping_vat_rate"} else 12
    scale = 2
    if parsed.as_tuple().exponent < -scale or parsed.adjusted() >= precision - scale:
        raise BatchValidationError(
            f"{entity}.{column} exceeds NUMERIC({precision},{scale})"
        )
    return parsed


def _parse_timestamp(value: str, entity: str, column: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise BatchValidationError(
            f"{entity}.{column} must be an ISO-8601 timestamp, got {value!r}"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise BatchValidationError(
            f"{entity}.{column} must be a timezone-aware UTC timestamp"
        )
    return parsed.astimezone(timezone.utc)


def _parse_field(entity: str, column: str, value: str) -> Any:
    if column in _INTEGER_COLUMNS:
        return _parse_integer(value, entity, column)
    if column in _DECIMAL_COLUMNS:
        return _parse_decimal(value, entity, column)
    if column in _BOOLEAN_COLUMNS:
        if value not in {"true", "false"}:
            raise BatchValidationError(
                f"{entity}.{column} must be 'true' or 'false', got {value!r}"
            )
        return value == "true"
    if column in _TIMESTAMP_COLUMNS:
        return _parse_timestamp(value, entity, column)
    return value


def _parse_csv(entity: str, file_bytes: bytes) -> list[dict[str, Any]]:
    file_name = f"{entity}.csv"
    try:
        text = file_bytes.decode("utf-8")
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        if reader.fieldnames != list(ENTITY_COLUMNS[entity]):
            raise BatchValidationError(f"{file_name} has an invalid header")

        parsed_rows: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        primary_key = PRIMARY_KEYS[entity]
        nullable_columns = _NULLABLE_COLUMNS[entity]
        for row_number, raw_row in enumerate(reader, start=2):
            if None in raw_row or any(value is None for value in raw_row.values()):
                raise BatchValidationError(
                    f"{file_name} row {row_number} has an invalid number of fields"
                )
            parsed_row: dict[str, Any] = {}
            for column in ENTITY_COLUMNS[entity]:
                value = raw_row[column]
                if value == r"\N":
                    if column not in nullable_columns:
                        raise BatchValidationError(
                            f"{file_name} row {row_number}: {column} is not nullable"
                        )
                    parsed_row[column] = None
                else:
                    if (
                        column in _REQUIRED_TEXT_COLUMNS[entity]
                        and not value.strip()
                    ):
                        raise BatchValidationError(
                            f"{file_name} row {row_number}: {column} must not be empty"
                        )
                    parsed_row[column] = _parse_field(entity, column, value)

            source_id = parsed_row[primary_key]
            if source_id in seen_ids:
                raise BatchValidationError(
                    f"{file_name} contains duplicate {primary_key}={source_id}"
                )
            seen_ids.add(source_id)
            parsed_rows.append(parsed_row)
        return parsed_rows
    except (csv.Error, UnicodeDecodeError) as exc:
        raise BatchValidationError(f"{file_name} is not valid UTF-8 CSV: {exc}") from exc


def _read_manifest(batch_dir: Path) -> tuple[dict[str, Any], bytes]:
    manifest_path = batch_dir / "manifest.json"
    try:
        raw_manifest = manifest_path.read_bytes()
    except OSError as exc:
        raise BatchValidationError(f"Cannot read {manifest_path}: {exc}") from exc
    try:
        manifest = json.loads(raw_manifest.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BatchValidationError(f"Invalid manifest {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict) or set(manifest) != _MANIFEST_KEYS:
        raise BatchValidationError("Manifest has an invalid structure")
    return manifest, raw_manifest


def preflight_batch(batch_dir: Path | str) -> ParsedBatch:
    """Verify a daily batch and parse its source CSV fields before database access."""
    directory = Path(batch_dir)
    if not directory.is_dir():
        raise BatchValidationError(f"Batch directory does not exist: {directory}")

    manifest, raw_manifest = _read_manifest(directory)
    batch_date_value = manifest["batch_date"]
    if not isinstance(batch_date_value, str):
        raise BatchValidationError("Manifest batch_date must be a string")
    try:
        batch_date = date.fromisoformat(batch_date_value)
    except ValueError as exc:
        raise BatchValidationError("Manifest batch_date must use YYYY-MM-DD") from exc
    if batch_date.isoformat() != batch_date_value or directory.name != batch_date_value:
        raise BatchValidationError(
            "Manifest batch_date must match the YYYY-MM-DD batch directory"
        )

    fingerprint = manifest["config_fingerprint"]
    if not isinstance(fingerprint, str) or not _SHA256_PATTERN.fullmatch(fingerprint):
        raise BatchValidationError("Manifest config_fingerprint must be a SHA-256 digest")
    late_arrival_count = manifest["late_arrival_count"]
    if (
        not isinstance(late_arrival_count, int)
        or isinstance(late_arrival_count, bool)
        or late_arrival_count < 0
    ):
        raise BatchValidationError("Manifest late_arrival_count must be a non-negative integer")

    expected_files = {f"{entity}.csv" for entity in ENTITY_COLUMNS}
    expected_files.add("anomalies.json")
    actual_files = {path.name for path in directory.iterdir() if path.is_file()}
    if actual_files != expected_files | {"manifest.json"}:
        raise BatchValidationError(
            f"Batch file set is invalid; expected {sorted(expected_files | {'manifest.json'})}"
        )

    file_metadata = manifest["files"]
    row_counts = manifest["row_counts"]
    if not isinstance(file_metadata, dict) or set(file_metadata) != expected_files:
        raise BatchValidationError("Manifest files do not match the expected batch files")
    if not isinstance(row_counts, dict) or set(row_counts) != expected_files:
        raise BatchValidationError("Manifest row_counts do not match the expected batch files")

    file_bytes: dict[str, bytes] = {}
    for file_name in sorted(expected_files):
        metadata = file_metadata[file_name]
        if not isinstance(metadata, dict) or set(metadata) != {"rows", "sha256"}:
            raise BatchValidationError(f"Manifest metadata is invalid for {file_name}")
        expected_rows = metadata["rows"]
        expected_hash = metadata["sha256"]
        row_count = row_counts[file_name]
        if (
            not isinstance(expected_rows, int)
            or isinstance(expected_rows, bool)
            or expected_rows < 0
            or not isinstance(row_count, int)
            or isinstance(row_count, bool)
            or row_count != expected_rows
        ):
            raise BatchValidationError(f"Manifest row count is invalid for {file_name}")
        if not isinstance(expected_hash, str) or not _SHA256_PATTERN.fullmatch(expected_hash):
            raise BatchValidationError(f"Manifest checksum is invalid for {file_name}")
        try:
            contents = (directory / file_name).read_bytes()
        except OSError as exc:
            raise BatchValidationError(f"Cannot read {file_name}: {exc}") from exc
        if hashlib.sha256(contents).hexdigest() != expected_hash:
            raise BatchValidationError(f"Checksum mismatch for {file_name}")
        file_bytes[file_name] = contents

    try:
        anomalies = json.loads(file_bytes["anomalies.json"].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BatchValidationError(f"Invalid anomalies.json: {exc}") from exc
    if not isinstance(anomalies, list):
        raise BatchValidationError("anomalies.json must contain a JSON list")
    if len(anomalies) != file_metadata["anomalies.json"]["rows"]:
        raise BatchValidationError("anomalies.json row count does not match the manifest")

    rows: dict[str, list[dict[str, Any]]] = {}
    for entity in ENTITY_COLUMNS:
        parsed_rows = _parse_csv(entity, file_bytes[f"{entity}.csv"])
        if len(parsed_rows) != file_metadata[f"{entity}.csv"]["rows"]:
            raise BatchValidationError(f"{entity}.csv row count does not match the manifest")
        rows[entity] = parsed_rows

    return ParsedBatch(
        batch_date=batch_date,
        manifest_sha256=hashlib.sha256(raw_manifest).hexdigest(),
        rows=rows,
    )


def _insert_statement(entity: str, upsert: bool) -> sql.Composed:
    source_columns = ENTITY_COLUMNS[entity]
    primary_key = PRIMARY_KEYS[entity]
    all_columns = (*source_columns, "ingestion_batch_id", "source_file_name", "ingested_at")
    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier("raw", entity),
        sql.SQL(", ").join(sql.Identifier(column) for column in all_columns),
        sql.SQL(", ").join(sql.Placeholder() for _ in all_columns),
    )
    if upsert:
        updates = tuple(column for column in source_columns if column != primary_key) + (
            "ingestion_batch_id",
            "source_file_name",
            "ingested_at",
        )
        statement += sql.SQL(" ON CONFLICT ({}) DO UPDATE SET {}").format(
            sql.Identifier(primary_key),
            sql.SQL(", ").join(
                sql.SQL("{} = EXCLUDED.{}").format(
                    sql.Identifier(column), sql.Identifier(column)
                )
                for column in updates
            ),
        )
    else:
        statement += sql.SQL(" ON CONFLICT ({}) DO NOTHING").format(
            sql.Identifier(primary_key)
        )
    return statement


def _payloads_equal(
    stored_payload: tuple[Any, ...], expected_payload: tuple[Any, ...]
) -> bool:
    if len(stored_payload) != len(expected_payload):
        return False

    for stored_value, expected_value in zip(stored_payload, expected_payload):
        if isinstance(stored_value, datetime) and isinstance(expected_value, datetime):
            stored_offset = stored_value.utcoffset()
            expected_offset = expected_value.utcoffset()
            if stored_offset is not None and expected_offset is not None:
                if stored_value.astimezone(timezone.utc) != expected_value.astimezone(
                    timezone.utc
                ):
                    return False
                continue
        if stored_value != expected_value:
            return False
    return True


def _load_entity(
    connection: psycopg.Connection[Any],
    entity: str,
    rows: list[dict[str, Any]],
    ingestion_batch_id: int,
    ingested_at: datetime,
) -> None:
    if not rows:
        return

    columns = ENTITY_COLUMNS[entity]
    source_file_name = f"{entity}.csv"
    parameters = [
        (
            *(row[column] for column in columns),
            ingestion_batch_id,
            source_file_name,
            ingested_at,
        )
        for row in rows
    ]
    with connection.cursor() as cursor:
        cursor.executemany(
            _insert_statement(entity, entity in _UPSERT_ENTITIES),
            parameters,
        )

    if entity in _UPSERT_ENTITIES:
        return

    primary_key = PRIMARY_KEYS[entity]
    ids = [row[primary_key] for row in rows]
    query = sql.SQL("SELECT {} FROM {} WHERE {} = ANY(%s)").format(
        sql.SQL(", ").join(sql.Identifier(column) for column in columns),
        sql.Identifier("raw", entity),
        sql.Identifier(primary_key),
    )
    stored_rows = {
        record[0]: record[1:]
        for record in connection.execute(query, (ids,)).fetchall()
    }
    for row in rows:
        source_id = row[primary_key]
        stored_payload = stored_rows.get(source_id)
        expected_payload = tuple(row[column] for column in columns[1:])
        if stored_payload is None or not _payloads_equal(
            stored_payload, expected_payload
        ):
            raise BatchConflictError(
                f"Conflicting payload for {entity}.{primary_key}={source_id}"
            )


def _ingest_locked(
    connection: psycopg.Connection[Any], batch: ParsedBatch
) -> IngestionResult:
    attempts = connection.execute(
        """
        SELECT status, manifest_sha256
        FROM raw.ingestion_batches
        WHERE batch_date = %s
        ORDER BY attempt_number
        """,
        (batch.batch_date,),
    ).fetchall()
    if any(status == "processing" for status, _ in attempts):
        raise IngestionError(
            f"Batch date {batch.batch_date} has an attempt still processing; "
            "operator recovery is required"
        )
    if any(
        status == "succeeded" and manifest_hash != batch.manifest_sha256
        for status, manifest_hash in attempts
    ):
        raise BatchConflictError(
            f"Batch date {batch.batch_date} already succeeded with a different manifest hash"
        )
    if any(status == "succeeded" for status, _ in attempts):
        LOGGER.info("Batch %s already succeeded; skipping", batch.batch_date)
        return IngestionResult(
            batch_date=batch.batch_date,
            manifest_sha256=batch.manifest_sha256,
            status="skipped",
            ingestion_batch_id=None,
            row_counts={entity: len(batch.rows[entity]) for entity in _LOAD_ORDER},
        )
    latest_successful_date = connection.execute(
        """
        SELECT MAX(batch_date)
        FROM raw.ingestion_batches
        WHERE status = 'succeeded'
        """,
    ).fetchone()[0]
    if latest_successful_date is not None and latest_successful_date > batch.batch_date:
        raise BatchConflictError(
            f"Cannot ingest batch date {batch.batch_date}; later batch "
            f"{latest_successful_date} has already succeeded"
        )
    attempt_number = connection.execute(
        """
        SELECT COALESCE(MAX(attempt_number), 0) + 1
        FROM raw.ingestion_batches
        WHERE batch_date = %s
        """,
        (batch.batch_date,),
    ).fetchone()[0]
    started_at = datetime.now(timezone.utc)
    with connection.transaction():
        attempt_id = connection.execute(
            """
            INSERT INTO raw.ingestion_batches (
                batch_date, attempt_number, status, started_at, manifest_sha256
            )
            VALUES (%s, %s, 'processing', %s, %s)
            RETURNING ingestion_batch_id
            """,
            (batch.batch_date, attempt_number, started_at, batch.manifest_sha256),
        ).fetchone()[0]

    ingested_at = datetime.now(timezone.utc)
    try:
        with connection.transaction():
            for entity in _LOAD_ORDER:
                _load_entity(
                    connection,
                    entity,
                    batch.rows[entity],
                    attempt_id,
                    ingested_at,
                )
            completed_at = datetime.now(timezone.utc)
            updated = connection.execute(
                """
                UPDATE raw.ingestion_batches
                SET status = 'succeeded', completed_at = %s
                WHERE ingestion_batch_id = %s AND status = 'processing'
                """,
                (completed_at, attempt_id),
            )
            if updated.rowcount != 1:
                raise IngestionError(
                    f"Could not mark ingestion attempt {attempt_id} as succeeded"
                )
    except Exception as load_error:
        try:
            with connection.transaction():
                failed_update = connection.execute(
                    """
                    UPDATE raw.ingestion_batches
                    SET status = 'failed', completed_at = %s, error_message = %s
                    WHERE ingestion_batch_id = %s AND status = 'processing'
                    """,
                    (
                        datetime.now(timezone.utc),
                        f"{type(load_error).__name__}: {load_error}"[:2000],
                        attempt_id,
                    ),
                )
                if failed_update.rowcount != 1:
                    raise IngestionError(
                        f"Could not mark ingestion attempt {attempt_id} as failed"
                    )
        except Exception as failure_record_error:
            LOGGER.exception(
                "Could not mark failed attempt_id=%s; it may remain processing",
                attempt_id,
            )
            raise IngestionError(
                f"Failure recording failed for attempt_id={attempt_id}; "
                f"original load error was {type(load_error).__name__}: {load_error}"
            ) from failure_record_error
        LOGGER.exception(
            "Batch load failed for attempt_id=%s; attempt marked failed",
            attempt_id,
            exc_info=(type(load_error), load_error, load_error.__traceback__),
        )
        raise

    LOGGER.info(
        "Batch %s succeeded as attempt_id=%s",
        batch.batch_date,
        attempt_id,
    )
    return IngestionResult(
        batch_date=batch.batch_date,
        manifest_sha256=batch.manifest_sha256,
        status="succeeded",
        ingestion_batch_id=attempt_id,
        row_counts={entity: len(batch.rows[entity]) for entity in _LOAD_ORDER},
    )


def ingest_batch(
    batch_dir: Path | str, database_url: str | None = None
) -> IngestionResult:
    """Preflight and ingest one daily batch with serialized, transactional attempts."""
    batch = preflight_batch(batch_dir)
    connection_string = database_url or os.environ.get("DATABASE_URL")
    if not connection_string:
        raise IngestionError("Set DATABASE_URL to connect to PostgreSQL")

    with psycopg.connect(connection_string, autocommit=True) as connection:
        connection.execute(
            "SELECT pg_advisory_lock(%s, %s)",
            (_ADVISORY_LOCK_NAMESPACE, _ADVISORY_LOCK_KEY),
        )
        primary_error: Exception | None = None
        try:
            return _ingest_locked(connection, batch)
        except Exception as exc:
            primary_error = exc
            raise
        finally:
            try:
                unlocked = connection.execute(
                    "SELECT pg_advisory_unlock(%s, %s)",
                    (_ADVISORY_LOCK_NAMESPACE, _ADVISORY_LOCK_KEY),
                ).fetchone()
                if unlocked is None or not unlocked[0]:
                    raise IngestionError(
                        f"Could not release advisory lock for batch {batch.batch_date}"
                    )
            except Exception as unlock_error:
                LOGGER.exception(
                    "Advisory lock release failed for batch %s; closing connection",
                    batch.batch_date,
                )
                connection.close()
                if primary_error is None:
                    raise IngestionError(
                        f"Advisory lock release failed for batch {batch.batch_date}"
                    ) from unlock_error


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest one generated daily batch into Raw.")
    parser.add_argument(
        "--batch-date",
        required=True,
        type=date.fromisoformat,
        help="Daily batch date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/synthetic"),
        help="Generator output directory (default: data/synthetic)",
    )
    arguments = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    batch_dir = arguments.output_dir / "batches" / arguments.batch_date.isoformat()
    result = ingest_batch(batch_dir)
    LOGGER.info(
        "Ingestion result: batch_date=%s status=%s attempt_id=%s rows=%s",
        result.batch_date,
        result.status,
        result.ingestion_batch_id,
        result.row_counts,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
