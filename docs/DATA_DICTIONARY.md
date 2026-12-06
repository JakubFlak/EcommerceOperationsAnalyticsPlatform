
# Data Dictionary

## 1. Purpose

This document defines the approved business source entities and distinguishes them from
implemented analytical facts and dimensions. The 14 business entities are implemented
as tables in PostgreSQL's `raw` schema. The separate technical control table
`raw.ingestion_batches` is documented in [RAW_SCHEMA.md](./RAW_SCHEMA.md), not treated
as a business source entity.

The dbt project defines all 14 business tables as sources and contains 12 staging views,
4 intermediate views, 5 dimensions, and 6 facts. `returns` and `return_items` are
currently source-only; return-rate and returned-product analytics are not implemented.
The planned fact definitions below do not imply that every proposed fact has been built.

## 2. Source Entities

The source model describes entities as they exist in the independent operational systems. Source identifiers are preserved for lineage and reconciliation.

There are exactly five implemented source domains: E-commerce, Payments, WMS /
Inventory, Logistics, and Returns.

### 2.1 E-commerce Source Entities

#### customers

| Field | Type | Notes |
|---|---|---|
| customer_id | BIGINT PK | Stable source identifier |
| first_name | VARCHAR(100) | |
| last_name | VARCHAR(100) | |
| email | VARCHAR(255) | Unique only if guaranteed by the source |
| phone | VARCHAR(30) | Nullable |
| city | VARCHAR(100) | Nullable |
| postal_code | VARCHAR(10) | Nullable |
| customer_type | VARCHAR(20) | `individual` / `business` |
| company_name | VARCHAR(255) | Nullable |
| tax_id | VARCHAR(20) | Nullable |
| created_at | TIMESTAMPTZ | Source creation time |
| updated_at | TIMESTAMPTZ | Source update time |

#### products

| Field | Type | Notes |
|---|---|---|
| product_id | BIGINT PK | |
| sku | VARCHAR(50) UNIQUE | |
| product_name | VARCHAR(255) | |
| category | VARCHAR(100) | Initial PizzaLab product taxonomy; see [PROJECT_SPECIFICATION.md](./PROJECT_SPECIFICATION.md) |
| brand | VARCHAR(100) | Nullable |
| unit_price_net | NUMERIC(12,2) | Current catalogue price |
| vat_rate | NUMERIC(4,2) | Product catalogue VAT rate; supported values are 23.00, 8.00, 5.00, and 0.00 |
| is_active | BOOLEAN | |
| created_at | TIMESTAMPTZ | |
| updated_at | TIMESTAMPTZ | |

Gross catalogue prices are derived analytically from `unit_price_net` and `vat_rate`.

Each product has one VAT rate assigned deterministically through an explicit, configurable product-level mapping, which may be based on product subcategories or individual products. The six broad top-level categories do not imply one common VAT rate for every product in a category. The mapping will be configured during Stage 1 and represents simplified synthetic assumptions, not legally authoritative VAT classifications.

#### orders

| Field | Type | Notes |
|---|---|---|
| order_id | BIGINT PK | |
| customer_id | BIGINT FK | Nullable for guest checkout |
| created_at | TIMESTAMPTZ | Order placement time |
| order_status | VARCHAR(30) | Current order status: `created`, `confirmed`, `processing`, `shipped`, `delivered`, or `cancelled` |
| shipping_city | VARCHAR(100) | Shipping address snapshot |
| shipping_postal_code | VARCHAR(10) | Shipping address snapshot |
| shipping_address | VARCHAR(255) | Shipping address snapshot |
| shipping_fee_net | NUMERIC(12,2) | |
| shipping_vat_rate | NUMERIC(4,2) | VAT rate for the separately priced shipping service; defaults to 23.00% and is configurable as a generator input |
| cancelled_at | TIMESTAMPTZ | Nullable |
| completed_at | TIMESTAMPTZ | Nullable |
| updated_at | TIMESTAMPTZ | Source update time |

The order header does not store independent order totals or a gross shipping fee. Totals are derived from order items and shipping.

#### order_items

