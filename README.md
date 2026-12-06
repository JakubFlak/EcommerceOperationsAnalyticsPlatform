
# E-commerce Operations & Analytics Platform

An end-to-end data platform designed to integrate, transform, and analyze operational data from a simulated e-commerce business.

The project focuses on building reliable data pipelines and analytical models that support business-critical processes across order management, payments, inventory, logistics, and returns.

## Business Context

The platform simulates PizzaLab, a medium-sized Polish specialist e-commerce store selling pizza-making equipment, ingredients, and accessories to home customers (B2C) and professional pizzerias (B2B).

The initial scope is Poland-only and PLN-only, with simplified Polish VAT assumptions and no international sales or multi-currency support. PizzaLab operates three warehouses in Poland.

The initial product taxonomy covers Ovens & Equipment, Flour & Dough, Cheese & Dairy, Sauces & Toppings, Pizza Accessories, and Pizzeria Supplies. These are product categories, not separate source systems or database domains.

Data originates from multiple independent business systems, each responsible for a different part of the order-to-cash process.

The source model has exactly five domains: E-commerce, Payments, WMS / Inventory, Logistics, and Returns.

The platform integrates these sources into a consistent analytical environment.

## Key Business Areas

- Order lifecycle and fulfillment
- Payment processing and reconciliation
- Inventory management
- Shipment and delivery performance
- Returns and refunds
- Revenue and profitability analysis
- Data quality and pipeline reliability

## Architecture

Synthetic data → Python ingestion → PostgreSQL `raw` → dbt staging → intermediate → marts

All three dbt modeling layers are implemented. Airflow orchestration and Power BI
reporting are planned; the architecture document distinguishes implemented components
from the complete target platform.

Docker Compose and GitHub Actions are also planned.

## Technology Stack

| Area | Technology |
|---|---|
| Data generation | Python, Faker (implemented) |
| Data ingestion | Python (implemented) |
| Database | PostgreSQL (implemented) |
| Data transformation | dbt Core 1.12.8, dbt-postgres 1.11.0 (staging, intermediate, and marts implemented) |
| Orchestration | Apache Airflow (planned) |
| Environment | Docker Compose (planned) |
| Testing | pytest and dbt data-quality tests (implemented) |
| CI/CD | GitHub Actions (planned) |
| Visualization | Power BI (planned) |
| Version control | Git, GitHub |
| Python environment | `uv` (implemented) |

## Project Status

**Implemented:** Synthetic daily data generation, incremental and idempotent Python
ingestion into PostgreSQL, the `raw` schema (14 business source tables plus
`raw.ingestion_batches`), and dbt models comprising 12 staging views, 4 intermediate
views, 5 dimensions, and 6 facts. All 14 business tables are declared as sources; the
technical ingestion control table is excluded. Return and return-item sources are not
currently modeled in marts, so return-rate and returned-product analysis is not
available.

**Planned:** Airflow orchestration, deployment automation, and Power BI.

The dbt project is in `ecommerce_ops/`. Its local profile is named `ecommerce_ops` and
must target database `ecommerce_ops_dev`, with target schema `analytics`, where the
`raw` sources are available. The project config assigns staging, intermediate, and marts
models to `analytics_staging`, `analytics_intermediate`, and `analytics_marts`,
respectively. The local profile is not committed to this repository.

`dbt test` is read-only against the configured relations. `dbt build` creates or replaces
models in the configured target; use it only against an approved development or isolated
test database.

## Local Development

Use Python 3.12 and `uv` from the repository root. Set up the Python version and
project environment with:

```powershell
uv python install 3.12
uv sync
```

Run Python commands and tests through `uv`:

```powershell
uv run python -m ecommerce_ops.synthetic_data

$env:PYTHONPATH = "src"
uv run pytest
```

PostgreSQL integration tests require `TEST_DATABASE_URL` to point to a dedicated test
database. They are skipped when it is not configured.

Manage dependencies in `pyproject.toml` with `uv`:

```powershell
uv add "package>=1,<2"
uv add --dev "pytest>=8,<9"
uv remove package
```

## Documentation

- [Project Specification](docs/PROJECT_SPECIFICATION.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Business Processes](docs/BUSINESS_PROCESSES.md)
- [Data Dictionary](docs/DATA_DICTIONARY.md)
- [Raw Schema](docs/RAW_SCHEMA.md)
- [Analytical Model](docs/ANALYTICAL_MODEL.md)
- [KPI Catalog](docs/KPI_CATALOG.md)
- [Roadmap](docs/ROADMAP.md)
- [Synthetic Data Generator](docs/SYNTHETIC_DATA_GENERATOR.md)

## Future Extensions

A separate AI Analyst application is planned as a later extension.

It will use natural language to query curated analytical datasets through a controlled, read-only SQL interface.

Planned technologies include PydanticAI, Ollama, and Streamlit.
