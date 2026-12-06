# KPI Catalog

## Purpose and shared conventions

This catalog defines business-facing metrics for PizzaLab's initial Poland-only, PLN-only platform. It translates the source rules and proposed dimensional model in [PROJECT_SPECIFICATION.md](./PROJECT_SPECIFICATION.md), [BUSINESS_PROCESSES.md](./BUSINESS_PROCESSES.md), [DATA_DICTIONARY.md](./DATA_DICTIONARY.md), and [ANALYTICAL_MODEL.md](./ANALYTICAL_MODEL.md). Supporting dbt facts are implemented for orders, order items, payments, refunds, inventory movements, and shipments, but these metrics are not yet published as Power BI measures. Return-rate and returned-product metrics are not currently supported because `fct_returns` is not implemented.

- Source timestamps are stored in UTC. Reporting dates are interpreted in the Europe/Warsaw timezone.
- Monetary measures are PLN. Gross amounts include the documented Polish VAT calculation, with two-decimal rounding where derived.
- Count business entities at their stated grain: distinct `order_id`, `payment_id`, `shipment_id`, `return_id`, or product-warehouse pair as applicable.
- Do not join detailed facts at different grains to calculate measures. Aggregate each fact independently to a compatible grain before combining it; this prevents fan-out and double-counting.
- Orders, payment attempts, successful payments, refund requests, successful refunds, shipments, inventory movements, reservations, and returns are independent processes. One process's status must not stand in for another's.
- Gross Order Value measures value placed, not paid cash. Net Collected Gross Cash measures gross cash flows, not accounting Net Revenue.
- Unless stated otherwise, metrics reflect the latest available source state. Cohort results may change as later updates arrive.

## 1. Sales & Orders

### 1. Orders Placed

- **Business definition:** How many distinct orders were created in the reporting period?
- **Formula:** `COUNT(DISTINCT order_id)` for orders whose `created_at` falls in the period.
- **Unit:** Orders.
- **Grain:** Order.
- **Reporting date:** `orders.created_at`.
- **Required models:** `fct_orders`; `dim_date`.
- **Business rules and exclusions:** Count an order once regardless of item lines, payment attempts, or later cancellation. Guest orders are included.
- **Limitations:** This is a placement count, not a count of paid, fulfilled, or delivered orders.

### 2. Gross Order Value

- **Business definition:** What gross value, including shipping, was placed in orders during the period?
- **Formula:** Sum one `Gross Order Value` per order: discounted gross merchandise value plus gross shipping fee. At source-derived line level, line net is `quantity * unit_price_net - discount_amount_net`; line VAT is `ROUND(line_net * vat_rate / 100, 2)`; gross line is line net plus line VAT. Gross shipping is `shipping_fee_net + ROUND(shipping_fee_net * shipping_vat_rate / 100, 2)`. Sum item values to order grain before adding shipping once.
- **Unit:** PLN gross.
- **Grain:** Order.
- **Reporting date:** `orders.created_at`.
- **Required models:** `fct_orders` (one order-level value); `fct_order_items` for its item-level derivation; `dim_date`.
- **Business rules and exclusions:** Includes cancelled orders as originally placed value; the model includes all orders and the KPI describes placement, not retained sales. Do not join order totals to item rows and sum repeated totals. Use purchase-time item price, discount, and VAT snapshots; shipping is not allocated to items.
- **Limitations:** Does not represent collected cash, post-return sales, or accounting revenue. It may include orders later cancelled.

### 3. Average Order Value (AOV)

- **Business definition:** What is the average Gross Order Value per order placed?
- **Formula:** Sum Gross Order Value for the eligible order cohort divided by the distinct number of those same orders. Apply the same eligibility rules to numerator and denominator.
- **Unit:** PLN gross per order.
- **Grain:** Order.
- **Reporting date:** `orders.created_at`.
- **Required models:** `fct_orders`; `dim_date`.
- **Business rules and exclusions:** Uses the same inclusion rule as Gross Order Value, including cancelled orders as originally placed. Never divide by item lines or payment attempts.
- **Limitations:** This is placed order value, not average payment collected or retained revenue.

### 4. Order Cancellation Rate

