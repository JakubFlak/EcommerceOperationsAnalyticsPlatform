# Synthetic Data Generator

The generator implements the source entities in `DATA_DICTIONARY.md` across the five
approved domains. It writes one UTF-8 CSV per source entity and a JSON manifest for each
inclusive Europe/Warsaw calendar-day batch. CSV timestamps are UTC ISO-8601 values;
nullable cells use `\N`. Batch manifests include row counts and SHA-256 checksums.

## Configuration

Install the approved Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

Create a JSON configuration with explicit history dates and product categories with
their VAT mapping. The example below intentionally has **no categories or mappings**;
replace both empty values with configured category labels and synthetic rates before
running. VAT is assigned per product: the mapping may be based on subcategories or
individual products, and the six broad top-level PizzaLab categories do not imply one
uniform rate each. The current configuration supports category-keyed mappings, so use
sufficiently specific subcategory labels when products within a top-level category need
different rates; individual-product overrides are not exposed by the current config.
The rates are limited to the approved synthetic values and are not legally authoritative
Polish VAT classifications.

```json
{
  "start_date": "2025-12-02",
  "end_date": "2026-12-02",
  "customer_count": 10000,
  "product_count": 1000,
  "warehouse_count": 3,
  "order_count": 50000,
  "order_item_count": 100000,
  "incremental_orders_per_day": null,
  "incremental_customers_per_day": null,
  "seed": 42,
  "product_categories": [],
  "category_to_vat_rate": {},
  "shipping_vat_rate": "23.00",
  "output_dir": "data/synthetic",
  "anomalies": {
    "enabled": [],
    "rates": {}
  }
}
```

`start_date` and `end_date` define the order/customer history interval. The inclusive
`--target-date` controls event processing and batch output; it may extend past `end_date`
to generate incremental orders/customers, process scheduled lifecycle events, replenish
inventory, and emit late-arriving rows.
Repeating a completed target date verifies the existing manifest and does not rewrite it.
Configuration changes cannot resume an existing output lineage; select a new output
directory instead. Runs persist a JSON operational state with the event queue, identifier
allocators, current lifecycles, inventory, and customer/catalogue references.

The initial baseline defaults are 12 months, 50,000 orders, 10,000 customers, 1,000
products, 3 warehouses, approximately 100,000 order items, and seed 42. The dates and
entity counts remain configurable. The generator assigns exactly the configured number
of initial order items, distributing them deterministically across orders; each generated
order has at least one item, and configuration rejects fewer initial items than orders.
After `end_date`, daily order and customer counts default to averages calculated from the
initial configured historical period (count divided by inclusive history days, with
deterministic fractional carry). These averages remain fixed across all incremental runs;
resuming does not recalculate them from the accumulated output. Set
`incremental_orders_per_day` and `incremental_customers_per_day` to explicit non-negative
rates to override those averages. Incremental order item counts use the historical integer
average, with at least one item per generated order.

Other generation distributions are explicit synthetic assumptions: product net prices
range from PLN 5.00 to PLN 1,000.00; net shipping fees range from PLN 5.00 to PLN 25.00;
line quantities range from 1 to 3; line discounts are selected from 0%, 5%, and 10%;
and 5% of orders default to guest checkout. These settings are configurable where
exposed by the model, and are not statements about actual retailer behaviour.

### VAT

Generator product category labels are configuration inputs; `product_categories` must
match the keys of `category_to_vat_rate` exactly before generation. Each configured rate
must be `23.00`, `8.00`, `5.00`, or `0.00`; product rates are assigned deterministically
and copied to order items. `shipping_vat_rate` is independent and defaults to `23.00`.

### Inventory assumptions

These are deterministic synthetic generator defaults, not approved business policy:

- Each assorted product/warehouse pair starts with an inbound opening movement of 60
  units at the start of the historical period.
- Every 7 Warsaw calendar days, at 04:00 local time starting on `start_date`, each
  warehouse receives an independent replenishment event. It selects 10% of that
  warehouse's assortment (rounded up), using a deterministic selection derived from the
  seed, event time, and warehouse, and adds 20 units per selected product. Different
  events can select the same product by chance; selection is not fixed to one product.
- Replenishment events and their next scheduled times are retained in operational state.
  Resuming processes each queued event once and continues the schedule from its prior
  event time; it does not duplicate movements from completed events.
- Replenishment is scheduled independently of orders. It does not manufacture stock for
  an individual reservation.
- A reservation checks every order line first and succeeds all-or-nothing. If any line
  lacks available stock, the paid order remains `confirmed` with no reservation or
  shipment. A later scheduled inbound event retries eligible orders in ascending order
  ID. Such an order may remain `confirmed` through the inclusive simulation target date;
  reaching that date does not automatically cancel it. A later run can retry it when a
  subsequent replenishment event is processed. The generator uses only the approved
  order statuses and does not invent a stock-waiting status. These guarantees describe
  normal generation; explicitly enabling the `reservation_inconsistencies` anomaly can
  deliberately create a reservation despite insufficient stock.
- Dispatch fulfills reservations and records outbound movements exactly once. Delivery
  does not change stock. Return stock is added only after inspection accepts an item and
  marks it restockable.

The assortment share defaults to 60% per warehouse. Opening quantity, replenishment
cadence, assortment share, and replenishment quantity are configurable.

## CLI

From the repository root in PowerShell, after saving a completed configuration as
`config/synthetic_data.json`:

```powershell
$env:PYTHONPATH = "src"
python -m ecommerce_ops.synthetic_data `
  --config config/synthetic_data.json `
  --target-date 2026-12-02 `
  --verbose
```

The target date is inclusive and interpreted as a Europe/Warsaw calendar date. Generated
timestamps are converted to UTC. The CLI also accepts `--seed` and `--output-dir`
overrides. To resume, use the same configuration, output directory, and a later target
date.

## Lifecycle and anomalies

Orders move only through the approved order transitions. A successful payment is required
before `processing`; failed attempts are retryable and do not cancel an order. One order
has at most one successful payment and one shipment. Returns and refunds remain
independent processes; refunds reference successful payments and are capped at the payment
amount.

Anomalies are disabled by default and have no implicit rates. To enable one, list its
category under `anomalies.enabled` and provide an explicit rate for it under
`anomalies.rates`. Supported categories are `failed_payment_attempts`,
`delayed_shipments`, `late_arriving_updates`, `duplicate_events`, `partial_returns`, and
`reservation_inconsistencies`. Injected cases are written to that batch's
`anomalies.json`. Late-arriving movement and tracking rows retain their original
`occurred_at` while their existing source `created_at` reflects the later arrival; no
source columns are added.

## Validation and limitations

Every batch is checked for in-batch uniqueness and foreign-key relationships, with
previously emitted identifiers included. `validation.validate_dataset` can validate a
fully materialized logical dataset for relationships, order and shipment transitions,
return status/timestamp consistency, refund limits, and reservation/stock consistency.
It also checks payment/refund statuses, pending-versus-final processing timestamps and
their ordering, payment amounts against the derived gross order total, and refund amounts
against the successful-payment cap. Return and reservation transition functions enforce
their allowed transitions during generation; the source schema has no history entity to
reconstruct those transitions afterward. Mutable current-state entities may be re-emitted
in later batches with the same ID; consumers should upsert those entities and append
event-history entities.

No VAT mapping has been approved, so a final catalogue cannot be generated until the
user supplies the configured category labels and rates. The replenishment
quantities/cadence and synthetic price, shipping-fee, guest-order, and return-condition
assumptions are generator choices, not claims about actual Polish retail operations.
