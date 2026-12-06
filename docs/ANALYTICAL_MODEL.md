# Analytical Data Model

## 1. Purpose and modeling principles

This document proposes the initial dimensional model for PostgreSQL, transformed with dbt Core and consumed by Power BI. It uses the source entities and rules in [DATA_DICTIONARY.md](./DATA_DICTIONARY.md), [BUSINESS_PROCESSES.md](./BUSINESS_PROCESSES.md), and [PROJECT_SPECIFICATION.md](./PROJECT_SPECIFICATION.md). Existing source rules are preserved.

The current dbt implementation has 5 dimensions and 6 facts. The proposed `fct_returns`
is not implemented; return-rate and returned-product analysis remain unsupported.
Conversely, the current marts include `dim_carrier`, while this proposal retains carrier
as a shipment attribute. Treat the tables below as design intent, not an as-built
contract; the model YAML files describe the current dbt relations.

The model is deliberately small and uses separate facts for business processes with different grains:

- Declare one precise grain per fact and keep measures additive only at that grain.
- Preserve source identifiers for lineage and reconciliation; use warehouse surrogate keys for dimensions.
- Share conformed dimensions across facts. Do not join detailed fact tables to one another for reporting.
- Keep order, payment, shipment, inventory, and return statuses independent.
- Use order-item purchase-time price, discount, and VAT values for historical sales; do not recalculate sales from current catalogue prices.
- Store monetary measures in PLN. Keep net merchandise, gross order, payment, and refund amounts clearly distinguished.
- Derive reporting dates in the Europe/Warsaw timezone from source timestamps stored in UTC.
- Keep status codes as fact attributes unless a separate status dimension has a specific reporting need.

## 2. Proposed fact tables

| Model | Purpose and exact grain | Source entities and principal measures | Dimension relationships | Type / priority |
|---|---|---|---|---|
| `fct_orders` | Order lifecycle and order-level operational/financial metrics. **One row per order**, including cancelled orders. | `orders`, `order_items`, `payments`, `shipments` (the latter two supply one-order-level lifecycle summaries). Measures: Net Merchandise Sales, merchandise VAT, gross merchandise value, gross shipping fee, Gross Order Value, item-line count, and total item quantity. Retain `order_id` as a degenerate identifier; include current `order_status`, `has_successful_payment`, successful payment timestamp, and shipment status/milestone fields for order-level workflow questions. | Customer; created, cancelled, completed, successful-payment, shipment-created, shipped, and delivered date roles as available. Product is not a dimension of this fact. | Accumulating snapshot; **core**. |
| `fct_order_items` | Product-level sales and quantity analysis. **One row per order item line**. | `order_items`, with `orders` for order context. Measures: ordered quantity, net line value after line discount, line VAT, and gross line value. Preserve the purchase-time unit net price, VAT rate, and line discount. Shipping is excluded; do not allocate it to lines without an agreed allocation rule. | Customer, product, order-created date; retain `order_id` as a degenerate identifier. | Transaction fact; **core**. |
| `fct_payments` | Payment processing and reconciliation. **One row per payment attempt**, whether pending, succeeded, failed, or cancelled. | `payments`; order/customer context from `orders`. Measures: attempted gross PLN amount, attempt count (one per row), and success indicator. Include `payment_method` as a fact attribute, attempt status, and created/processed timestamps. A successful-attempt amount is counted only when status is `succeeded`. | Customer, created date, processed date; retain `payment_id` and `order_id` as degenerate identifiers. | Transaction fact; **core**. |
| `fct_refunds` | Refund processing and refunded-value reporting. **One row per refund request**, including unsuccessful and pending requests. | `refunds`; payment/order/customer context through `payments` and `orders`. Measure: requested gross PLN amount. Include refund status, reason, and nullable `return_id`. Successful-refund measures include only `succeeded` rows. | Customer, requested date, processed date; retain `refund_id`, `payment_id`, `order_id`, and nullable `return_id` as degenerate identifiers. No product key is assigned unless a source allocation is defined. | Transaction fact; **core**. |
| `fct_inventory_movements` | Physical stock movement analysis and physical on-hand reconstruction. **One row per physical stock movement**. | `inventory_movements`. Measure: signed `quantity_change`; preserve movement type, reference type/id, business occurrence time, and source recording time. | Product, warehouse, occurred date (and optionally recorded date for ingestion-lag analysis). | Transaction fact; **core**. |
| `fct_shipments` | Fulfilment and carrier performance. **One row per shipment**; the source rule limits each order to at most one shipment. | `shipments`, with `shipment_events` for event-derived indicators such as whether any delivery-failure event occurred. Include shipment status, `carrier` as a fact attribute, `promised_delivery_at`, actual `shipped_at` and confirmed `delivered_at`, created timestamp, event-derived failure indicator, and durations derived from available timestamps. Carry `promised_delivery_at` through for On-Time Delivery Rate and delivery-delay analysis. | Warehouse, customer via order, and shipment-created/promised/shipped/delivered date roles; retain `shipment_id` and `order_id`. | Accumulating snapshot; **core**. |
| `fct_returns` | Return quantity, reason, inspection, and product analysis. **One row per return item (order-item line within a return request)**, not one row per return header. | `returns`, `return_items`, and `order_items` for product/order context. Measure: returned quantity. A return-item count is a row count; a return-request count is `COUNT(DISTINCT return_id)`. Include request status, reason, inspection status, condition, and restockable indicator. Header-level attributes repeat across item rows and must not be summed or counted as separate requests. | Product, customer via order, requested/received/completed date roles; retain `return_id`, `return_item_id`, `order_id`, and `order_item_id`. | Transaction fact at returned-item grain; **core**. |

