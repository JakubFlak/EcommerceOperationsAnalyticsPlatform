select
    -- Primary and foreign keys
    order_item_id,
    order_id,
    product_id,

    -- Purchase details
    quantity,
    unit_price_net,
    vat_rate,
    discount_amount_net,

    -- Timestamps
    created_at,
    updated_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'order_items') }}