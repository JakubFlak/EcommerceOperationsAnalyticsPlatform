
# Project Specification

## 1. Project Overview

The E-commerce Operations & Analytics Platform is an end-to-end data engineering and analytics project designed to simulate the data ecosystem of a medium-sized e-commerce business.

The primary objective is to build a reliable analytical platform that integrates data from multiple operational systems and provides consistent, business-oriented datasets.

The project demonstrates practical competencies in:

- Data engineering
- Analytics engineering
- SQL and dimensional modeling
- Data orchestration
- Data quality and reliability
- Business intelligence

## 2. Business Context

The simulated company is an e-commerce retailer operating exclusively in Poland.

Initial business assumptions:

- The company operates in PLN only.
- No international sales or multi-currency support is included.
- The synthetic generator supports VAT rates of 23.00%, 8.00%, 5.00%, and 0.00% for products.
- Each product has one catalogue VAT rate, assigned deterministically through an explicit, configurable category-to-rate mapping.
- The product VAT rate is copied to each order item as a purchase-time snapshot; historical order-item rates do not change when the catalogue changes.
- Shipping is a separately priced delivery service with its own VAT rate. The default shipping VAT rate is 23.00% and is configurable as a generator input. This is a synthetic-project simplification, not a complete implementation of Polish tax rules.
- Guest checkout is supported.
- Customer-facing discounts are assigned to individual order items.
- The company sells physical products.
- The company operates multiple warehouses.
- Customers can use different payment methods.
- Orders can be shipped using different carriers.
- Orders may be cancelled, returned, or refunded.
- Different operational systems maintain their own data.

These assumptions are initial design decisions and may be refined during the project.

## 3. Business Objective

The platform should provide a consistent view of the company's operational and financial performance.

It should help answer questions such as:

- Which paid orders have not been shipped?
- Which payments cannot be reconciled with orders?
- Which products are at risk of running out of stock?
- Which carriers have the highest delivery delay rates?
- How do returns and refunds affect net sales?
- Are operational datasets complete and up to date?

## 4. Data Sources

The platform will simulate exactly five independent source domains:

1. E-commerce
2. Payments
3. WMS / Inventory
4. Logistics
5. Returns

### 4.1 E-commerce System

Responsible for:

- Customers
- Products
- Orders
- Order items
- Item-level discounts
- Order status history

### 4.2 Payment Provider

Responsible for:

- Recording individual payment attempts and their outcomes.
- Recording pending, failed, cancelled, and successful payments.
- Recording refund requests and successful, partial, or full refund results.

The domain uses gross PLN amounts. Split payments, authorizations, captures, chargebacks, provider fees, settlement batches, and accounting records are outside scope.

### 4.3 Warehouse Management System (WMS)

Responsible for:

- Warehouse master records.
- Physical stock changes through inventory movements.
- Order-related product reservations.
- Derived product and warehouse stock calculations.

The domain tracks inbound, outbound, and adjustment movements plus active and inactive reservations. It does not include suppliers, purchase orders, warehouse bin locations, picking workflows, serial numbers, or batch tracking.

### 4.4 Logistics Provider

Responsible for:

- One shipment per order.
- Current shipment status; promised delivery, dispatch, and delivery timestamps.
- Simplified carrier names.
- Append-only tracking and delivery events.

`promised_delivery_at` is the UTC delivery date and time communicated to the customer when the shipment is created. It is a snapshot of the original promise and is not overwritten when later delivery estimates change. `shipped_at` records actual dispatch, and `delivered_at` records actual confirmed delivery. Comparing the promised and actual delivery timestamps supports on-time delivery measurement and delivery delay analysis.

The domain supports carrier performance and delivery delay analysis. It does not model partial shipments, separate carrier entities, route planning, GPS tracking, courier management, or transport management.

### 4.5 Returns Management

Responsible for:

- Recording customer return requests.
- Recording the order items and quantities included in each return.
- Recording simple return status, inspection, and restockability.
- Supporting partial return analysis and return reasons.

The domain does not store refund transactions or amounts; refunds remain in the Payment Provider domain. Accepted and restockable returns may result in inbound inventory movements, but inventory restocking is owned by the Warehouse Management System. Exchanges, repairs, warranty claims, and complaint management are outside scope.

## 5. Data Characteristics

The generated datasets should reflect realistic operational conditions.