| Field | Type | Notes |
|---|---|---|
| order_item_id | BIGINT PK | |
| order_id | BIGINT FK | |
| product_id | BIGINT FK | |
| quantity | INTEGER | Positive integer |
| unit_price_net | NUMERIC(12,2) | Purchase-time price snapshot |
| vat_rate | NUMERIC(4,2) | Purchase-time snapshot of the product VAT rate; historical values do not change when the catalogue changes |
| discount_amount_net | NUMERIC(12,2) | Net discount for the entire line |
| created_at | TIMESTAMPTZ | |
| updated_at | TIMESTAMPTZ | Nullable |

#### order_status_history

| Field | Type | Notes |
|---|---|---|
| order_status_history_id | BIGINT PK | |
| order_id | BIGINT FK | |
| order_status | VARCHAR(30) | Status after transition: `created`, `confirmed`, `processing`, `shipped`, `delivered`, or `cancelled` |
| changed_at | TIMESTAMPTZ | Time of transition |

This is a simple append-only status history, not full event sourcing. `orders.order_status` represents the current status.

The approved transition rules are:

| Current status | Allowed next statuses |
|---|---|
| `created` | `confirmed`, `cancelled` |
| `confirmed` | `processing`, `cancelled` |
| `processing` | `shipped`, `cancelled` |
| `shipped` | `delivered` |
| `delivered` | terminal |
| `cancelled` | terminal |

A successful payment is required before the order status may transition to `processing`. Payment, inventory reservation, shipment, and return statuses remain independent. Shipment creation is not an order status, cancellation after shipment is not allowed, and returns or refunds do not add order statuses.

### 2.2 Payment Provider Source Entities

#### payments

| Field | Type | Notes |
|---|---|---|
| payment_id | BIGINT PK | Stable source identifier for one payment attempt |
| order_id | BIGINT FK | Reference to `orders.order_id` |
| payment_method | VARCHAR(30) | Example: `card`, `blik`, `bank_transfer` |
| amount_gross | NUMERIC(12,2) | Gross attempted payment amount in PLN |
| payment_status | VARCHAR(20) | `pending`, `succeeded`, `failed`, or `cancelled` |
| provider_reference | VARCHAR(255) | Nullable external payment reference |
| created_at | TIMESTAMPTZ | When the payment attempt was initiated |
| processed_at | TIMESTAMPTZ | Nullable timestamp when the attempt reached a final state |
| updated_at | TIMESTAMPTZ | Nullable timestamp of the latest source update |

The grain is one row per payment attempt.

- One order may have multiple payment attempts.
- An order may have at most one successful payment.
- Every attempt covers the full gross order amount.
- A failed or cancelled attempt may be followed by another attempt.
- A pending payment has no final processing timestamp.
- A successful payment must have `processed_at`.
- Payment status is independent from order status.

#### refunds

| Field | Type | Notes |
|---|---|---|
| refund_id | BIGINT PK | Stable source identifier for one refund request |
| payment_id | BIGINT FK | Reference to `payments.payment_id` |
| return_id | BIGINT FK | Nullable reference to `returns.return_id` for traceability; null for refunds unrelated to customer returns |
| amount_gross | NUMERIC(12,2) | Gross refund amount in PLN |
| refund_status | VARCHAR(20) | `pending`, `succeeded`, `failed`, or `cancelled` |
| reason | VARCHAR(100) | Nullable; example values are `customer_return`, `order_cancellation`, or `other` |
| requested_at | TIMESTAMPTZ | When the refund was requested |
| processed_at | TIMESTAMPTZ | Nullable timestamp when the refund reached a final state |
| updated_at | TIMESTAMPTZ | Nullable timestamp of the latest source update |

The grain is one row per refund request.

- Refunds may reference only successful payments.
- Multiple refunds may reference the same payment.
- A refund may optionally reference one customer return. Refunds for order cancellation or other reasons have a null `return_id`.
- Refunds may be partial or full.
- The sum of successful refunds must not exceed the original successful payment amount.
- Pending, failed, and cancelled refunds do not count toward the refunded amount.

Refund traceability to a customer return is optional through `refunds.return_id`; this link does not make Refunds or Returns responsible for each other's processes.

### 2.3 Warehouse Management System Source Entities

#### warehouses