- **Business definition:** What share of orders placed in a cohort have a recorded cancellation?
- **Formula:** Distinct orders in the creation cohort with non-null `cancelled_at` divided by all distinct orders in that cohort.
- **Unit:** Percentage.
- **Grain:** Order.
- **Reporting date:** `orders.created_at` for both numerator and denominator; cancellation is attributed back to the order's creation cohort.
- **Required models:** `fct_orders`; `dim_date`.
- **Business rules and exclusions:** Count each order once. Use the cancellation milestone, not payment, shipment, or return status, to identify cancellation.
- **Limitations:** The accumulating order model and current source state do not provide a complete as-of view of every historical cohort. Later cancellation updates can restate the rate; allowed order statuses and transitions remain to be defined.

## 2. Payments & Finance

### 5. Order Payment Success Rate

- **Business definition:** Of orders with at least one payment attempt, what share have at least one successful payment?
- **Formula:** Distinct orders in the cohort with at least one `succeeded` payment attempt divided by distinct orders in the cohort with one or more payment attempts.
- **Unit:** Percentage.
- **Grain:** Order.
- **Reporting date:** `orders.created_at` (order cohort).
- **Required models:** `fct_orders` and `fct_payments` (aggregate attempts to order grain before combining); `dim_date`.
- **Business rules and exclusions:** Count orders, not attempts. Failed, pending, or cancelled attempts do not satisfy the success condition; any order with an attempt remains in the denominator. Do not infer success from order status.
- **Limitations:** The success result is evaluated using the latest available attempt state. Attempts or successful outcomes recorded after the cohort period can change past cohort results. This is not the payment-attempt success rate.

### 6. Payment Attempt Success Rate

- **Business definition:** What share of payment attempts with a final outcome succeeded?
- **Formula:** Count of attempts with `payment_status = 'succeeded'` and a final outcome divided by attempts with a final outcome: `succeeded`, `failed`, or `cancelled`.
- **Unit:** Percentage.
- **Grain:** Payment attempt (`payment_id`).
- **Reporting date:** `payments.processed_at` for final outcomes.
- **Required models:** `fct_payments`; `dim_date`.
- **Business rules and exclusions:** Exclude `pending` attempts and any attempt without a final outcome/`processed_at`. Use the source-documented status values; do not treat order status as a payment outcome.
- **Limitations:** Measures attempts, not orders; an order may have multiple attempts.

### 7. Net Collected Gross Cash

- **Business definition:** What is the net gross cash flow from successful payments and successful refunds in the reporting period?
- **Formula:** Gross amount of successful payments attributed to their `processed_at` timestamps, minus gross amount of successful refunds attributed to their `processed_at` timestamps. Aggregate the payment and refund facts separately, then subtract.
- **Unit:** PLN gross cash; a period result may be negative.
- **Grain:** Successful payment or successful refund transaction, combined only after separate aggregation.
- **Reporting date:** `payments.processed_at` for successful payments and `refunds.processed_at` for successful refunds.
- **Required models:** `fct_payments`, `fct_refunds`; `dim_date`.
- **Business rules and exclusions:** Include only `succeeded` payment and refund rows. Do not join detailed payment and refund rows and sum both amounts; one payment may have multiple refunds. Do not allocate refunds to products or order items.
- **Limitations:** This is a cash-flow-oriented gross measure, not accounting Net Revenue. It excludes accounting, settlement, fee, chargeback, and refund-VAT treatment.

### 8. Refund Amount

- **Business definition:** How much gross value was successfully refunded during the period?
- **Formula:** Sum `amount_gross` for refund requests with `refund_status = 'succeeded'`.
- **Unit:** PLN gross.
- **Grain:** Refund request (`refund_id`).
- **Reporting date:** `refunds.processed_at`.
- **Required models:** `fct_refunds`; `dim_date`.
- **Business rules and exclusions:** Include successful refunds only. Pending, failed, and cancelled requests are not refunded cash; do not use `requested_at` as the successful cash-flow date.
- **Limitations:** Refunds are not necessarily related to customer returns, and the model does not allocate refund amounts to products or order items.

## 3. Fulfilment & Logistics

### 9. Order Processing Time

