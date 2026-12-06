select
    -- Primary key and business identifier
    product_id,
    sku,

    -- Product details
    product_name,
    category,
    brand,

    -- Pricing
    unit_price_net,
    vat_rate,

    -- Product status
    is_active,

    -- Timestamps
    created_at,
    updated_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'products') }}
