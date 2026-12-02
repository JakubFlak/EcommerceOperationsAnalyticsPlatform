
# Data Dictionary

## 1. Purpose

This document defines the business meaning of the core entities used by the platform.

The initial definitions are conceptual and will be refined during physical data model design.

## 2. Source Entities

| Entity | Source System | Description |
|---|---|---|
| customers | E-commerce | Customer master data |
| products | E-commerce | Product catalog |
| orders | E-commerce | Customer purchase orders |
| order_items | E-commerce | Products and quantities belonging to orders |
| payment_transactions | Payments | Individual payment transactions and attempts |
| refunds | Payments | Refund transactions |
| warehouses | Inventory | Physical warehouse locations |
| inventory_movements | Inventory | Changes in product stock |
| shipments | Logistics | Physical shipments associated with orders |
| shipment_events | Logistics | Tracking and delivery events |
| returns | Returns | Customer return requests |
| return_items | Returns | Individual products included in returns |

## 3. Planned Analytical Facts

| Model | Grain | Description |
|---|---|---|
| fct_orders | One row per order | Order-level business metrics |
| fct_order_items | One row per order item | Product-level sales and quantity analysis |
| fct_payments | One row per payment transaction | Payment processing and reconciliation |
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

The following concepts must remain distinct:

- Order value
- Gross sales
- Discounts
- Net sales
- Captured payments
- Refunds
- Revenue

Their exact definitions will be documented before implementation.

## 6. Open Modeling Questions

- Should orders be modeled with a separate order status history?
- How should partial shipments be represented?
- How should payment retries be distinguished from separate successful payments?
- How should inventory snapshots be generated?
- Which dimensions require SCD Type 2?
- How should currency conversion be handled for non-PLN transactions?
