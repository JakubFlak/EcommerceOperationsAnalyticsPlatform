# Synthetic Data Generator

The generator implements the source entities in `DATA_DICTIONARY.md` across the five
approved domains. It writes one UTF-8 CSV per source entity and a JSON manifest for each
inclusive Europe/Warsaw calendar-day batch. CSV timestamps are UTC ISO-8601 values;
nullable cells use `\N`. Batch manifests include row counts and SHA-256 checksums.

## Configuration

Set up the uv-managed Python environment as described in the
[README development instructions](../README.md#local-development).

Create a JSON configuration with explicit history dates and a VAT mapping for every
supported product subcategory. The six top-level PizzaLab categories are fixed by the
catalog; the subcategory mapping is configurable. The VAT rates below are illustrative
synthetic assumptions, not legally authoritative Polish VAT classifications.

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
  "product_subcategory_to_vat_rate": {
    "Home Ovens": "23.00",
    "Professional Ovens": "23.00",
    "Dough Mixers": "23.00",
    "Kitchen Equipment": "23.00",
    "Flour": "5.00",
    "Yeast": "8.00",
    "Semolina": "5.00",
    "Dough Ingredients": "8.00",
    "Mozzarella": "5.00",
    "Fior di Latte": "5.00",
    "Other Cheese": "8.00",
    "Tomatoes": "5.00",
    "Salami & Meat": "8.00",
    "Olives": "5.00",
    "Oils & Sauces": "8.00",
    "Spices": "8.00",
    "Pizza Peels": "23.00",
    "Cutters & Scrapers": "23.00",
    "Baking Stones & Trays": "23.00",
    "Dough Boxes": "23.00",
    "Food Containers": "23.00",
    "Packaging": "0.00"
  },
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

Other generation distributions are explicit synthetic assumptions: net shipping fees
range from PLN 5.00 to PLN 25.00; line quantities range from 1 to 3; line discounts are
selected from 0%, 5%, and 10%; and 5% of orders default to guest checkout. These settings
are configurable where exposed by the model, and are not statements about actual
retailer behaviour.

### PizzaLab product catalog

The shared catalog serves both individual and business customers. It uses these fixed
top-level `products.category` values and internal subcategories:

| Top-level category | Subcategories |
|---|---|
| Ovens & Equipment | Home Ovens; Professional Ovens; Dough Mixers; Kitchen Equipment |
| Flour & Dough | Flour; Yeast; Semolina; Dough Ingredients |
| Cheese & Dairy | Mozzarella; Fior di Latte; Other Cheese |
| Sauces & Toppings | Tomatoes; Salami & Meat; Olives; Oils & Sauces; Spices |
| Pizza Accessories | Pizza Peels; Cutters & Scrapers; Baking Stones & Trays |
| Pizzeria Supplies | Dough Boxes; Food Containers; Packaging |

Subcategories are used internally to select product templates and VAT rates. They are
not persisted: the existing source schema has one `category` column, which stores the
top-level category. No source columns or entities are added.

At the 1,000-product baseline, deterministic category quotas allocate 10% to Ovens &
Equipment, 24% to Flour & Dough, 12% to Cheese & Dairy, 22% to Sauces & Toppings, and
16% each to Pizza Accessories and Pizzeria Supplies. Ingredients and consumables thus
make up 58% of the catalog, with equipment as the smaller, higher-priced share. Product
templates use named product lines, brands, and plausible pack sizes or equipment
specifications rather than random adjective/name combinations. Their configured net
price ranges are PLN 80–45,000 for Ovens & Equipment, PLN 2–300 for Flour & Dough,
PLN 8–260 for Cheese & Dairy, PLN 2–150 for Sauces & Toppings, PLN 15–500 for Pizza
Accessories, and PLN 5–400 for Pizzeria Supplies. A particular seed may not select
every endpoint in a range.

Product SKUs are unique and repeatable for the same seed and product count. The seed
also controls which template variants are selected and their catalogue prices. The
same products are available to both customer types; there are no segment-specific
catalogs or prices.

### VAT

`product_subcategory_to_vat_rate` must contain exactly one entry for every supported
subcategory. Each configured rate must be `23.00`, `8.00`, `5.00`, or `0.00`; the
illustrative mapping in the configuration example intentionally varies within some
top-level categories. These are configurable synthetic assumptions only, not legal
classifications or tax advice. Product rates are assigned deterministically and copied
to order items as purchase-time snapshots. `shipping_vat_rate` is independent and
defaults to `23.00`.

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
uv run python -m ecommerce_ops.synthetic_data `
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

When `partial_returns` is enabled, return requests select part of an order's items. Receipt
does not change stock; inspection schedules restocking only for accepted, restockable items.
Separately, each generated return has a deterministic 50% chance of a linked refund request.
The 50% selection is per generated return request and is independent of inspection and
restocking outcomes. A linked refund is one gross amount equal to the sum of the returned
items' gross line values, calculated from their order-item purchase snapshots. For a partial
line return, the line discount is prorated by returned quantity; line net and VAT use the
same rounding as order generation. The refund is not allocated across products in the
refund record and cannot exceed the successful payment amount.

Anomalies are disabled by default and have no implicit rates. To enable one, list its
category under `anomalies.enabled` and provide an explicit rate for it under
`anomalies.rates`. Each enabled rate must be finite and greater than 0 and at most 1;
configure a rate of 1 for every eligible record, or omit the category to disable it.
Random selection is stable for the configured seed and source key, including when a run
is resumed. Supported categories are `failed_payment_attempts`, `delayed_shipments`,
`late_arriving_updates`, `duplicate_events`, `partial_returns`, and
`reservation_inconsistencies`.

The categories represent separate operational cases:

- `failed_payment_attempts` creates a retryable failed payment attempt with its own
  payment ID. It does not alter the successful attempt or the order's gross amount.
- `delayed_shipments` schedules confirmed delivery after the immutable
  `promised_delivery_at`, affecting on-time delivery metrics.
- `late_arriving_updates` delays the batch emission of eligible movement and tracking
  rows. Their original `occurred_at` remains unchanged; the existing source
  `created_at` records the later arrival.
- `duplicate_events` creates a second shipment event with matching event content and a
  distinct event ID. Its `anomalies.json` record identifies the original event, so it is
  distinguishable from separate lifecycle events occurring at different times.
- `partial_returns` requests fewer units than the order purchased. Orders with only one
  purchased unit are not eligible because a partial return would be impossible.
- `reservation_inconsistencies` permits a reservation only when available stock is
  insufficient. Only the affected product/warehouse reservation lines are identified
  as anomalous; other order lines and relationships remain subject to normal validation.

Injected cases are written to the batch's `anomalies.json` with the affected entity and
source ID. These records let dataset validation recognize intentional cases without
disabling unrelated relationship, quantity, or lifecycle checks. No source columns or
entities are added.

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

The product VAT mapping must be explicitly supplied in the configuration. The
replenishment quantities/cadence and synthetic catalog, shipping-fee, guest-order, and
return-condition assumptions are generator choices, not claims about actual Polish
retail operations.
