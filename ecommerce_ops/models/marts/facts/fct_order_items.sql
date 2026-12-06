{{ config(materialized='table') }}

select
    oi.order_item_id,
    oi.order_id,

    to_char(
        (o.created_at at time zone 'Europe/Warsaw')::date,
        'YYYYMMDD'
    )::integer as date_key,

    o.customer_id as customer_key,
    oi.product_id as product_key,

    o.created_at as order_created_at,

    oi.quantity,
    oi.unit_price_net,
    oi.vat_rate,
    oi.discount_amount_net,

    oi.line_net_amount,
    oi.line_vat_amount,
    oi.line_gross_amount

from {{ ref('int_ecommerce__order_items') }} oi

inner join {{ ref('stg_ecommerce__orders') }} o
    on oi.order_id = o.order_id