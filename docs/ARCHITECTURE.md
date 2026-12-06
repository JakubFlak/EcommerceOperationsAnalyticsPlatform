
# Architecture

This document describes the implemented baseline and planned target architecture.
Synthetic data generation, Python ingestion, PostgreSQL Raw storage, and all three dbt
modeling layers are implemented. Orchestration and Power BI consumption are not yet
implemented.

## 1. High-Level Architecture

The implemented path and planned operational/consumption components are:

```text
Synthetic source data
        |
        v
Python ingestion  [implemented]
        |
        v
PostgreSQL raw  [implemented: 14 business tables + ingestion_batches]
        |
        v
dbt staging  [implemented: 12 views]
        |
        v
dbt intermediate  [implemented: 4 views]
        |
        v
dbt marts  [implemented: 5 dimensions + 6 facts]
        |
        v
Power BI  [planned]
```

The dbt project declares 14 raw business sources, builds 12 staging views, 4
intermediate views, and 11 mart tables. The two returns sources are declared but are
not currently staged or represented by a returns fact; return-rate and returned-product
analysis are therefore outside the implemented marts. Airflow orchestration, Docker
Compose infrastructure, GitHub Actions CI, and Power BI are planned target components.

## 2. Architectural Components

### 2.1 Synthetic Source Systems

Python and Faker generate daily synthetic operational data.

Each source system represents an independent business application with its own entities, identifiers, and status conventions.

### 2.2 Ingestion Layer

Python ingestion currently loads generated daily batches into PostgreSQL. It:

- Reading generated source data.
- Validating batch manifests, file checksums, CSV structure, and input fields.
- Loading records into PostgreSQL.
- Tracking ingestion attempts in `raw.ingestion_batches`.
- Handling retries and preventing duplicate successful loads.
- Supporting chronological incremental batch processing.

The loader uses psycopg for database access and performs explicit input validation.

### 2.3 Storage Layer

PostgreSQL is the implemented data storage platform. It contains a `raw` schema with 14
business source tables and the technical `raw.ingestion_batches` control table.

Source tables preserve source-oriented records and ingestion metadata.

dbt's configured target database is `ecommerce_ops_dev`. The local dbt target schema is
`analytics`; dbt's staging, intermediate, and marts models resolve to
`analytics_staging`, `analytics_intermediate`, and `analytics_marts`.

### 2.4 Transformation Layer

dbt Core 1.12.8 with dbt-postgres 1.11.0 is responsible for SQL transformations. The
project is in `ecommerce_ops/`.

The target project has three logical transformation layers:

- Staging: 12 views select and standardize raw records. All 14 business tables have
  source definitions; the ingestion control table is excluded. Returns and return
  items remain source-only because the implemented marts do not model return analysis.
- Intermediate: 4 views contain order-item financial calculations, current inventory
  position, shipment performance, and order-level payment/refund summaries.
- Marts: 5 dimensions and 6 facts are materialized as tables. Dimensions cover date,
  customer, product, warehouse, and carrier. Facts cover orders, order items, payments,
  refunds, inventory movements, and shipments.

### 2.5 Orchestration Layer

Apache Airflow is planned to coordinate execution of the complete data pipeline.

Planned responsibilities include:

- Scheduling
- Task dependencies
- Retries
- Failure handling
- Backfills
- Execution monitoring

### 2.6 Analytics Layer

Power BI is planned to consume the implemented curated analytical datasets.

The semantic model and measures should use consistent business definitions.

## 3. Data Flow

1. Synthetic source data is generated. **Implemented.**
2. Python ingestion validates and loads source records into PostgreSQL Raw. **Implemented.**
3. dbt transforms the raw business sources into staging views. **Implemented.**
4. Intermediate models integrate business processes. **Implemented.**
5. Marts expose curated analytical datasets. **Implemented.**
6. Airflow orchestration and Power BI consumption. **Planned.**

## 4. Data Modeling Principles

The analytical layer follows dimensional modeling principles.

Every fact table must have:

- A clearly defined grain.
- A business meaning.
- Appropriate foreign keys.
- Documented measures.
- A defined relationship to dimensions.

Dimensions will use surrogate keys where appropriate.

Slowly Changing Dimensions Type 2 will be implemented only where historical attribute changes are analytically relevant.

## 5. Reliability Principles

The implemented ingestion layer supports incremental, idempotent loading and batch
metadata. dbt includes key, relationship, status-domain, and selected business-rule
tests. Scheduled orchestration, centralized end-to-end monitoring and alerting, and
automated backfill coordination remain target requirements.

## 6. Security

Secrets must never be committed to Git.

Local credentials will be provided through environment variables.

The future AI Analyst will use a separate read-only database user with restricted access to curated models.
