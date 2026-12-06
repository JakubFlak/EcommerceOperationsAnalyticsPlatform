select
    -- Primary and foreign keys
    payment_id,
    order_id,

    -- Payment details
    payment_method,
    amount_gross,
    payment_status,
    provider_reference,

    -- Timestamps
    created_at,
    processed_at,
    updated_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'payments') }}