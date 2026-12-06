from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest

import ecommerce_ops.ingestion as ingestion
from ecommerce_ops.ingestion import (
    BatchConflictError,
    BatchValidationError,
    preflight_batch,
)
from ecommerce_ops.synthetic_data.config import PRODUCT_SUBCATEGORIES, GeneratorConfig
from ecommerce_ops.synthetic_data.generator import SyntheticDataGenerator
from ecommerce_ops.synthetic_data.output import ENTITY_COLUMNS


@pytest.fixture
def generated_batch(tmp_path: Path) -> Path:
    output_dir = tmp_path / "synthetic"
    config = GeneratorConfig(
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
        customer_count=2,
        product_count=6,
        warehouse_count=1,
        order_count=2,
        order_item_count=4,
        incremental_orders_per_day=Decimal("1"),
        incremental_customers_per_day=Decimal("1"),
        product_subcategory_to_vat_rate={
            name: Decimal("23.00") for name in PRODUCT_SUBCATEGORIES
        },
        output_dir=output_dir,
    )
    SyntheticDataGenerator(config).run(date(2026, 1, 1))
    return output_dir / "batches" / "2026-01-01"


def _read_csv(batch_dir: Path, entity: str) -> list[dict[str, str]]:
    with (batch_dir / f"{entity}.csv").open(
        "r", newline="", encoding="utf-8"
    ) as stream:
        return list(csv.DictReader(stream))


def _write_manifest(batch_dir: Path, manifest: dict[str, Any]) -> None:
    (batch_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _write_csv(batch_dir: Path, entity: str, rows: list[dict[str, str]]) -> None:
    file_name = f"{entity}.csv"
    with (batch_dir / file_name).open(
        "w", newline="", encoding="utf-8"
    ) as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=ENTITY_COLUMNS[entity],
            lineterminator="\n",
            extrasaction="raise",
        )
        writer.writeheader()
        writer.writerows(rows)

    manifest_path = batch_dir / "manifest.json"
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    contents = (batch_dir / file_name).read_bytes()
    manifest["files"][file_name] = {
        "rows": len(rows),
        "sha256": hashlib.sha256(contents).hexdigest(),
    }
    manifest["row_counts"][file_name] = len(rows)
    _write_manifest(batch_dir, manifest)


def _write_csv_bytes(batch_dir: Path, entity: str, contents: bytes) -> None:
    file_name = f"{entity}.csv"
    (batch_dir / file_name).write_bytes(contents)
    manifest: dict[str, Any] = json.loads(
        (batch_dir / "manifest.json").read_text(encoding="utf-8")
    )
    manifest["files"][file_name]["sha256"] = hashlib.sha256(contents).hexdigest()
    _write_manifest(batch_dir, manifest)


def _load_order_status_history_with_stored_timestamp(
    stored_timestamp: datetime,
) -> None:
    history_id = 219147
    expected_timestamp = datetime(2026, 10, 25, 0, 24, tzinfo=timezone.utc)
    row = {
        "order_status_history_id": history_id,
        "order_id": 44096,
        "order_status": "delivered",
        "changed_at": expected_timestamp,
    }
    connection = MagicMock()
    connection.execute.return_value.fetchall.return_value = [
        (history_id, row["order_id"], row["order_status"], stored_timestamp)
    ]

    ingestion._load_entity(
        connection,
        "order_status_history",
        [row],
        ingestion_batch_id=1,
        ingested_at=expected_timestamp,
    )


def test_preflight_parses_a_small_generated_batch(generated_batch: Path) -> None:
    batch = preflight_batch(generated_batch)

    assert batch.batch_date == date(2026, 1, 1)
    assert len(batch.manifest_sha256) == 64
    assert set(batch.rows) == set(ENTITY_COLUMNS)
    assert isinstance(batch.rows["products"][0]["unit_price_net"], Decimal)
    assert isinstance(batch.rows["products"][0]["is_active"], bool)
    assert batch.rows["orders"][0]["created_at"].tzinfo == timezone.utc


