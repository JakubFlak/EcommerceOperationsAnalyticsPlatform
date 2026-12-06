
# Architecture

This document describes both the implemented baseline and the planned target
architecture. Synthetic data generation, Python ingestion, PostgreSQL Raw storage, and
dbt staging are implemented. Intermediate and marts models, orchestration, and
consumption in Power BI are not yet implemented.

## 1. High-Level Architecture

The implemented path and planned downstream layers are:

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
dbt intermediate  [next]
        |
        v
dbt marts  [planned]
        |
        v
Power BI  [planned]
```

Airflow orchestration, Docker Compose infrastructure, and GitHub Actions CI are planned
target components, not part of the current implemented pipeline.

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

- Staging: implemented as 12 views that select and standardize source records. Source
  definitions cover all 14 business tables; the ingestion control table is excluded.
  Staging YAML defines 76 data tests, and the latest staging build and test run passed.
- Intermediate: planned next; intended for integrated business logic.
- Marts: planned; intended for dimensional and analytical datasets.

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

Power BI is planned to consume curated analytical datasets after those models are built.

The semantic model and measures should use consistent business definitions.

## 3. Data Flow

1. Synthetic source data is generated. **Implemented.**
2. Python ingestion validates and loads source records into PostgreSQL Raw. **Implemented.**
3. dbt transforms the raw business sources into staging views. **Implemented.**
4. Intermediate models integrate business processes. **Planned next.**
5. Marts expose curated analytical datasets. **Planned.**
6. Airflow orchestration and Power BI consumption. **Planned.**

## 4. Data Modeling Principles

The analytical layer will follow dimensional modeling principles.

Every fact table must have:

- A clearly defined grain.
- A business meaning.
- Appropriate foreign keys.
- Documented measures.
- A defined relationship to dimensions.

Dimensions will use surrogate keys where appropriate.

Slowly Changing Dimensions Type 2 will be implemented only where historical attribute changes are analytically relevant.

## 5. Reliability Principles

The implemented ingestion and staging layers support incremental, idempotent loading,
batch metadata, and basic dbt data-quality tests. Broader reliability capabilities remain
target requirements:

- Incremental ingestion.
- Idempotent processing.
- Explicit ingestion timestamps.
- Source identifiers.
- Duplicate detection.
- Data quality tests.
- Pipeline logging.
- Recovery and reprocessing.

## 6. Security

Secrets must never be committed to Git.

Local credentials will be provided through environment variables.

The future AI Analyst will use a separate read-only database user with restricted access to curated models.
