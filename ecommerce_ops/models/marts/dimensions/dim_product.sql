{{ config(materialized='table') }}

select
    product_id as product_key,
    product_id,

    sku,
    product_name,
    category,
    brand,

    unit_price_net,
    vat_rate,

    is_active,
    created_at

from {{ ref('stg_ecommerce__products') }}
