
# Business Processes

## 1. Overview

The platform focuses on the Order-to-Cash business process.

Order-to-Cash represents the lifecycle from customer order creation through payment collection and order fulfillment to delivery, returns, and refunds.

The process spans multiple independent operational systems.

## 2. Order Lifecycle

A typical order follows this lifecycle:

```text
Order Created
     |
     v
Payment Pending
     |
     +---- Payment Failed
     |          |
     |          v
     |      Retry / Cancel
     |
     v
Payment Confirmed
     |
     v
Inventory Reserved
     |
     v
Order Processing
     |
     v
Shipment Created
     |
     v
Shipped
     |
     v
Delivered
     |
     v
Possible Return / Refund
```

This is a conceptual flow, not a strict sequence of database statuses.

Orders may have multiple payment attempts and returns. Each order has at most one shipment.

## 3. Orders

An order represents a customer's purchase transaction.

Guest checkout is supported. An order may therefore have no registered customer; in that case, `customer_id` is nullable. Registered customers may have multiple orders.

An order contains multiple order items, and an order item identifies the purchased product and quantity. A product can appear in more than one order item across different orders. The order and order-item records support item-level fulfilment, return, and refund analysis.

Shipping address fields are purchase-time snapshots stored on the order. They are not derived from the customer's current address.

Products can have catalogue prices that change over time. The order item retains `unit_price_net` and `vat_rate` as purchase-time snapshots, so historical sales are not recalculated using the current catalogue price.

Discounts are assigned to individual order items. `discount_amount_net` represents the net discount for the entire order line.

The order header does not store independent totals or gross shipping fees. Financial totals are derived from order items and the shipping fee using the documented net and VAT calculation rules.

Important business events:

- Order creation
- Order confirmation
- Order cancellation
- Order fulfillment
- Order completion

Orders may contain multiple items.

An order is fulfilled through at most one shipment. Partial shipments are out of scope.

### Order Status History

`orders.order_status` represents the current order status. `order_status_history` records status transitions using `changed_at` and contains the status after each transition.

Status history is append-only and is not full event sourcing. Allowed status values and transitions will be defined during implementation.

Order status is independent from payment status, inventory status, shipment status, delivery status, and return status. The order-status field must not be used as a substitute for the status of another business process.

## 4. Payments

Payments are processed independently from the e-commerce order system.

An order can have multiple payment attempts, but at most one attempt can succeed. Each attempt covers the full gross order amount in PLN. Possible attempt outcomes are pending, succeeded, failed, or cancelled.

A failed or cancelled attempt does not automatically cancel the order and may be followed by another payment attempt. A pending attempt has no final processing timestamp. A successful attempt must have a processing timestamp.

A successful payment may receive one or more refunds. Refunds can be partial or full, and the sum of successful refunds cannot exceed the successful payment amount. Pending, failed, and cancelled refunds do not count toward the refunded amount.

Payment status is independent from order status. The order status must not be used to determine whether payment has succeeded, failed, or is pending.

The Payment Provider domain represents payment attempts and refund requests. It does not model split payments, chargebacks, authorizations or captures, provider fees, settlement batches, or accounting ledger entries.

## 5. Inventory

Inventory management tracks product quantities per product and warehouse.

Physical stock is represented by append-only inventory movements. Inbound movements increase physical stock, outbound movements decrease it, and adjustments represent corrections or other signed stock changes. A correction is recorded as a new movement rather than modifying an earlier movement.

Reservations allocate quantities to customer orders without directly changing physical stock. An active reservation counts toward reserved stock. Released, fulfilled, and cancelled reservations no longer count.

Inventory quantities use these definitions:

- `on_hand` = sum of movement quantity changes for a product and warehouse.
- `reserved` = sum of quantities for active reservations for a product and warehouse.
- `available` = `on_hand - reserved`.

Inventory movements and reservations are separate processes. Reserving stock does not reduce on-hand physical stock. When goods are shipped, the outbound inventory movement reduces physical stock. A shipment is also recorded by the Logistics Provider; inventory movement, reservation status, and shipment status remain independent operational records.

A product may be available in one warehouse but unavailable in another. In normal operation, active reservations should not exceed available physical stock, although the synthetic dataset may include occasional inconsistencies for data-quality analysis.

## 6. Shipments and Logistics

A shipment is created to fulfil an order. It belongs to one warehouse selected for fulfilment and has a simple carrier attribute. The shipment entity stores the current shipment status, while append-only shipment events retain the historical sequence.

The simplified shipment lifecycle is:

- `created`
- `label_created`
- `in_transit`
- `out_for_delivery`
- `delivered`
- `delivery_failed`
- `returned_to_sender`
- `cancelled`

When a shipment is dispatched, `shipped_at` is populated and an outbound inventory movement reduces physical stock. Delivery confirmation populates `delivered_at`, updates the current shipment status, and records a delivery shipment event.

A delivery failure or return to sender does not automatically refund the payment or change the order status. Payment, order, inventory, reservation, and shipment statuses remain separate.

Partial shipments are not supported. No shipment item detail is stored, and each order has at most one shipment.

## 7. Returns and Refunds

Customers may return all or part of an order.

A return request does not automatically imply a completed refund.

The platform must distinguish:

- Return requested
- Return approved
- Return received
- Return rejected
- Refund initiated
- Refund completed

Returned inventory and financial refunds are related but separate processes.

## 8. Cross-System Reconciliation

The platform should identify inconsistencies between independent systems.

Examples:

- A successful payment without a matching order.
- A paid order without a successful payment transaction.
- A shipment referencing an unknown order.
- A refund exceeding the successful payment amount.
- Inventory reservations exceeding available stock.

These cases are important operational exceptions, not merely data-cleaning problems.

## 9. Operational Questions

The analytical platform should support questions such as:

- Which paid orders have not been shipped?
- Which payments are still pending?
- Which orders have inconsistent payment states?
- Which products have insufficient available stock?
- Which shipments are overdue?
- Which returns have not been refunded?
- Which source systems have not delivered fresh data?
