{{ config(materialized='table') }}

select
    warehouse_id as warehouse_key,
    warehouse_id,

    warehouse_name,
    city,
    is_active,
    created_at

from {{ ref('stg_inventory__warehouses') }}