def test_append_only_comparison_accepts_ambiguous_warsaw_timestamp_fold_0() -> None:
    stored_timestamp = datetime(
        2026, 10, 25, 2, 24, tzinfo=ZoneInfo("Europe/Warsaw"), fold=0
    )

    _load_order_status_history_with_stored_timestamp(stored_timestamp)


def test_append_only_comparison_rejects_ambiguous_warsaw_timestamp_fold_1() -> None:
    stored_timestamp = datetime(
        2026, 10, 25, 2, 24, tzinfo=ZoneInfo("Europe/Warsaw"), fold=1
    )

    with pytest.raises(
        BatchConflictError,
        match="Conflicting payload for order_status_history.order_status_history_id=219147",
    ):
        _load_order_status_history_with_stored_timestamp(stored_timestamp)


def test_append_only_comparison_rejects_a_different_timestamp() -> None:
    stored_timestamp = datetime(2026, 10, 25, 1, 24, tzinfo=timezone.utc)

    with pytest.raises(
        BatchConflictError,
        match="Conflicting payload for order_status_history.order_status_history_id=219147",
    ):
        _load_order_status_history_with_stored_timestamp(stored_timestamp)


def test_preflight_rejects_invalid_boolean_before_database_access(
    generated_batch: Path,
) -> None:
    rows = _read_csv(generated_batch, "products")
    rows[0]["is_active"] = "yes"
    _write_csv(generated_batch, "products", rows)

    with pytest.raises(BatchValidationError, match="is_active must be"):
        preflight_batch(generated_batch)


def test_preflight_rejects_null_marker_in_non_nullable_field(
    generated_batch: Path,
) -> None:
    rows = _read_csv(generated_batch, "products")
    rows[0]["product_name"] = r"\N"
    _write_csv(generated_batch, "products", rows)

    with pytest.raises(BatchValidationError, match="product_name is not nullable"):
        preflight_batch(generated_batch)


def test_preflight_accepts_null_marker_in_nullable_field(
    generated_batch: Path,
) -> None:
    rows = _read_csv(generated_batch, "customers")
    rows[0]["phone"] = r"\N"
    _write_csv(generated_batch, "customers", rows)

    batch = preflight_batch(generated_batch)

    assert batch.rows["customers"][0]["phone"] is None


def test_preflight_preserves_empty_optional_text(generated_batch: Path) -> None:
    rows = _read_csv(generated_batch, "customers")
    rows[0]["phone"] = ""
    _write_csv(generated_batch, "customers", rows)

    batch = preflight_batch(generated_batch)

    assert batch.rows["customers"][0]["phone"] == ""


@pytest.mark.parametrize(
    ("entity", "column", "value", "message"),
    [
        ("products", "unit_price_net", "not-a-decimal", "decimal value"),
        ("orders", "order_id", "not-an-integer", "must be an integer"),
        ("orders", "created_at", "not-a-timestamp", "ISO-8601 timestamp"),
        (
            "orders",
            "created_at",
            "2026-01-01T10:00:00",
            "timezone-aware UTC",
        ),
    ],
)
def test_preflight_rejects_invalid_typed_values(
    generated_batch: Path,
    entity: str,
    column: str,
    value: str,
    message: str,
) -> None:
    rows = _read_csv(generated_batch, entity)
    rows[0][column] = value
    _write_csv(generated_batch, entity, rows)

    with pytest.raises(BatchValidationError, match=message):
        preflight_batch(generated_batch)


@pytest.mark.parametrize(
    ("column", "value", "valid"),
    [
        ("unit_price_net", "9999999999.99", True),
        ("unit_price_net", "10000000000.00", False),
        ("unit_price_net", "1.001", False),
        ("vat_rate", "23.00", True),
        ("vat_rate", "100.00", False),
    ],
)
def test_preflight_enforces_numeric_precision_and_scale(
    generated_batch: Path,
    column: str,
    value: str,
    valid: bool,
) -> None:
    rows = _read_csv(generated_batch, "products")
    rows[0][column] = value
    _write_csv(generated_batch, "products", rows)

    if valid:
        batch = preflight_batch(generated_batch)
        assert batch.rows["products"][0][column] == Decimal(value)
    else:
        with pytest.raises(BatchValidationError, match="NUMERIC"):
            preflight_batch(generated_batch)


