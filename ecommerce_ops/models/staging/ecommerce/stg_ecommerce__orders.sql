select
    -- Primary and foreign keys
    order_id,
    customer_id,

    -- Order details
    created_at,
    order_status,
    cancelled_at,
    completed_at,

    -- Shipping address
    shipping_city,
    shipping_postal_code,
    shipping_address,

    -- Shipping charges
    shipping_fee_net,
    shipping_vat_rate,

    -- Source metadata
    updated_at,
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'orders') }}
