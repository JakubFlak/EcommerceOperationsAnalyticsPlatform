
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

Python / Faker → PostgreSQL → dbt → Airflow → Power BI

Docker Compose provides a reproducible local environment, while GitHub Actions automates code validation and CI workflows.

## Technology Stack

| Area | Technology |
|---|---|
| Data generation | Python, Faker |
| Data ingestion | Python, Pydantic |
| Database | PostgreSQL |
| Data transformation | dbt Core, SQL |
| Orchestration | Apache Airflow |
| Environment | Docker Compose |
| Testing | pytest, dbt tests |
| CI/CD | GitHub Actions |
| Visualization | Power BI |
| Version control | Git, GitHub |

## Project Status

**Current stage:** Synthetic Data Generation

The project is being developed incrementally, with an emphasis on maintainability, data reliability, and realistic business logic.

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
- [Roadmap](docs/ROADMAP.md)
- [Synthetic Data Generator](docs/SYNTHETIC_DATA_GENERATOR.md)

## Future Extensions

A separate AI Analyst application is planned as a later extension.

It will use natural language to query curated analytical datasets through a controlled, read-only SQL interface.

Planned technologies include PydanticAI, Ollama, and Streamlit.