| Field | Type | Notes |
|---|---|---|
| warehouse_id | BIGINT PK | Stable source identifier |
| warehouse_name | VARCHAR(255) | Readable warehouse name |
| city | VARCHAR(100) | Warehouse city in Poland |
| is_active | BOOLEAN | Whether the warehouse is currently active |
| created_at | TIMESTAMPTZ | Warehouse creation timestamp |

The grain is one row per warehouse. The model stores no warehouse zones, bins, shelves, or location hierarchies.

#### inventory_movements

| Field | Type | Notes |
|---|---|---|
| movement_id | BIGINT PK | Stable source identifier for one movement |
| warehouse_id | BIGINT FK | Reference to `warehouses.warehouse_id` |
| product_id | BIGINT FK | Reference to `products.product_id` |
| movement_type | VARCHAR(30) | Example: `inbound`, `outbound`, or `adjustment` |
| quantity_change | INTEGER | Signed physical-stock change; positive increases stock and negative decreases stock |
| reference_type | VARCHAR(50) | Nullable process reference, such as `order`, `return`, or `manual_adjustment` |
| reference_id | BIGINT | Nullable identifier of the related source record |
| occurred_at | TIMESTAMPTZ | When the movement happened |
| created_at | TIMESTAMPTZ | When the source system recorded the movement |

The grain is one row per physical inventory change.

- Positive `quantity_change` increases on-hand stock.
- Negative `quantity_change` decreases on-hand stock.
- Zero quantity changes are not allowed.
- Movements are append-only historical records.
- Corrections are recorded as new adjustment movements rather than edits to historical movements.
- The model does not persist a separate inventory balance entity.

#### inventory_reservations

| Field | Type | Notes |
|---|---|---|
| reservation_id | BIGINT PK | Stable source identifier for one reservation |
| order_id | BIGINT FK | Reference to `orders.order_id` |
| warehouse_id | BIGINT FK | Reference to `warehouses.warehouse_id` |
| product_id | BIGINT FK | Reference to `products.product_id` |
| quantity | INTEGER | Positive reserved quantity |
| reservation_status | VARCHAR(20) | `active`, `released`, `fulfilled`, or `cancelled` |
| created_at | TIMESTAMPTZ | When the reservation was created |
| updated_at | TIMESTAMPTZ | Nullable latest source update timestamp |
| released_at | TIMESTAMPTZ | Nullable timestamp when released, fulfilled, or cancelled |

The grain is one row per product quantity reservation for an order and warehouse.

- Only reservations with status `active` count toward reserved stock.
- Released, fulfilled, and cancelled reservations do not count toward current reserved stock.
- A reservation does not directly reduce physical stock.
- When goods are shipped, physical stock is reduced through an outbound `inventory_movement`.
- In normal operation, reservations should not exceed available physical stock.
- Occasional reservation excesses may be generated deliberately for data-quality analysis.
- The model does not maintain a separate reservation history table.

### Inventory Calculations

- `on_hand` is the sum of `inventory_movements.quantity_change` for a product and warehouse.
- `reserved` is the sum of `inventory_reservations.quantity` for active reservations for a product and warehouse.
- `available` is `on_hand - reserved`.

These values are derived analytically and are not stored on warehouse, movement, or reservation source records.

Physical stock, reserved stock, and available stock must be calculated per product and warehouse. Historical inventory snapshots are not part of the source model.

### 2.4 Relationships

- One customer can have many orders.
- An order can have zero or one registered customer because guest checkout is supported.
- An order can have many order items.
- A product can appear in many order items.
- An order can have many status history records.
- An order can have many payment attempts.
- An order can have at most one successful payment.
- A successful payment can have many refund requests.
- One warehouse can have many inventory movements and reservations.
- A product can have movements and reservations at many warehouses.
- An order can have many inventory reservations.
- An order can have at most one shipment.
- A shipment belongs to one warehouse and has many shipment events.

### 2.5 Timestamp and Update Semantics

