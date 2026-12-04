from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql

import ecommerce_ops.ingestion as ingestion
from ecommerce_ops.ingestion import (
    BatchConflictError,
    BatchValidationError,
    ingest_batch,
)
from ecommerce_ops.synthetic_data.config import PRODUCT_SUBCATEGORIES, GeneratorConfig
from ecommerce_ops.synthetic_data.generator import SyntheticDataGenerator
from ecommerce_ops.synthetic_data.output import ENTITY_COLUMNS


@pytest.fixture
def postgres_database() -> str:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated PostgreSQL test database")

    with psycopg.connect(database_url, autocommit=True) as connection:
        if not connection.info.dbname.endswith("_test"):
            pytest.fail("TEST_DATABASE_URL database name must end with '_test'")
        migration_applied = connection.execute(
            "SELECT to_regclass('raw.ingestion_batches')"
        ).fetchone()[0]
        if migration_applied is None:
            pytest.fail(
                "Apply scripts/sql/001_create_raw_schema.sql to the test database first"
            )
        connection.execute(
            "TRUNCATE TABLE raw.ingestion_batches RESTART IDENTITY CASCADE"
        )
    return database_url


@pytest.fixture
def generated_batches(tmp_path: Path) -> tuple[Path, Path]:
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
    generator = SyntheticDataGenerator(config)
    generator.run(date(2026, 1, 1))
    generator.run(date(2026, 1, 2))
    return (
        output_dir / "batches" / "2026-01-01",
        output_dir / "batches" / "2026-01-02",
    )


def _read_csv(batch_dir: Path, entity: str) -> list[dict[str, str]]:
    with (batch_dir / f"{entity}.csv").open(
        "r", newline="", encoding="utf-8"
    ) as stream:
        return list(csv.DictReader(stream))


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


def _write_manifest(batch_dir: Path, manifest: dict[str, Any]) -> None:
    (batch_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _source_counts(database_url: str) -> dict[str, int]:
    with psycopg.connect(database_url, autocommit=True) as connection:
        return {
            entity: connection.execute(
                sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier("raw", entity))
            ).fetchone()[0]
            for entity in ENTITY_COLUMNS
        }


def _attempts(database_url: str, batch_date: date) -> list[tuple[int, str, int]]:
    with psycopg.connect(database_url, autocommit=True) as connection:
        return connection.execute(
            """
            SELECT attempt_number, status, ingestion_batch_id
            FROM raw.ingestion_batches
            WHERE batch_date = %s
            ORDER BY attempt_number
            """,
            (batch_date,),
        ).fetchall()


def _inject_failure(
    monkeypatch: pytest.MonkeyPatch, after_entity: str = "warehouses"
) -> None:
    original_loader = ingestion._load_entity

    def fail_after_entity(*args: Any, **kwargs: Any) -> None:
        original_loader(*args, **kwargs)
        if args[1] == after_entity:
            raise RuntimeError("Injected mid-load failure")

    monkeypatch.setattr(ingestion, "_load_entity", fail_after_entity)


def test_successful_ingestion_loads_all_fourteen_source_tables(
    postgres_database: str, generated_batches: tuple[Path, Path]
) -> None:
    first_batch, _ = generated_batches

    result = ingest_batch(first_batch, postgres_database)

    assert result.status == "succeeded"
    assert result.ingestion_batch_id is not None
    parsed_batch = ingestion.preflight_batch(first_batch)
    expected_counts = {
        entity: len(rows) for entity, rows in parsed_batch.rows.items()
    }
    assert _source_counts(postgres_database) == expected_counts
    assert len(result.row_counts) == 14
    assert _attempts(postgres_database, result.batch_date) == [
        (1, "succeeded", result.ingestion_batch_id)
    ]
    with psycopg.connect(postgres_database, autocommit=True) as connection:
        for entity, columns in ENTITY_COLUMNS.items():
            stored_rows = connection.execute(
                sql.SQL("SELECT {} FROM {} ORDER BY {}").format(
                    sql.SQL(", ").join(sql.Identifier(column) for column in columns),
                    sql.Identifier("raw", entity),
                    sql.Identifier(ingestion.PRIMARY_KEYS[entity]),
                )
            ).fetchall()
            expected_rows = [
                tuple(row[column] for column in columns)
                for row in parsed_batch.rows[entity]
            ]
            assert stored_rows == expected_rows


