# PostgreSQL Raw Schema

The `raw` schema preserves the 14 source entities defined in
[DATA_DICTIONARY.md](./DATA_DICTIONARY.md) and emitted as daily CSV files by the
synthetic data generator. Source identifiers and source timestamps are retained;
`ingestion_batch_id`, `source_file_name`, and `ingested_at` are load metadata.

## Applying the schema

Apply [001_create_raw_schema.sql](../scripts/sql/001_create_raw_schema.sql) to an empty
PostgreSQL database, for example:

```powershell
psql -v ON_ERROR_STOP=1 -d ecommerce_ops -f scripts\sql\001_create_raw_schema.sql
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
