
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
- Polish VAT rates apply to products and shipping.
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

The platform will simulate the following independent source systems.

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
- Current shipment status and dispatch/delivery timestamps.
- Simplified carrier names.
- Append-only tracking and delivery events.

The domain supports carrier performance and delivery delay analysis. It does not model partial shipments, separate carrier entities, route planning, GPS tracking, courier management, or transport management.

### 4.5 Returns Management

Responsible for:

- Return requests
- Returned items
- Refund eligibility
- Return processing status

## 5. Data Characteristics

The generated datasets should reflect realistic operational conditions.

The generator should support:

- Historical data covering approximately 12 months.
- Incremental generation of new daily data.
- Relationships between entities.
- Multiple records per business entity where appropriate.
- Duplicate source events.
- Late-arriving updates.
- Missing or inconsistent records.
- Failed payments.
- Partial returns and refunds.
- Invalid or unexpected status transitions.

Data anomalies should be intentional and configurable.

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