- `TIMESTAMPTZ` timestamps use UTC storage and interpretation. Reporting dates are derived using the Europe/Warsaw timezone.
- `created_at` means source creation time.
- `updated_at` means the last source update time.
- Catalogue prices and VAT rates may change on `products`; existing `order_items` retain the purchase-time values.
- Shipping address fields on `orders` are purchase-time snapshots.
- `order_status_history` is append-only.
- `orders.order_status` is a current-status convenience field and must not be treated as the status of payment, inventory, fulfilment, delivery, or returns.
- Payment attempts use `created_at`, `processed_at`, and optional `updated_at`.
- Refund requests use `requested_at`, `processed_at`, and optional `updated_at`.
- Warehouse, movement, and reservation timestamps use `TIMESTAMPTZ` and UTC storage and interpretation.
- Inventory movements use `occurred_at` for the business event and `created_at` for source recording time.
- Reservation lifecycle updates use `updated_at` and, where applicable, `released_at`.
- Shipment events use `occurred_at` for the business event and `created_at` for source recording time.
- `shipped_at` and `delivered_at` are set only when their respective milestones occur.

### 2.6 Logistics Provider Source Entities

#### shipments

| Field | Type | Notes |
|---|---|---|
| shipment_id | BIGINT PK | Stable source identifier |
| order_id | BIGINT FK UNIQUE | Reference to `orders.order_id`; one shipment per order |
| warehouse_id | BIGINT FK | Reference to `warehouses.warehouse_id` |
| carrier | VARCHAR(100) | Carrier name; example values include `InPost`, `DPD`, `DHL`, or `Poczta Polska` |
| tracking_number | VARCHAR(255) | Nullable tracking identifier |
| shipment_status | VARCHAR(30) | Current shipment status |
| promised_delivery_at | TIMESTAMPTZ | Nullable; UTC delivery estimate communicated to the customer when the shipment is created; immutable promise snapshot |
| shipped_at | TIMESTAMPTZ | Nullable dispatch timestamp |
| delivered_at | TIMESTAMPTZ | Nullable delivery confirmation timestamp |
| created_at | TIMESTAMPTZ | Shipment creation timestamp |
| updated_at | TIMESTAMPTZ | Nullable latest source update timestamp |

The grain is one row per shipment. Each shipment fulfils one order and belongs to one warehouse.

The approved shipment status enum is:

- `created`
- `label_created`
- `in_transit`
- `out_for_delivery`
- `delivered`
- `delivery_failed`
- `returned_to_sender`
- `cancelled`

Allowed shipment status transitions are:

| Current status | Allowed next statuses |
|---|---|
| `created` | `label_created`, `cancelled` |
| `label_created` | `in_transit`, `cancelled` |
| `in_transit` | `out_for_delivery`, `delivery_failed`, `returned_to_sender` |
| `out_for_delivery` | `delivered`, `delivery_failed` |
| `delivery_failed` | `out_for_delivery`, `returned_to_sender` |
| `delivered` | terminal |
| `returned_to_sender` | terminal |
| `cancelled` | terminal |

- One order can have at most one shipment.
- The shipment must reference an existing order and warehouse.
- Tracking numbers may be absent when the shipment is created.
- `in_transit` means the shipment has actually been dispatched. Cancellation is not allowed after dispatch.
- `delivery_failed` is not necessarily terminal; another delivery attempt may occur. `returned_to_sender` is terminal in the initial scope.
- Delivery failure or return to sender does not automatically trigger a refund.
- Physical inventory decreases at dispatch, not at shipment creation or delivery; dispatch records an outbound inventory movement.
- `promised_delivery_at` records the delivery date and time communicated to the customer when the shipment is created. It is stored in UTC and preserves that original promise; subsequent estimate changes must not overwrite it.
- `shipped_at` is the actual dispatch timestamp and is populated when the shipment is dispatched.
- `delivered_at` is the actual confirmed delivery timestamp and is populated only after delivery is confirmed.
- Comparing `promised_delivery_at` with `delivered_at` supports on-time delivery measurement and delivery delay analysis.
- Shipment status is independent of order, payment, inventory, and return status.
- Carrier is a simple shipment attribute; there is no separate carriers source entity.

#### shipment_events

| Field | Type | Notes |
|---|---|---|
| shipment_event_id | BIGINT PK | Stable source identifier |
| shipment_id | BIGINT FK | Reference to `shipments.shipment_id` |
| event_type | VARCHAR(30) | Simplified lifecycle event corresponding to shipment progress |
| event_description | VARCHAR(255) | Nullable short description |
| event_location | VARCHAR(255) | Nullable city or location |
| occurred_at | TIMESTAMPTZ | When the event occurred |
| created_at | TIMESTAMPTZ | When the source system recorded the event |