- **Business definition:** On average, how long does it take an order to reach actual dispatch?
- **Formula:** Average elapsed hours from `orders.created_at` to `shipments.shipped_at`.
- **Unit:** Hours.
- **Grain:** Order/shipment (at most one shipment per order).
- **Reporting date:** `shipments.shipped_at`.
- **Required models:** `fct_orders`, `fct_shipments`; `dim_date`.
- **Business rules and exclusions:** Calculate only where both timestamps exist. This duration ends at dispatch and excludes transit time.
- **Limitations:** Orders not yet dispatched have no duration and are excluded; the average is therefore for dispatched orders only.

### 10. Delivery Transit Time

- **Business definition:** On average, how long does a shipment take to travel from dispatch to confirmed delivery?
- **Formula:** Average elapsed hours from `shipped_at` to `delivered_at`.
- **Unit:** Hours.
- **Grain:** Shipment (`shipment_id`).
- **Reporting date:** `shipments.delivered_at`.
- **Required models:** `fct_shipments`; `dim_date`.
- **Business rules and exclusions:** Calculate only for shipments with both timestamps. Do not include order processing time before dispatch.
- **Limitations:** Undelivered shipments are excluded; the measure does not forecast their eventual transit time.

### 11. On-Time Delivery Rate

- **Business definition:** Among delivered shipments with an original promised delivery timestamp, what share arrived on or before that promise?
- **Formula:** Delivered shipments with non-null `promised_delivery_at` and `delivered_at <= promised_delivery_at`, divided by all delivered shipments with non-null `promised_delivery_at`.
- **Unit:** Percentage.
- **Grain:** Shipment (`shipment_id`).
- **Reporting date:** `shipments.delivered_at`.
- **Required models:** `fct_shipments`; `dim_date`.
- **Business rules and exclusions:** Require confirmed delivery and a non-null promise in both numerator and denominator. Use the immutable promise snapshot, not a later estimate. Undelivered shipments are excluded.
- **Limitations:** This is an observed rate among delivered shipments, not a forecast for in-transit shipments. `promised_delivery_at` is the approved immutable shipment promise snapshot and is carried into `fct_shipments`.

## 4. Inventory

### 12. On-hand Stock

- **Business definition:** What physical quantity is present for each product and warehouse at a specified reporting point?
- **Formula:** For each product-warehouse pair, sum signed `quantity_change` for inventory movements with `occurred_at` at or before the as-of timestamp.
- **Unit:** Physical units.
- **Grain:** Product-warehouse pair at an as-of point.
- **Reporting date:** Movement business timestamp `inventory_movements.occurred_at`, evaluated up to the selected as-of point.
- **Required models:** `fct_inventory_movements`; `dim_products`, `dim_warehouses`, and `dim_date`.
- **Business rules and exclusions:** Include opening-balance movements and all signed inbound, outbound, and adjustment changes. Reservations do not change physical stock.
- **Limitations:** Historical physical stock is reconstructable only from complete movement history, including opening movements; the source does not store a separate balance snapshot.

### 13. Available Stock

- **Business definition:** What physical quantity remains unreserved for each product and warehouse now?
- **Formula:** Current `on_hand` quantity minus the quantity in current `active` reservations, aggregated separately per product-warehouse pair.
- **Unit:** Available units.
- **Grain:** Product-warehouse pair at the current reporting point.
- **Reporting date:** Current source state/as-of refresh; not a historical date series.
- **Required models:** `fct_inventory_movements` for physical on-hand; current `inventory_reservations` source rows for reservations; `dim_products`, `dim_warehouses`.
- **Business rules and exclusions:** Only active reservations count. Released, fulfilled, and cancelled reservations do not. Reservations are not physical movements.
- **Limitations:** Reservation status history is not retained and there is no initial reservation fact, so historical reserved or available stock cannot be reconstructed reliably. Current available stock may reflect inconsistent reservations.

### 14. Out-of-Stock Product-Warehouse Combinations

