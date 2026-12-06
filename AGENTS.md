
# AI Agent Instructions

## 1. Project Context

This repository contains an end-to-end e-commerce data platform.

The project focuses on reliable data pipelines, analytics engineering, dimensional modeling, and operational analytics.

Read the relevant documentation in `docs/` before implementing changes.

## 2. General Principles

- Follow the documented architecture.
- Prefer simple, maintainable solutions.
- Avoid unnecessary abstractions.
- Do not introduce technologies without a clear requirement.
- Do not modify unrelated parts of the repository.
- Preserve existing conventions.
- Explain important architectural decisions.

## 3. Technology Constraints and Current Status

The implemented baseline is Python, PostgreSQL, dbt Core, and pytest. The target platform
also includes:

- Python
- PostgreSQL
- dbt Core
- Apache Airflow
- Docker Compose
- pytest
- GitHub Actions
- Power BI

Apache Airflow, Docker Compose, GitHub Actions, and Power BI are target components, not
currently implemented pipeline capabilities. dbt staging is implemented; Intermediate
is the next modeling step. Keep documentation and implementation status explicit.

Do not introduce Kafka, Spark, Kubernetes, LangChain, LangGraph, MCP, or vector databases unless explicitly requested.

## 4. Python Guidelines

- Use type hints.
- Prefer clear and explicit code.
- Validate external input.
- Separate business logic from infrastructure code.
- Handle errors explicitly.
- Use logging instead of print statements in application code.
- Keep functions focused and testable.

## 5. SQL and dbt Guidelines

- Use clear and consistent naming.
- Document model purpose and grain.
- Prefer readable SQL.
- Use explicit column selection.
- Avoid unnecessary SELECT * in analytical models.
- Add appropriate dbt tests.
- Keep business definitions consistent across models.

## 6. Testing

- Add tests for meaningful business logic.
- Do not create tests that provide no practical value.
- Run relevant tests after changes.
- Never claim tests passed without actually running them.

## 7. Scope Control

Before implementing:

1. Understand the task.
2. Inspect relevant files.
3. Identify the smallest required change.
4. Follow existing architecture.
5. Ask for clarification if requirements conflict.

Do not independently redesign the platform.

## 8. Git Guidelines

- Use descriptive commit messages.
- Do not commit secrets or local data.
- Do not rewrite Git history unless explicitly requested.
- Keep changes focused and reviewable.

## 9. Communication

When completing a task, report:

- What was changed.
- Which files were modified.
- Which tests were executed.
- Whether tests passed.
- Any remaining limitations or decisions.