The grain is one row per shipment tracking or status event.

- A shipment may have multiple events.
- Events are append-only historical records.
- New events do not overwrite previous events.
- `shipments.shipment_status` is the convenient current status.
- `shipment_events` preserves the historical event sequence.
- There is no separate event type lookup table.

### 2.7 Returns Management Source Entities

#### returns

| Field | Type | Notes |
|---|---|---|
| return_id | BIGINT PK | Stable source identifier |
| order_id | BIGINT FK | Reference to `orders.order_id` |
| return_status | VARCHAR(20) | `requested`, `approved`, `rejected`, `received`, `inspected`, `completed`, or `cancelled` |
| return_reason | VARCHAR(50) | `changed_mind`, `wrong_product`, `damaged`, `not_as_described`, or `other` |
| requested_at | TIMESTAMPTZ | When the customer requested the return |
| received_at | TIMESTAMPTZ | Nullable when the retailer received the goods |
| completed_at | TIMESTAMPTZ | Nullable when the return process was completed |
| created_at | TIMESTAMPTZ | Source record creation timestamp |
| updated_at | TIMESTAMPTZ | Nullable latest source update timestamp |

The grain is one row per return request.

Allowed return status transitions are:

| Current status | Allowed next statuses |
|---|---|
| `requested` | `approved`, `rejected`, `cancelled` |
| `approved` | `received`, `cancelled` |
| `received` | `inspected` |
| `inspected` | `completed` |
| `rejected` | terminal |
| `completed` | terminal |
| `cancelled` | terminal |

- One order may have multiple return requests.
- A return request belongs to exactly one order.
- A return request contains one or more return items.
- Partial returns are supported.
- Return status represents the overall request; inspection outcome and restockability are recorded separately on each return item.
- Completing a return does not imply a successful refund. Refunds are owned by the Payments domain and are not stored in return entities.
- A return request alone does not increase physical inventory. Only accepted and restockable quantities may generate an inbound inventory movement after inspection.
- A rejected or cancelled return does not result in a successful refund or inventory restocking.
- Refund amounts are owned by the Payments domain and are not stored here.

#### return_items

| Field | Type | Notes |
|---|---|---|
| return_item_id | BIGINT PK | Stable source identifier |
| return_id | BIGINT FK | Reference to `returns.return_id` |
| order_item_id | BIGINT FK | Reference to `order_items.order_item_id` |
| quantity | INTEGER | Positive quantity being returned |
| item_condition | VARCHAR(20) | `unopened`, `opened`, or `damaged` |
| restockable | BOOLEAN | Whether the item is suitable for sellable inventory |
| inspection_status | VARCHAR(20) | `pending`, `accepted`, or `rejected` |
| created_at | TIMESTAMPTZ | Source record creation timestamp |
| updated_at | TIMESTAMPTZ | Nullable latest source update timestamp |

The grain is one row per order-item line within a return request.

- Each return item references an existing order item.
- The referenced order item must belong to the same order as the associated return request.
- Quantity must be positive.
- The sum of quantities across all return requests must not exceed the purchased quantity of the original order item.
- A returned item is not automatically restockable.
- Only accepted and restockable quantities may generate an inbound inventory movement.
- Damaged or non-restockable quantities do not increase sellable inventory.

### 2.8 Relationships

- One customer can have many orders.
- An order can have zero or one registered customer because guest checkout is supported.
- An order can have many order items.
- A product can appear in many order items.
- An order can have many status history records.
- An order can have many payment attempts.
- An order can have at most one successful payment.
- A successful payment can have many refund requests.
- An order can have many inventory reservations.
- An order can have at most one shipment.
- A shipment belongs to one warehouse and has many shipment events.
- An order can have many return requests.
- A return request can contain many return items.
- A return item must reference an order item from the same order.
- A successful payment refund may optionally reference a customer return.

### 2.9 Timestamp and Update Semantics

- `TIMESTAMPTZ` timestamps use UTC storage and interpretation. Reporting dates are derived using the Europe/Warsaw timezone.
- `created_at` means source creation time.
- `updated_at` means the latest source update time.
- Return request timestamps use `requested_at`, `received_at`, `completed_at`, and optional `updated_at`.
- No `inspected_at` field is defined for the inspection milestone.
- Return item timestamps use `created_at` and optional `updated_at`.
- Return status changes are represented by the current `return_status` convenience field; no separate return status history entity is used.

