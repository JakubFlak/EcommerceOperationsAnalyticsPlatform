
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

Important business events:

- Order creation
- Order confirmation
- Order cancellation
- Order fulfillment
- Order completion

Orders may contain multiple items.

An order may be fulfilled through multiple shipments.

## 4. Payments

Payments are processed independently from the e-commerce order system.

A single order may have multiple payment attempts.

Possible payment outcomes:

- Pending
- Authorized
- Captured
- Failed
- Cancelled
- Partially refunded
- Refunded

Payment transactions and refunds must be represented separately from order values.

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

- A captured payment without a matching order.
- A paid order without a successful payment transaction.
- A shipment referencing an unknown order.
- A refund exceeding the captured amount.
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
