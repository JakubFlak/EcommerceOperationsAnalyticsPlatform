{{ config(materialized='table') }}

select
    customer_id as customer_key,
    customer_id,

    first_name,
    last_name,
    email,
    phone,

    city,
    postal_code,

    customer_type,
    company_name,
    tax_id,

    created_at

from {{ ref('stg_ecommerce__customers') }}