def test_successful_rerun_is_skipped_without_a_new_attempt(
    postgres_database: str, generated_batches: tuple[Path, Path]
) -> None:
    first_batch, second_batch = generated_batches
    first_result = ingest_batch(first_batch, postgres_database)
    ingest_batch(second_batch, postgres_database)

    rerun = ingest_batch(first_batch, postgres_database)

    assert rerun.status == "skipped"
    assert rerun.ingestion_batch_id is None
    assert _attempts(postgres_database, first_result.batch_date) == [
        (1, "succeeded", first_result.ingestion_batch_id)
    ]


def test_new_older_batch_is_rejected_after_a_later_date_succeeded(
    postgres_database: str,
    generated_batches: tuple[Path, Path],
) -> None:
    first_batch, second_batch = generated_batches
    ingest_batch(first_batch, postgres_database)
    ingest_batch(second_batch, postgres_database)
    counts_before = _source_counts(postgres_database)

    older_batch = first_batch.parent / "2025-12-31"
    shutil.copytree(first_batch, older_batch)
    manifest: dict[str, Any] = json.loads(
        (older_batch / "manifest.json").read_text(encoding="utf-8")
    )
    manifest["batch_date"] = "2025-12-31"
    _write_manifest(older_batch, manifest)

    with pytest.raises(BatchConflictError, match="later batch 2026-01-02"):
        ingest_batch(older_batch, postgres_database)

    assert _source_counts(postgres_database) == counts_before
    assert _attempts(postgres_database, date(2025, 12, 31)) == []


def test_mutable_entity_is_updated_by_a_later_batch(
    postgres_database: str, generated_batches: tuple[Path, Path]
) -> None:
    first_batch, second_batch = generated_batches
    original_orders = _read_csv(first_batch, "orders")
    order_id = original_orders[0]["order_id"]
    updated_order = dict(original_orders[0])
    updated_order.update(
        {
            "order_status": "delivered",
            "completed_at": "2026-01-02T12:00:00.000000Z",
            "cancelled_at": r"\N",
            "updated_at": "2026-01-02T12:00:00.000000Z",
        }
    )
    later_orders = [
        row for row in _read_csv(second_batch, "orders") if row["order_id"] != order_id
    ]
    later_orders.append(updated_order)
    _write_csv(second_batch, "orders", later_orders)

    first_result = ingest_batch(first_batch, postgres_database)
    second_result = ingest_batch(second_batch, postgres_database)

    with psycopg.connect(postgres_database, autocommit=True) as connection:
        stored_order = connection.execute(
            """
            SELECT order_status, ingestion_batch_id, source_file_name
            FROM raw.orders WHERE order_id = %s
            """,
            (int(order_id),),
        ).fetchone()
    assert stored_order == ("delivered", second_result.ingestion_batch_id, "orders.csv")
    assert second_result.ingestion_batch_id != first_result.ingestion_batch_id


def test_identical_append_only_record_is_a_no_op(
    postgres_database: str, generated_batches: tuple[Path, Path]
) -> None:
    first_batch, second_batch = generated_batches
    history_row = _read_csv(first_batch, "order_status_history")[0]
    later_rows = [
        row
        for row in _read_csv(second_batch, "order_status_history")
        if row["order_status_history_id"] != history_row["order_status_history_id"]
    ]
    later_rows.append(history_row)
    _write_csv(second_batch, "order_status_history", later_rows)

    first_result = ingest_batch(first_batch, postgres_database)
    second_result = ingest_batch(second_batch, postgres_database)

    with psycopg.connect(postgres_database, autocommit=True) as connection:
        stored = connection.execute(
            """
            SELECT ingestion_batch_id
            FROM raw.order_status_history
            WHERE order_status_history_id = %s
            """,
            (int(history_row["order_status_history_id"]),),
        ).fetchone()
    assert stored == (first_result.ingestion_batch_id,)
    assert second_result.status == "succeeded"


