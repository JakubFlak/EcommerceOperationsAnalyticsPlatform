{{ config(materialized='table') }}

with date_spine as (

    select
        generate_series(
            date '2025-01-01',
            date '2027-12-31',
            interval '1 day'
        )::date as date_day

)

select
    to_char(date_day, 'YYYYMMDD')::integer as date_key,
    date_day,

    extract(year from date_day)::integer as year,
    extract(quarter from date_day)::integer as quarter,
    extract(month from date_day)::integer as month,

    to_char(date_day, 'FMMonth') as month_name,
    to_char(date_day, 'YYYY-MM') as year_month,

    extract(day from date_day)::integer as day_of_month,
    extract(isodow from date_day)::integer as day_of_week,
    to_char(date_day, 'FMDay') as day_name,

    extract(week from date_day)::integer as week_of_year,

    extract(isodow from date_day) in (6, 7) as is_weekend,

    date_day = date_trunc('month', date_day)::date
        as is_month_start,

    date_day = (
        date_trunc('month', date_day)
        + interval '1 month - 1 day'
    )::date as is_month_end

from date_spine
