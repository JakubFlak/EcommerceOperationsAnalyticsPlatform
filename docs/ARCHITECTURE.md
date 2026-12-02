
# Architecture

## 1. High-Level Architecture

The platform follows a layered data architecture.

```text
                 SOURCE SYSTEMS
                       |
        +--------------+--------------+
        |              |              |
    E-commerce      Payments      Inventory
        |              |              |
        +--------------+--------------+
                       |
                  Logistics
                       |
                    Returns
                       |
                       v
               PYTHON INGESTION
                       |
                       v
                POSTGRESQL RAW
                       |
                       v
                  DBT CORE
                       |
          +------------+------------+
          |            |            |
       STAGING     INTERMEDIATE    MARTS
          |            |            |
          +------------+------------+
                       |
                       v
                    POWER BI
```

Airflow orchestrates the pipeline.

Docker Compose manages the local infrastructure.

GitHub Actions automates validation and CI.

## 2. Architectural Components

### 2.1 Synthetic Source Systems

Python and Faker generate synthetic operational data.

Each source system represents an independent business application with its own entities, identifiers, and status conventions.

### 2.2 Ingestion Layer

Python is responsible for:

- Reading generated source data.
- Validating input structures.
- Loading records into PostgreSQL.
- Tracking ingestion metadata.
- Handling duplicates and retries.
- Supporting incremental processing.

Pydantic will be used for structured validation where appropriate.

### 2.3 Storage Layer

PostgreSQL is the initial data storage platform.

The Raw layer preserves source-oriented records and ingestion metadata.

The database will also contain transformed analytical models produced by dbt.

### 2.4 Transformation Layer

dbt Core is responsible for SQL transformations.

The project uses three logical transformation layers:

- Staging: standardization and basic cleaning.
- Intermediate: business logic and integration across sources.
- Marts: dimensional models and analytical datasets.

### 2.5 Orchestration Layer

Apache Airflow coordinates the execution of the data pipeline.

Responsibilities include:

- Scheduling
- Task dependencies
- Retries
- Failure handling
- Backfills
- Execution monitoring

### 2.6 Analytics Layer

Power BI connects to curated analytical datasets.

The semantic model and measures should use consistent business definitions.

## 3. Data Flow

1. Synthetic source data is generated.
2. Python ingestion validates and loads source records.
3. Raw records are stored in PostgreSQL.
4. dbt transforms raw data into staging models.
5. Intermediate models integrate business processes.
6. Marts expose curated analytical datasets.
7. Airflow orchestrates and monitors execution.
8. Power BI consumes the analytical models.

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

The platform should support:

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