#### Status-definition gaps

Some documented enums or transitions remain incomplete:

- **Order:** the approved enum and transition matrix are documented above. `order_status` remains separate from payment, inventory, shipment, and return states.
- **Payment:** `pending`, `succeeded`, `failed`, and `cancelled` are defined. Pending-to-final transitions are not otherwise constrained, although successful payments require `processed_at`; retries and independence from order status are documented.
- **Refund:** `pending`, `succeeded`, `failed`, and `cancelled` are defined. Valid transition rules are not specified; successful refunds require a successful parent payment and cannot make the successful refund total exceed the payment amount.
- **Shipment:** the approved enum and transition matrix are documented above.
- **Return:** the approved enum and transition matrix are documented above. The source has no inspection milestone timestamp or separate return status history; `return_status` records only the current status, while item-level inspection outcomes and restockability remain distinct.

### 2.10 Cross-Domain Responsibilities

- Payments owns refund requests and successful refund amounts. `refunds.return_id` is an optional foreign key that links a customer-return-related refund to `returns.return_id`. It remains nullable because refunds may be caused by order cancellation or other reasons.
- Inventory owns physical stock changes. Accepted and restockable return quantities may generate an inbound inventory movement, while damaged or non-restockable quantities do not.
- Returns reference existing orders and order items. They do not duplicate customer, product, gross price, payment, or refund details.


## 3. Planned Analytical Facts

| Model | Grain | Description |
|---|---|---|
| fct_orders | One row per order | Order-level business metrics |
| fct_order_items | One row per order item | Product-level sales and quantity analysis |
| fct_payments | One row per payment attempt | Payment processing and reconciliation |
| fct_returns | One row per returned order item | Returns and refund analysis |
| fct_shipments | One row per shipment | Fulfillment and delivery performance |
| fct_inventory_movements | One row per inventory movement | Stock movement analysis |

## 4. Planned Dimensions

| Model | Description |
|---|---|
| dim_customers | Customer attributes |
| dim_products | Product attributes and categories |
| dim_date | Calendar attributes |
| dim_warehouses | Warehouse information |
| dim_payment_methods | Payment method classification |

## 5. Modeling Principles

### Grain

Every fact table must represent one clearly defined business event or entity at a consistent level of detail.

Different grains must not be mixed in a single fact table.

### Keys

Source identifiers will be preserved for lineage and reconciliation.

Surrogate keys will be introduced in the analytical layer where appropriate.

### Historical Attributes

Slowly Changing Dimension Type 2 will be considered for attributes where historical changes affect analytical interpretation.

### Financial Measures

The source model uses Polish PLN amounts only. Monetary amounts use `NUMERIC(12,2)`, and VAT rates use `NUMERIC(4,2)`. E-commerce, payment, and refund gross amounts are represented in PLN.

- The synthetic generator supports product VAT rates of 23.00%, 8.00%, 5.00%, and 0.00%.
- Each product receives one rate from the explicit, configurable product-level mapping; rates are copied to order items as purchase-time snapshots and are not randomly reassigned per item.
- Shipping is treated as a separately priced delivery service with its own VAT rate, defaulting to 23.00% and configurable as a generator input. This is a synthetic-project simplification, not a complete implementation of Polish tax rules.
- Net prices and net discounts are authoritative source values.
- VAT and gross values are derived analytically.
- Calculations use consistent two-decimal rounding.
- Order line net value = `quantity * unit_price_net - discount_amount_net`.
- Line VAT = `ROUND(line_net * vat_rate / 100, 2)`.
- Line gross = `line_net + line VAT`.
- Shipping gross = `shipping_fee_net + ROUND(shipping_fee_net * shipping_vat_rate / 100, 2)`.

Gross catalogue prices and gross shipping fees are not stored in the source entities.

For payment reconciliation, `payments.amount_gross` must equal the order's derived gross order total for each attempt. Refunded amounts use gross PLN values from `refunds.amount_gross`.

## 6. Open Modeling Questions

- Which dimensions require SCD Type 2?
