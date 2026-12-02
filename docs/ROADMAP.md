
# Project Roadmap

## Stage 0 — Project Design

- [x] Create GitHub repository
- [x] Initialize local Git repository
- [ ] Create project documentation
- [ ] Define architecture
- [ ] Define business processes
- [ ] Define source entities
- [ ] Define analytical model grains
- [ ] Define initial KPI catalog
- [ ] Finalize repository structure

## Stage 1 — Synthetic Data Generation

- [ ] Design source schemas
- [ ] Implement customer and product generation
- [ ] Implement order and order item generation
- [ ] Implement payment generation
- [ ] Implement inventory generation
- [ ] Implement shipment generation
- [ ] Implement returns and refunds
- [ ] Add realistic operational anomalies
- [ ] Support historical and incremental generation

## Stage 2 — Python Ingestion and PostgreSQL

- [ ] Set up PostgreSQL
- [ ] Design Raw layer
- [ ] Implement ingestion modules
- [ ] Implement validation
- [ ] Implement incremental loading
- [ ] Ensure idempotency
- [ ] Implement logging and error handling
- [ ] Add ingestion tests

## Stage 3 — dbt and Analytical Modeling

- [ ] Initialize dbt project
- [ ] Implement staging models
- [ ] Implement intermediate models
- [ ] Design dimensional model
- [ ] Implement facts and dimensions
- [ ] Implement incremental models where appropriate
- [ ] Add dbt tests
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

- [ ] Complete README
- [ ] Document architecture
- [ ] Add architecture diagrams
- [ ] Document setup and execution
- [ ] Add dashboard screenshots
- [ ] Prepare project demonstration
