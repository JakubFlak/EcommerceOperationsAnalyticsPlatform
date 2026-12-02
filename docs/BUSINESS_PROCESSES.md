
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

Orders may have multiple payment attempts, shipments, and returns.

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

An order may be fulfilled through multiple shipments.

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

Inventory management tracks product quantities across warehouses.

Important concepts:

- Physical stock
- Reserved stock
- Available stock
- Incoming stock
- Inventory movements

Available stock must account for reservations.

A product may be available in one warehouse but unavailable in another.

## 6. Shipments and Logistics

Orders may be fulfilled through one or multiple shipments.

A shipment has its own lifecycle:

- Created
- Dispatched
- In transit
- Out for delivery
- Delivered
- Failed delivery
- Returned to sender

Delivery performance should be measured using promised and actual delivery timestamps.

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
