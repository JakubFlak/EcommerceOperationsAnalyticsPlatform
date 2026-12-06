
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

The simulated company is PizzaLab, a medium-sized Polish specialist e-commerce store selling pizza-making equipment, ingredients, and accessories. It serves two customer segments through the same e-commerce platform and source systems:

- **B2C — Home customers:** Individual pizza enthusiasts, typically placing smaller and less frequent orders for home ovens, flour, ingredients, and accessories.
- **B2B — Professional pizzerias:** Businesses purchasing for daily operations, typically placing larger and more frequent orders for ingredients in larger quantities, professional equipment, and accessories.

The initial product taxonomy is:

1. **Ovens & Equipment:** Electric, gas, and wood-fired pizza ovens; mixers and other dough preparation equipment; professional kitchen equipment.
2. **Flour & Dough:** Tipo 00, tipo 0, and wholegrain flour; semolina; yeast, olive oil, and other dough ingredients.
3. **Cheese & Dairy:** Mozzarella, fior di latte, and other cheeses.
4. **Sauces & Toppings:** Tomatoes, passata, salami, olives, oils, sauces, and spices.
5. **Pizza Accessories:** Pizza peels, dough scrapers, cutters, baking stones, and trays.
6. **Pizzeria Supplies:** Dough boxes, containers, packaging, and other professional supplies.

These are initial business categories represented by the existing product category attribute; they do not require separate database tables or source domains.

Initial business assumptions:

- PizzaLab operates exclusively in Poland, with three warehouses located in Poland.
- The company operates in PLN only.
- No international sales or multi-currency support is included.
- The synthetic generator supports VAT rates of 23.00%, 8.00%, 5.00%, and 0.00% for products.
- Product VAT rates use simplified synthetic assumptions, not legally authoritative VAT classifications. Each product has one catalogue VAT rate, assigned deterministically through an explicit, configurable product-level mapping that may be based on product subcategories or individual products. The six broad top-level categories do not imply one common rate for all products in a category.
- The product VAT rate is copied to each order item as a purchase-time snapshot; historical order-item rates do not change when the catalogue changes.
- Shipping is a separately priced delivery service with its own VAT rate. The default shipping VAT rate is 23.00% and is configurable as a generator input. This is a synthetic-project simplification, not a complete implementation of Polish tax rules.
- Individual and business customers use the same order-to-cash process; there are no separate B2B systems or order-processing domains.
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
- How do order value, order frequency, and repeat purchasing differ between registered individual and business customers?
- Which product categories contribute most to order-item sales for each customer segment?
- Are operational datasets complete and up to date?

## 4. Data Sources

The platform simulates exactly five independent source domains:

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

The generator currently supports:

- A configurable 12-month historical period relative to an explicitly supplied end date.
- Configurable daily incremental generation only through an explicitly supplied target date.
- Configurable entity volumes and a configurable random seed.
- Relationships between entities.
- Multiple records per business entity where appropriate.
- Duplicate source events.
- Late-arriving updates.
- Delayed shipments.
- Failed payments.
- Partial returns and refunds.
- Configurable reservation inconsistencies.

The anomaly categories are opt-in and require explicit rates. See
[SYNTHETIC_DATA_GENERATOR.md](./SYNTHETIC_DATA_GENERATOR.md) for their behavior. The
generator enforces approved lifecycle transitions and validates relationships and
refund limits. It does not inject orphaned/missing records, refunds that exceed
successful payments, or invalid status transitions. Cross-source reconciliation
exceptions are target analytical cases, not currently generated anomalies.

Anomalies are disabled by default; each enabled category requires an explicit rate.

### Synthetic VAT policy

The generator supports product VAT rates of 23.00%, 8.00%, 5.00%, and 0.00%. Product VAT assignment must be deterministic and use an explicit, configurable product-level mapping, which may be based on product subcategories or individual products; the six broad top-level categories do not imply a uniform rate within each category. The generator must not randomly assign a new rate to each order item. Product rates are copied to order items as purchase-time snapshots and must not be changed by later catalogue updates.

Shipping is a separately priced delivery service with its own VAT rate. Its default rate is 23.00%, configurable as a generator input. These VAT assumptions are a simplification for the synthetic project, not a complete implementation of Polish tax rules or legally authoritative classifications. Configure the product-level mapping during Stage 1.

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

Entity volumes, the history window, seed, target date, assortment population, and anomaly
settings remain configurable.

## 6. Technical Scope and Implementation Status

The following status reflects the current repository implementation. Later-stage
requirements below describe the target platform and are not claims of completed work.

| Area | Implemented | Planned |
|---|---|---|
| Data generation | Daily synthetic batches across the five domains | Further generator changes as needed |
| Ingestion and storage | Python incremental/idempotent ingestion; PostgreSQL `raw` schema with 14 business tables and `raw.ingestion_batches` | Broader orchestration and operational monitoring |
| dbt | dbt Core 1.12.8 and dbt-postgres 1.11.0; 14 business sources; 12 staging views; 4 intermediate views; 5 dimensions; 6 facts | Expand analytical coverage only where required; returns analysis is not currently modeled |
| Orchestration and BI | — | Airflow and Power BI |
| Local environment and CI | — | Docker Compose and GitHub Actions |

### Data Generation and Ingestion

Python generates synthetic source data and ingests it into PostgreSQL.

The implemented ingestion layer supports incremental processing, idempotency,
validation, logging, and retryable recovery from failures.

### Data Storage

PostgreSQL is the implemented database platform.

The Raw layer preserves source-oriented data and ingestion metadata.

### Data Transformation

The implemented dbt transformation architecture comprises:

- 12 staging views
- 4 intermediate views
- 11 mart tables: 5 dimensions and 6 facts

The staging and intermediate layers are views; marts are tables. Sources and models
have dbt documentation and tests for key integrity, relationships, status domains, and
selected financial and inventory rules. The two Returns source tables are not currently
represented by a staging model or mart, so return-rate and returned-product analytics
remain out of scope pending a modeling decision.

### Orchestration

Apache Airflow is planned to coordinate the pipeline, including dependencies, retries,
scheduling, and backfills.

### Data Quality

pytest validates Python behavior. dbt tests cover keys, important source relationships,
status domains, and selected cross-model financial and inventory invariants.

### Business Intelligence

Power BI is planned to consume curated analytical models.

The initial reporting areas will include:

- Operations
- Finance
- Inventory and Logistics

### CI/CD

GitHub Actions automation is planned.

Docker Compose is planned to provide a reproducible local environment.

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
