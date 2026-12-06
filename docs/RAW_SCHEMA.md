# PostgreSQL Raw Schema

The `raw` schema preserves the 14 source entities defined in
[DATA_DICTIONARY.md](./DATA_DICTIONARY.md) and emitted as daily CSV files by the
synthetic data generator. Source identifiers and source timestamps are retained;
`ingestion_batch_id`, `source_file_name`, and `ingested_at` are load metadata.

## Applying the schema

Apply [001_create_raw_schema.sql](../scripts/sql/001_create_raw_schema.sql) to an empty
PostgreSQL database, for example:

```powershell
psql -v ON_ERROR_STOP=1 -d ecommerce_ops_dev -f scripts\sql\001_create_raw_schema.sql
```

The migration creates the `raw` schema, the ingestion control table, and all 14 source
tables. It is intended to be applied once to a clean database; it does not use
`IF NOT EXISTS` for tables, so an existing schema cannot be mistaken for a fresh
installation.

## Ingestion metadata and load order

`raw.ingestion_batches` records one attempt per daily batch, with its date, attempt
number, status, timestamps, manifest SHA-256, and optional error. The unique
`(batch_date, attempt_number)` constraint distinguishes attempts. A successful rerun
can be recognized by matching `batch_date` and `manifest_sha256`.

Every source table stores the batch foreign key, source CSV filename, and ingestion
timestamp. The ingestion timestamp defaults to PostgreSQL's transaction timestamp when
not supplied.

For ingestion, commit a new `processing` attempt before loading. Insert all source rows
and mark the attempt `succeeded` in the same transaction. If loading fails, roll back
that transaction and mark the already-committed attempt `failed` in a separate
transaction. A retry creates a new attempt number; a matching successful batch is
skipped.

Load source rows in this order to satisfy foreign keys:

1. `customers`
2. `products`
3. `warehouses`
4. `orders`
5. `order_items`
6. `order_status_history`
7. `payments`
8. `inventory_movements`
9. `inventory_reservations`
10. `shipments`
11. `shipment_events`
12. `returns`
13. `return_items`
14. `refunds`

## Constraints

The schema enforces source primary keys, documented foreign keys, unique product SKUs,
one shipment per order, valid documented status and category values, positive line,
reservation, and return-item quantities, and non-zero inventory movement quantities.
Boolean fields use PostgreSQL `BOOLEAN`. Inventory `reference_id` remains polymorphic
and has no foreign key. Cross-row business rules and lifecycle transitions remain for
Python ingestion validation or dbt tests.

Opening stock is emitted with `movement_type = 'inbound'` and
`reference_type = 'opening_stock'`; the movement-type check also allows `adjustment` as
documented for corrections.

## Loading generated batches

Set up the uv-managed Python environment as described in the
[README development instructions](../README.md#local-development).
Create an empty PostgreSQL database and apply the migration above. Set `DATABASE_URL`
to a psycopg 3 connection string for that database; do not commit credentials.

Generate batches with the synthetic-data generator, then ingest them oldest first:

```powershell
$env:DATABASE_URL = "postgresql://user:password@localhost:5432/ecommerce_ops_dev"
$env:PYTHONPATH = "src"
uv run python -m ecommerce_ops.ingestion --batch-date 2026-01-01 --output-dir data/synthetic
```

The command reads only `batches\<date>\`; `state.json` is not an ingestion input.
Ingestion takes one global PostgreSQL session-level advisory lock, so batches for
different dates are serialized as well as duplicate runs for the same date. Always load
batches chronologically: a new batch is rejected if a later date has already succeeded.
An identical successful batch rerun is still skipped, including when newer dates have
succeeded. A different manifest for an already successful date is rejected. Failed loads
can be retried as a new attempt after the underlying problem is corrected, provided no
later batch has succeeded.

If a process stops after committing a `processing` attempt, ingestion fails closed for
that date. First confirm no loader is still active, then inspect the attempt and its
source rows. If no source rows were committed, an operator may mark the attempt failed
so a retry can create a new attempt:

```sql
UPDATE raw.ingestion_batches
SET status = 'failed',
    completed_at = CURRENT_TIMESTAMP,
    error_message = 'Operator recovery after confirming no active loader'
WHERE ingestion_batch_id = <attempt_id>
  AND status = 'processing';
```

Do not mark an attempt failed until confirming the loader is no longer active; source
rows and the success status are committed atomically.

The PostgreSQL integration tests require a dedicated database whose name ends with
`_test`, with the same migration applied. Set `TEST_DATABASE_URL` to that database,
then run:

```powershell
$env:PYTHONPATH = "src"
uv run pytest -q tests/test_ingestion_postgres.py
```

The tests truncate Raw tables between cases and skip explicitly when
`TEST_DATABASE_URL` is unset.
