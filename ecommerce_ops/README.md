# dbt project

This dbt Core project transforms PostgreSQL `raw` sources through three layers:

| Layer | Models | Materialization | Purpose |
|---|---:|---|---|
| Staging | 12 | Views | Select and standardize source records |
| Intermediate | 4 | Views | Integrate business calculations and process summaries |
| Marts | 11 | Tables | Expose 5 dimensions and 6 analytical facts |

The project declares all 14 business tables in `raw` as sources. The returns and
return-items sources are not currently staged or modeled as a returns fact; return-rate
and returned-product analysis is not available in the marts.

## Local profile and commands

The profile name is `ecommerce_ops`, configured outside the repository in
`%USERPROFILE%\.dbt\profiles.yml`. Its development target uses database
`ecommerce_ops_dev` and schema `analytics`; dbt generates the layer schemas
`analytics_staging`, `analytics_intermediate`, and `analytics_marts`.

Run dbt commands from this directory:

```powershell
dbt parse
dbt test
dbt docs generate
```

`dbt build` creates or replaces relations in the configured target database. Run it
only against an approved development or isolated test database.
