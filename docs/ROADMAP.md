# Project Roadmap

**Current position:** Stages 0–2 are complete. dbt staging in Stage 3 is complete;
Intermediate is the next implementation step. Stages after that remain planned.

## Stage 0 — Project Design

- [x] Create GitHub repository
- [x] Initialize local Git repository
- [x] Create and review project documentation
- [x] Define and finalize architecture
- [x] Define business processes
- [x] Define source entities
- [x] Review consistency of source models and business processes
- [x] Define analytical model grains
- [x] Define initial KPI catalog
- [x] Finalize repository structure

## Stage 1 — Synthetic Data Generation

- [x] Design synthetic data generation approach
- [x] Apply the configurable initial baseline: 12-month history, 50,000 orders, 10,000 customers, 1,000 products, 3 warehouses, approximately 100,000 order items, and random seed 42
- [x] Require explicit history end date and incremental target date
- [x] Define warehouse assortments containing approximately 60% of the product catalog per warehouse
- [x] Initialize stock with opening inventory movements
- [x] Implement customer and product generation
- [x] Implement order and order item generation
- [x] Implement payment generation
- [x] Implement inventory generation
- [x] Implement shipment generation
- [x] Implement returns and refunds
- [x] Add configurable realistic operational anomalies
- [x] Support historical and incremental generation

## Stage 2 — Python Ingestion and PostgreSQL

- [x] Set up PostgreSQL
- [x] Design and create the Raw layer (14 business tables plus `raw.ingestion_batches`)
- [x] Implement Python ingestion modules
- [x] Implement batch and input validation
- [x] Implement incremental loading
- [x] Ensure idempotency
- [x] Implement logging and error handling
- [x] Add ingestion tests

## Stage 3 — dbt and Analytical Modeling

- [x] Initialize dbt project (dbt Core 1.12.8, dbt-postgres 1.11.0)
- [x] Define all 14 business tables as dbt sources; exclude the technical ingestion table
- [x] Implement 12 staging view models
- [x] Add staging data tests (76 defined; latest staging build and test run passed)
- [ ] Implement intermediate models — **next**
- [x] Design dimensional model
- [x] Define fact and dimension grains
- [ ] Implement facts and dimensions
- [x] Define initial KPI catalog
- [ ] Implement incremental models where appropriate
- [ ] Generate dbt documentation

## Stage 4 — Airflow Orchestration

- [ ] Set up Airflow
- [ ] Define pipeline DAGs
- [ ] Implement dependencies
- [ ] Configure retries
- [ ] Support backfills
- [ ] Add execution monitoring

## Stage 5 — Data Quality and Reliability

- [ ] Define data quality rules
- [ ] Implement cross-source reconciliation
- [ ] Implement freshness monitoring
- [ ] Detect operational anomalies
- [ ] Improve recovery and reprocessing
- [ ] Document failure scenarios

## Stage 6 — CI/CD and Environment

- [ ] Complete Docker Compose environment
- [ ] Configure environment variables
- [ ] Implement GitHub Actions workflows
- [ ] Automate Python validation
- [ ] Automate dbt validation
- [ ] Document local setup

## Stage 7 — Power BI

- [ ] Connect Power BI to analytical models
- [ ] Design semantic model
- [ ] Define DAX measures
- [ ] Build Operations dashboard
- [ ] Build Finance dashboard
- [ ] Build Inventory and Logistics dashboard

## Stage 8 — AI Analyst

- [ ] Design application architecture
- [ ] Integrate Ollama
- [ ] Implement PydanticAI agent
- [ ] Provide dbt metadata and metric definitions
- [ ] Generate SQL from natural language
- [ ] Validate SQL using SQLGlot
- [ ] Implement read-only database access
- [ ] Build Streamlit interface
- [ ] Create evaluation dataset

## Stage 9 — Portfolio and Documentation

- [x] Complete README
- [x] Document architecture
- [x] Add architecture diagram
- [x] Document setup and execution
- [ ] Add dashboard screenshots
- [ ] Prepare project demonstration