The generator should support:

- A configurable 12-month historical period relative to an explicitly supplied end date.
- Configurable daily incremental generation only through an explicitly supplied target date.
- Configurable entity volumes and a configurable random seed.
- Relationships between entities.
- Multiple records per business entity where appropriate.
- Duplicate source events.
- Late-arriving updates.
- Missing or inconsistent records.
- Failed payments.
- Partial returns and refunds.
- Invalid or unexpected status transitions.

Data anomalies should be intentional and configurable.

Documented anomaly categories include:

- Duplicate source events.
- Late-arriving updates.
- Missing or inconsistent records.
- Failed payment attempts.
- Partial returns and refunds.
- Invalid or unexpected status transitions.
- Occasional inventory reservation excesses.
- Cross-source reconciliation exceptions, such as successful payments without matching orders or refunds exceeding successful payment amounts.

The documentation does not define default anomaly percentages or rates. Those settings remain unresolved and configurable.

### Synthetic VAT policy

The generator supports product VAT rates of 23.00%, 8.00%, 5.00%, and 0.00%. Product VAT assignment must be deterministic and use an explicit, configurable category-to-rate mapping; the generator must not randomly assign a new rate to each order item. Product rates are copied to order items as purchase-time snapshots and must not be changed by later catalogue updates.

Shipping is a separately priced delivery service with its own VAT rate. Its default rate is 23.00%, configurable as a generator input. This treatment is a documented simplification for the synthetic project, not a complete implementation of Polish tax rules. Product categories are not yet sufficiently defined for a concrete mapping; configure the mapping during Stage 1 without inventing category names or legal VAT classifications.

### Configurable synthetic data baseline

The following values are initial configurable defaults, not hard-coded business rules:

| Setting | Initial default |
|---|---:|
| Historical period | 12 months relative to an explicitly supplied end date |
| Orders | 50,000 |
| Customers | 10,000 |
| Products | 1,000 |
| Warehouses | 3 |
| Order items | Approximately 100,000 |
| Random seed | 42 |

Historical and incremental execution must accept explicit end/target dates rather than deriving generation limits implicitly. Incremental data must not be generated beyond the supplied target date.

Each warehouse must have an explicitly defined assortment containing approximately 60% of the product catalog. The generated assortment is configurable and must not be inferred as a complete catalog for every warehouse.

Opening stock must be represented by one or more opening inventory movements. It must not be represented by a separate inventory-balance entity.

Entity volumes, the history window, seed, target date, assortment population, and anomaly settings must remain configurable. No anomaly percentages are approved; default anomaly rates are a later decision.

## 6. Technical Scope

### Data Generation and Ingestion

Python will generate synthetic source data and ingest it into PostgreSQL.

The ingestion layer should support incremental processing, idempotency, validation, logging, and recovery from failures.

### Data Storage

PostgreSQL will serve as the initial database platform.

The Raw layer will preserve source-oriented data and ingestion metadata.

### Data Transformation

dbt Core will implement the transformation architecture:

- Staging
- Intermediate
- Marts

The final models should follow dimensional modeling principles and have clearly defined grains.

### Orchestration

Apache Airflow will coordinate the data pipeline, including dependencies, retries, scheduling, and backfills.

### Data Quality

pytest and dbt tests will validate application logic, data integrity, and business rules.

### Business Intelligence

Power BI will consume curated analytical models.

The initial reporting areas will include:

- Operations
- Finance
- Inventory and Logistics

### CI/CD

GitHub Actions will automate relevant code quality checks and tests.

Docker Compose will provide a reproducible local environment.

## 7. Non-Functional Requirements

The platform should be:

- Reproducible
- Incremental
- Idempotent
- Observable
- Testable
- Maintainable
- Documented
- Secure by default

The project should be possible to run locally using documented setup instructions.

## 8. Out of Scope

The initial implementation will not include:

- A production e-commerce application
- Real payment integrations
- Real customer personal data
- Kafka or streaming infrastructure
- Apache Spark
- Kubernetes
- Cloud infrastructure deployment
- Microservices

## 9. Future Extension: AI Analyst

A separate application will eventually allow users to ask analytical questions in natural language.

The application will use PydanticAI and a local model served through Ollama.

It will generate SQL against curated analytical models, validate the query, and execute it through a read-only database connection.

The AI application is not part of the initial core platform.