### Order header and item facts

Both `fct_orders` and `fct_order_items` are useful because they answer different questions. The former supports order counts, lifecycle milestones, and order totals without multiplying an order by its number of lines. The latter supports product/category sales and unit analysis. Do not sum `fct_orders` values after joining to item lines, or treat the sum of item gross values as including shipping.

`fct_orders` may carry one-row-per-order summaries of payment and shipment state because the source rules permit at most one successful payment and at most one shipment per order. These are explicitly payment/shipment summaries, not substitutes for their statuses or detailed measures. Keep all attempts in `fct_payments` and shipment performance in `fct_shipments`.

### Candidates not modeled as initial facts

- **Inventory reservations:** Do not create a separate initial reservation fact. The source has one current row per reservation but no reservation status history. Current reserved quantity can be derived from active reservations; a transaction fact would not make reliable historical reservation balances possible.
- **Order status events:** `order_status_history` is useful source history, but a separate event fact is not required for the initial order counts and milestones. Add one only if status-transition frequency or transition-by-transition duration becomes a reporting requirement.
- **Shipment events:** Keep event detail available during transformation to derive shipment-level failure indicators and milestones. An event-grain fact is optional if users need tracking-event drill-down or event sequence analysis; event counts must not be used as shipment counts.

## 3. Proposed dimensions

| Model | Purpose, attributes, and source | Key and fact relationships | History strategy |
|---|---|---|---|
| `dim_date` | Shared calendar for operational and financial reporting. Include calendar date, year, quarter, month, week, day, and relevant Polish calendar attributes if required. Source: dates derived from source timestamps, interpreted in Europe/Warsaw. | Integer date key (for example `YYYYMMDD`), with explicit unknown/not-applicable members where needed. Role-play it for each fact timestamp. | No SCD; calendar attributes are stable. |
| `dim_customers` | Registered-customer analysis. Include source customer ID, customer type, and selected current descriptive attributes such as city and company/individual classification. Source: `customers`. Guest orders use a clearly identified anonymous/guest member, not fabricated customer records. | Surrogate customer key; preserve source `customer_id`. Used by orders, order items, payments, refunds, shipments, and returns through their order context. | Type 1 for the initial scope. Order shipping location remains the order-time address snapshot, not the customer's current address. |
| `dim_products` | Product and category analysis. Include source product ID, SKU, name, category, brand, and active indicator. Source: `products`. Do not use current catalogue price as a historical sales measure. | Surrogate product key; preserve source `product_id`. Used by order items, returns, and inventory movements. | Type 1 initially. |
| `dim_warehouses` | Compare stock and movements by fulfilment location. Include source warehouse ID, name, city, and active indicator. Source: `warehouses`. | Surrogate warehouse key; preserve source `warehouse_id`. Used by inventory movements and shipments. | Type 1 initially; warehouse history is not required by the stated questions. |