def test_conflicting_append_only_record_fails_and_rolls_back(
    postgres_database: str, generated_batches: tuple[Path, Path]
) -> None:
    first_batch, second_batch = generated_batches
    history_row = dict(_read_csv(first_batch, "order_status_history")[0])
    history_row["order_status"] = (
        "cancelled" if history_row["order_status"] != "cancelled" else "delivered"
    )
    later_rows = [
        row
        for row in _read_csv(second_batch, "order_status_history")
        if row["order_status_history_id"] != history_row["order_status_history_id"]
    ]
    later_rows.append(history_row)
    _write_csv(second_batch, "order_status_history", later_rows)

    ingest_batch(first_batch, postgres_database)
    counts_before = _source_counts(postgres_database)

    with pytest.raises(BatchConflictError, match="order_status_history"):
        ingest_batch(second_batch, postgres_database)

    assert _source_counts(postgres_database) == counts_before
    assert _attempts(postgres_database, date(2026, 1, 2))[0][1] == "failed"


def test_injected_mid_load_failure_rolls_back_all_source_changes(
    postgres_database: str,
    generated_batches: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_batch, _ = generated_batches
    _inject_failure(monkeypatch)

    with pytest.raises(RuntimeError, match="Injected mid-load failure"):
        ingest_batch(first_batch, postgres_database)

    assert all(count == 0 for count in _source_counts(postgres_database).values())
    attempt = _attempts(postgres_database, date(2026, 1, 1))[0]
    assert attempt[1] == "failed"
    with psycopg.connect(postgres_database, autocommit=True) as connection:
        error_message = connection.execute(
            "SELECT error_message FROM raw.ingestion_batches WHERE ingestion_batch_id = %s",
            (attempt[2],),
        ).fetchone()[0]
    assert "Injected mid-load failure" in error_message


def test_retry_after_failure_creates_the_next_attempt(
    postgres_database: str,
    generated_batches: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_batch, _ = generated_batches
    with monkeypatch.context() as patch:
        _inject_failure(patch)
        with pytest.raises(RuntimeError, match="Injected mid-load failure"):
            ingest_batch(first_batch, postgres_database)

    retry = ingest_batch(first_batch, postgres_database)

    assert retry.status == "succeeded"
    assert _attempts(postgres_database, date(2026, 1, 1)) == [
        (1, "failed", 1),
        (2, "succeeded", retry.ingestion_batch_id),
    ]


def test_changed_manifest_for_successful_date_is_rejected(
    postgres_database: str, generated_batches: tuple[Path, Path]
) -> None:
    first_batch, _ = generated_batches
    first_result = ingest_batch(first_batch, postgres_database)
    products = _read_csv(first_batch, "products")
    products[0]["product_name"] = "Changed after successful ingestion"
    _write_csv(first_batch, "products", products)

    with pytest.raises(BatchConflictError, match="different manifest hash"):
        ingest_batch(first_batch, postgres_database)

    assert _attempts(postgres_database, first_result.batch_date) == [
        (1, "succeeded", first_result.ingestion_batch_id)
    ]


@pytest.mark.parametrize("damage", ["missing", "corrupted"])
def test_invalid_input_is_rejected_before_attempt_creation(
    postgres_database: str,
    generated_batches: tuple[Path, Path],
    damage: str,
) -> None:
    first_batch, _ = generated_batches
    customers_path = first_batch / "customers.csv"
    if damage == "missing":
        customers_path.unlink()
    else:
        with customers_path.open("ab") as stream:
            stream.write(b"corruption\n")

    with pytest.raises(BatchValidationError):
        ingest_batch(first_batch, postgres_database)

    assert _attempts(postgres_database, date(2026, 1, 1)) == []
    assert all(count == 0 for count in _source_counts(postgres_database).values())


def test_foreign_key_violation_rolls_back_and_marks_attempt_failed(
    postgres_database: str, generated_batches: tuple[Path, Path]
) -> None:
    first_batch, _ = generated_batches
    orders = _read_csv(first_batch, "orders")
    orders[0]["customer_id"] = "9223372036854775807"
    _write_csv(first_batch, "orders", orders)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        ingest_batch(first_batch, postgres_database)

    assert all(count == 0 for count in _source_counts(postgres_database).values())
    attempt = _attempts(postgres_database, date(2026, 1, 1))[0]
    assert attempt[1] == "failed"
