
# Data Dictionary

## 1. Purpose

This document defines the approved core e-commerce source entities and distinguishes them from planned analytical facts and dimensions.

The initial source definitions will be implemented in later stages; future source domains and analytical models remain conceptual until physical design is completed.

## 2. Source Entities

The source model describes entities as they exist in the independent operational systems. Source identifiers are preserved for lineage and reconciliation.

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
| category | VARCHAR(100) | |
| brand | VARCHAR(100) | Nullable |
| unit_price_net | NUMERIC(12,2) | Current catalogue price |
| vat_rate | NUMERIC(4,2) | Example: 23.00; no floating-point storage |
| is_active | BOOLEAN | |
| created_at | TIMESTAMPTZ | |
| updated_at | TIMESTAMPTZ | |

Gross catalogue prices are derived analytically from `unit_price_net` and `vat_rate`.

#### orders

| Field | Type | Notes |
|---|---|---|
| order_id | BIGINT PK | |
| customer_id | BIGINT FK | Nullable for guest checkout |
| created_at | TIMESTAMPTZ | Order placement time |
| order_status | VARCHAR(30) | Current order status |
| shipping_city | VARCHAR(100) | Shipping address snapshot |
| shipping_postal_code | VARCHAR(10) | Shipping address snapshot |
| shipping_address | VARCHAR(255) | Shipping address snapshot |
| shipping_fee_net | NUMERIC(12,2) | |
| shipping_vat_rate | NUMERIC(4,2) | |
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
| vat_rate | NUMERIC(4,2) | Purchase-time VAT snapshot |
| discount_amount_net | NUMERIC(12,2) | Net discount for the entire line |
| created_at | TIMESTAMPTZ | |
| updated_at | TIMESTAMPTZ | Nullable |

#### order_status_history

| Field | Type | Notes |
|---|---|---|
| order_status_history_id | BIGINT PK | |
| order_id | BIGINT FK | |
| order_status | VARCHAR(30) | Status after transition |
| changed_at | TIMESTAMPTZ | Time of transition |

This is a simple append-only status history, not full event sourcing. `orders.order_status` represents the current status.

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
| amount_gross | NUMERIC(12,2) | Gross refund amount in PLN |
| refund_status | VARCHAR(20) | `pending`, `succeeded`, `failed`, or `cancelled` |
| reason | VARCHAR(100) | Nullable; example values are `customer_return`, `order_cancellation`, or `other` |
| requested_at | TIMESTAMPTZ | When the refund was requested |
| processed_at | TIMESTAMPTZ | Nullable timestamp when the refund reached a final state |
| updated_at | TIMESTAMPTZ | Nullable timestamp of the latest source update |

The grain is one row per refund request.

- Refunds may reference only successful payments.
- Multiple refunds may reference the same payment.
- Refunds may be partial or full.
- The sum of successful refunds must not exceed the original successful payment amount.
- Pending, failed, and cancelled refunds do not count toward the refunded amount.

This domain does not model claims or the detailed Returns process. The relationship between returns and refunds will be defined when the Returns Management source domain is documented.

### 2.3 Relationships

- One customer can have many orders.
- An order can have zero or one registered customer because guest checkout is supported.
- An order can have many order items.
- A product can appear in many order items.
- An order can have many status history records.
- An order can have many payment attempts.
- An order can have at most one successful payment.
- A successful payment can have many refund requests.

### 2.4 Timestamp and Update Semantics

- `TIMESTAMPTZ` timestamps use UTC storage and interpretation. Reporting dates are derived using the Europe/Warsaw timezone.
- `created_at` means source creation time.
- `updated_at` means the last source update time.
- Catalogue prices and VAT rates may change on `products`; existing `order_items` retain the purchase-time values.
- Shipping address fields on `orders` are purchase-time snapshots.
- `order_status_history` is append-only.
- `orders.order_status` is a current-status convenience field and must not be treated as the status of payment, inventory, fulfilment, delivery, or returns.
- Payment attempts use `created_at`, `processed_at`, and optional `updated_at`.
- Refund requests use `requested_at`, `processed_at`, and optional `updated_at`.

### 2.5 Future Source Domains

The following source entities remain planned for the other logical domains:

| Entity | Source System | Description |
|---|---|---|
| warehouses | Warehouse Management System | Physical warehouse locations |
| inventory_movements | Warehouse Management System | Changes in product stock |
| shipments | Logistics Provider | Physical shipments associated with orders |
| shipment_events | Logistics Provider | Tracking and delivery events |
| returns | Returns Management | Customer return requests |
| return_items | Returns Management | Individual products included in returns |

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
| dim_carriers | Logistics provider information |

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

- How should partial shipments be represented?
- How should inventory snapshots be generated?
- Which dimensions require SCD Type 2?