- **Business definition:** How many represented product-warehouse pairs currently have no available stock or a negative available balance?
- **Formula:** Derive current available stock per pair as for Available Stock; count distinct pairs where available quantity is `<= 0`.
- **Unit:** Product-warehouse combinations.
- **Grain:** Product-warehouse pair at the current reporting point.
- **Reporting date:** Current source state/as-of refresh.
- **Required models:** `fct_inventory_movements` and current `inventory_reservations`; `dim_products`, `dim_warehouses`.
- **Business rules and exclusions:** Count both zero and negative availability. This is not a reorder-point measure, safety-stock measure, or forecasted stockout risk.
- **Limitations:** The source/model does not define a complete product-by-warehouse reporting population. Until one is agreed, count only pairs represented in the current inventory calculation; pairs with no movement or reservation records may be absent, so the count may not include every operationally relevant pair.

## 5. Returns

### 15. Return Request Rate

- **Business definition:** What share of delivered orders have had at least one return request?
- **Formula:** Distinct delivered-cohort orders linked to at least one distinct `return_id`, divided by distinct delivered orders in the same cohort. First identify return requests at `return_id` grain, then identify affected orders at `order_id` grain.
- **Unit:** Percentage of delivered orders.
- **Grain:** Delivered order cohort; return presence is determined at return-request grain.
- **Reporting date:** `shipments.delivered_at` for the order cohort.
- **Required models:** `fct_shipments` for delivered orders; `fct_returns` for requests; `fct_orders` for order identifiers/context; `dim_date`.
- **Business rules and exclusions:** Count each order once in the numerator even if it has multiple requests or returned-item rows. A request counts regardless of its later return status; it is a request measure, not an accepted-return or refunded-order rate.
- **Limitations:** Recent delivered orders may not yet have had time to generate a request. No return-eligibility/observation window is defined; the rate can increase as later requests are recorded. Do not infer a rate by returned items or quantities.

## Customer-segment and product-category analysis

The existing customer and product attributes support B2C/B2B and category analysis without additional source entities or facts. `customer_type = individual` represents B2C home customers; `customer_type = business` represents B2B professional pizzerias. Guest orders have no registered customer segment and should be excluded from B2C/B2B comparisons or shown separately as guest orders. Product categories use the initial taxonomy in [PROJECT_SPECIFICATION.md](./PROJECT_SPECIFICATION.md).

- **Average order value by customer segment:** Apply the existing AOV definition independently to each registered-customer segment. Use `fct_orders` and customer context; exclude guest orders from the segment comparison and apply identical order eligibility to each numerator and denominator.
- **Order frequency by customer segment:** For each segment and reporting period, divide distinct orders by distinct registered customers with at least one order in that period. This is average orders per purchasing customer, not a lifetime-frequency measure.
- **Product-category sales mix by customer segment:** Aggregate net order-item line value from `fct_order_items` by product category and registered-customer segment, then divide by the segment's total net order-item line value for the same period. Exclude guest orders from the B2C/B2B comparison or report them separately. This measures item sales before returns; shipping is not allocated to product categories.
- **Repeat-purchase rate by customer segment:** For registered customers in each segment with at least one order during the selected period, calculate the share with two or more distinct orders in that same period. Guest orders cannot be attributed to repeat customers.

Product costs are not part of the documented source model, so gross margin by category is not supported. These analyses do not change the existing five source domains or 14 source entities.

## Implementation notes and unresolved decisions

- The KPI definitions use the documented delivered-only denominator for On-Time Delivery Rate. This excludes failed and undelivered shipments rather than forecasting their performance.
- On-Time Delivery Rate and Return Request Rate use the definitions in this catalog as authoritative. Failed and undelivered shipments remain outside the On-Time Delivery Rate denominator, and return requests are counted at `return_id`/`order_id` grain.
- The analytical model explicitly leaves the complete product-warehouse population unresolved. Decide whether zero-stock pairs with no movement or reservation rows must appear before treating the out-of-stock count as exhaustive.
- The return source supports request counts, but not a fixed return eligibility window. Return Request Rate is therefore reported against delivered order cohorts with no invented window; consider cohort maturity when interpreting recent periods.
- Cancellation Rate uses the documented `cancelled_at` milestone rather than inferring cancellation from payment or shipment state.
- Net Collected Gross Cash is not accounting Net Revenue, and product-level refund attribution is unsupported without documented refund allocation logic.