Use Type 1 for `dim_customers`, `dim_products`, and `dim_warehouses` initially. The source does not provide dedicated product attribute history, and Type 1 avoids unnecessary history machinery. Product SCD Type 2 may be introduced later if the generator and ingestion process explicitly retain meaningful product attribute changes. `payment_method` and `carrier` remain attributes on their respective facts; separate dimensions may be introduced later if their attributes or governance requirements justify them.

Do not add separate order-status, payment-status, refund-status, shipment-status, return-status, movement-type, payment-method, or carrier dimensions initially. These are process-specific attributes best retained on their respective facts. A separate dimension can be considered later if shared definitions, additional descriptive attributes, or governed classifications warrant it.

## 4. Relationships and cardinalities

Dimensions filter facts through one-to-many relationships, with a dimension row on the one side and fact rows on the many side. Use single-direction dimension-to-fact filtering in the Power BI semantic model.

- Customer to orders: one customer to zero or many orders; an order has zero or one registered customer.
- Order to order items: one order to one or many item lines.
- Order to payment attempts: one order to zero or many attempts; at most one attempt succeeds.
- Payment to refunds: one payment to zero or many refund requests.
- Order to shipment: one order to zero or one shipment.
- Order to returns: one order to zero or many return requests; one request to one or many return items.
- Order item to return items: one order item to zero or many return-item rows across requests, subject to the source rule that total returned quantity cannot exceed purchased quantity.
- Product and warehouse to movements: each product/warehouse can have many movements.
- Product and warehouse to reservations: current reservation rows can be aggregated by product/warehouse; they are not a historical movement series.

Conformed dimensions (especially date, customer, product, and warehouse) let a report compare separate facts without joining fact rows. Retain source/business identifiers such as `order_id`, `payment_id`, `return_id`, and `shipment_id` for drill-through and reconciliation, not as a reason to sum measures across a fact-to-fact join.

### Promised delivery timestamp

`shipments.promised_delivery_at` is an approved, nullable `TIMESTAMPTZ` source field stored in UTC. It captures the original delivery promise communicated to the customer when the shipment is created. Later delivery-estimate changes must not overwrite it. It is distinct from `shipped_at`, the actual dispatch timestamp, and `delivered_at`, the actual confirmed delivery timestamp.

`fct_shipments` carries `promised_delivery_at` through for On-Time Delivery Rate and delivery-delay analysis by comparing it with confirmed `delivered_at`. For a delivered shipment with both timestamps, it is on time when `delivered_at <= promised_delivery_at`; an on-time-rate denominator for failed or undelivered shipments still needs an agreed policy.

## 5. Fan-out, double counting, and financial interpretation

