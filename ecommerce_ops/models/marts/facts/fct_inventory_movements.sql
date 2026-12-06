{{ config(materialized='table') }}

with movements as (
    select
        movement_id,
        warehouse_id,
        product_id,
        movement_type,
        quantity_change,
        reference_type,
        reference_id,
        occurred_at,
        created_at
    from {{ ref('stg_inventory__inventory_movements') }}
)

select
    movements.movement_id,
    warehouses.warehouse_key,
    products.product_key,

    to_char(
        (movements.occurred_at at time zone 'Europe/Warsaw')::date,
        'YYYYMMDD'
    )::integer as date_key,

    movements.movement_type,
    movements.reference_type,
    movements.reference_id,
    movements.quantity_change,
    movements.occurred_at,
    movements.created_at

from movements
inner join {{ ref('dim_warehouse') }} as warehouses
    on movements.warehouse_id = warehouses.warehouse_key
inner join {{ ref('dim_product') }} as products
    on movements.product_id = products.product_key