def test_preflight_rejects_empty_required_text(generated_batch: Path) -> None:
    rows = _read_csv(generated_batch, "customers")
    rows[0]["first_name"] = ""
    _write_csv(generated_batch, "customers", rows)

    with pytest.raises(BatchValidationError, match="first_name must not be empty"):
        preflight_batch(generated_batch)


def test_preflight_rejects_missing_csv(generated_batch: Path) -> None:
    (generated_batch / "customers.csv").unlink()

    with pytest.raises(BatchValidationError, match="file set is invalid"):
        preflight_batch(generated_batch)


@pytest.mark.parametrize(
    ("structure", "message"),
    [
        ("missing_column", "customers.csv has an invalid header"),
        ("extra_column", "customers.csv has an invalid header"),
        ("incorrect_row_width", "invalid number of fields"),
    ],
)
def test_preflight_rejects_invalid_csv_structure(
    generated_batch: Path,
    structure: str,
    message: str,
) -> None:
    entity = "customers"
    columns = list(ENTITY_COLUMNS[entity])
    rows = _read_csv(generated_batch, entity)
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")

    if structure == "missing_column":
        shortened_columns = columns[:-1]
        writer.writerow(shortened_columns)
        for row in rows:
            writer.writerow([row[column] for column in shortened_columns])
    elif structure == "extra_column":
        writer.writerow([*columns, "unexpected_column"])
        for row in rows:
            writer.writerow([*(row[column] for column in columns), "unexpected"])
    else:
        writer.writerow(columns)
        for index, row in enumerate(rows):
            values = [row[column] for column in columns]
            writer.writerow(values[:-1] if index == 0 else values)

    _write_csv_bytes(generated_batch, entity, output.getvalue().encode("utf-8"))

    with pytest.raises(BatchValidationError, match=message):
        preflight_batch(generated_batch)


def test_preflight_rejects_checksum_mismatch(generated_batch: Path) -> None:
    with (generated_batch / "customers.csv").open("ab") as stream:
        stream.write(b"corruption\n")

    with pytest.raises(BatchValidationError, match="Checksum mismatch"):
        preflight_batch(generated_batch)


def test_preflight_rejects_manifest_row_count_mismatch(generated_batch: Path) -> None:
    manifest: dict[str, Any] = json.loads(
        (generated_batch / "manifest.json").read_text(encoding="utf-8")
    )
    manifest["row_counts"]["customers.csv"] += 1
    _write_manifest(generated_batch, manifest)

    with pytest.raises(BatchValidationError, match="row count is invalid"):
        preflight_batch(generated_batch)


def test_preflight_rejects_row_count_mismatch_with_actual_csv(
    generated_batch: Path,
) -> None:
    original_rows = _read_csv(generated_batch, "customers")
    manifest: dict[str, Any] = json.loads(
        (generated_batch / "manifest.json").read_text(encoding="utf-8")
    )
    expected_rows = manifest["files"]["customers.csv"]["rows"]
    _write_csv(generated_batch, "customers", original_rows[:-1])
    manifest = json.loads(
        (generated_batch / "manifest.json").read_text(encoding="utf-8")
    )
    manifest["files"]["customers.csv"]["rows"] = expected_rows
    manifest["row_counts"]["customers.csv"] = expected_rows
    _write_manifest(generated_batch, manifest)

    with pytest.raises(
        BatchValidationError, match="customers.csv row count does not match the manifest"
    ):
        preflight_batch(generated_batch)


def test_preflight_rejects_manifest_batch_date_mismatch(generated_batch: Path) -> None:
    manifest: dict[str, Any] = json.loads(
        (generated_batch / "manifest.json").read_text(encoding="utf-8")
    )
    manifest["batch_date"] = "2026-01-02"
    _write_manifest(generated_batch, manifest)

    with pytest.raises(BatchValidationError, match="batch_date"):
        preflight_batch(generated_batch)