- **Orders versus items:** Count orders and sum order totals only from `fct_orders`; sum units and line sales only from `fct_order_items`. Item-level rows repeat the parent order ID, not the order-level measures.
- **Payment attempts versus paid orders:** `fct_payments` counts attempts. Failed, pending, and cancelled attempts are not successful payment value. Count successful payments by successful rows/amount; count paid orders distinctly by order ID or use the one-row-per-order success flag in `fct_orders`. Never infer payment success from order status.
- **Payments and refunds:** Refunds are a separate process and fact. Use successful refunds only for refunded value. A payment may have multiple refunds, so joining payments and refunds and summing payment amount can multiply it. Calculate payment and refund measures independently, then compare/aggregate at a common grain.
- **Refunds and returns:** `fct_returns` measures returned-item quantities; `fct_refunds` measures gross refund requests/transactions. Linkage is optional at return-header level via `return_id`; one return may have multiple refunds and a refund is not allocated to return items/products. Do not join the two detailed facts and sum both measures. Returned quantity is summed from return-item rows; return-item count is a row count; return-request count is `COUNT(DISTINCT return_id)`. Header-level return attributes repeat across return-item rows and must not be summed or counted as independent requests. Keep refund amounts separate from returned-item quantities.
- **Shipments:** The one-order-one-shipment rule makes shipment summary fields safe on `fct_orders`, but shipment counts, carrier rates, and durations belong to `fct_shipments`. Do not count shipment events as shipments.
- **Inventory:** Physical movement quantities are signed deltas and sum to on-hand only at a product/warehouse (and as-of-time) grain. Reservations do not change physical stock. Never add active reserved quantities to movement deltas as though they were movements.
- **Financial terminology:** **Net Merchandise Sales** is order-item net value after line discounts, before returns. **Gross Order Value** is discounted gross merchandise value plus gross shipping fee. **Net Collected Gross Cash** is successful gross payments minus successful gross refunds. It is not “Net Revenue.” Accounting net revenue after returns cannot be calculated reliably without refund VAT and product/order-item allocation. Do not add accounting entities or logic to this model.

## 6. Historical inventory approach

For current stock, derive values per product and warehouse:

- `on_hand` = sum of signed `fct_inventory_movements.quantity_change`.
- `reserved` = sum of quantities on source reservations currently in `active` status.
- `available` = `on_hand - reserved`.

This supports current physical, reserved, and available stock, low/negative availability checks, and movement analysis without a separate balance fact. Reserving stock does not reduce `on_hand`; shipment outbound movements do. Accepted, restockable returns affect physical stock only when an inbound movement is recorded.

Historical physical stock can be reconstructed from cumulative movements using `occurred_at`. Historical reserved and available stock cannot be reconstructed from the documented reservation source because it stores current status and has no status history. Do not present current reservations as historical facts.

A daily product/warehouse inventory snapshot is optional, not part of the initial core. It becomes valuable if Power BI needs efficient day-over-day stock and availability trends or historical reserved balances. It must be captured at a defined daily cutoff, and should be treated as an accumulating source of observed balances; it cannot be backfilled accurately for past reservation states from the current reservation table alone. Until then, report current stock from movements plus active reservations and historical movement flows separately.

The synthetic dataset must initialize stock with opening inventory movements. Include those movements in the inventory movement history so cumulative quantities produce the correct physical stock from the beginning of the generated historical period. Do not add a separate inventory-balance source entity.

## 7. Business-question coverage

| Business question | Required model components |
|---|---|
| Orders created, cancelled, and completed | `fct_orders` and its created/cancelled/completed date roles and current order status. |
| Orders paid | Successful rows in `fct_payments`, or the order-grain success indicator in `fct_orders`; these represent different counts (attempts/payments versus orders). |
| Paid but not shipped | `fct_orders` one-row-per-order success summary and shipment status/dispatched milestone. Payment and order statuses remain independent. |
| Order processing, delivery transit, and total order lead times | `fct_orders` and `fct_shipments` timestamps: Order Processing Time = `shipped_at - orders.created_at`; Delivery Transit Time = `delivered_at - shipped_at`; Total Order Lead Time = `delivered_at - orders.created_at`. Calculate each only when both timestamps for that duration are available. |
| Gross order value | `fct_orders` for order-level value, or `fct_order_items` for product-line gross value plus a separately reported shipping component. |
| Successful payment value and refund value | Successful rows in `fct_payments` and successful rows in `fct_refunds`, reported separately and optionally compared as net collected gross cash. |
| Current physical, reserved, and available stock; low/negative availability | `fct_inventory_movements`, current active `inventory_reservations`, and product/warehouse aggregation using `dim_products` and `dim_warehouses`. |
| Products/warehouses with most movements | `fct_inventory_movements`, `dim_products`, `dim_warehouses`, and `dim_date`. Use signed net change or absolute movement volume as explicitly chosen measures. |
| Delivery time, on-time performance, and carrier performance | `fct_shipments`, with `carrier` as an attribute, `dim_warehouses`, and shipment date roles. Failure history can be summarized from shipment events. The approved `promised_delivery_at` field enables comparison of actual and promised delivery timestamps. |
| Return rate and frequently returned products | `fct_returns`, `fct_order_items`, `dim_products`, and date/customer dimensions. Aggregate sales and returns independently to a compatible product/time grain before deriving a rate. Sum returned quantity for a quantity-based rate; use distinct return IDs for request counts. |
| Refund value associated with returns | Successful `fct_refunds` with non-null `return_id`, reported separately from `fct_returns` quantities; no product allocation is available from the source rules. |

### Fulfilment and delivery duration definitions

- **Order Processing Time** = `shipped_at - orders.created_at`
- **Delivery Transit Time** = `delivered_at - shipped_at`
- **Total Order Lead Time** = `delivered_at - orders.created_at`

Calculate each duration only when both of its required timestamps are available. These definitions use existing source timestamps; no `fulfilled_at` field is proposed.

## 8. Core and optional components

**Initial core facts:** `fct_orders`, `fct_order_items`, `fct_payments`, `fct_refunds`, `fct_inventory_movements`, `fct_shipments`, and `fct_returns`.

**Initial core dimensions:** `dim_date`, `dim_customers`, `dim_products`, and `dim_warehouses`.

`payment_method` on `fct_payments` and `carrier` on `fct_shipments` remain fact attributes. Separate dimensions for either may be introduced later if their attributes or governance requirements justify them.

**Optional later additions:** a daily product/warehouse inventory snapshot; reservation lifecycle history or a reservation fact if source history is added; shipment-event fact for event-level analysis; order-status-event fact if transition analysis is required. These are not prerequisites for the initial reporting scope.

## 9. Open questions, data gaps, and assumptions

These are modeling limitations or decisions to confirm.

The preliminary planned-facts list in `DATA_DICTIONARY.md` already identifies the order, order-item, payment-attempt, shipment, inventory-movement, and returned-item grains. This proposal makes the return-item grain explicit, adds `fct_refunds` because refunds are an independent financial process, and does not promote reservations to a historical fact because their lifecycle is not retained.

1. **Accounting net revenue:** Net Collected Gross Cash is defined, but accounting net revenue after returns remains unsupported without refund VAT and product/order-item allocation.
2. **Refund-to-return allocation:** A refund may link to one return request, not to one or more returned items or products. Product-level refund value is therefore unsupported without a source allocation rule.
3. **Historical reservations:** Reservations have current status only. Historical reserved stock requires captured daily snapshots or source status history.
4. **Product attribute history:** Keep Type 1 initially. Type 2 may be reconsidered only if the generator and ingestion process explicitly retain meaningful product attribute changes.
5. **Inventory movement references:** `reference_type`/`reference_id` are polymorphic and optional, so they do not guarantee a relational link to an order, return item, or shipment. Use them for lineage/reconciliation with validation, not as guaranteed foreign keys.
6. **Zero-stock combinations:** Confirm whether reports must show every product/warehouse pair, including pairs with no movement or reservation rows. If so, the current-position aggregate needs an explicit product-by-warehouse reporting population.

The KPI Catalog is authoritative for On-Time Delivery Rate and Return Request Rate:

- On-Time Delivery Rate is an observed delivered-shipment rate using `shipments.delivered_at <= shipments.promised_delivery_at`; failed and undelivered shipments are excluded.
- Return Request Rate counts distinct delivered-cohort orders that have at least one distinct `return_id`; return-item rows and later return statuses do not change the numerator.
