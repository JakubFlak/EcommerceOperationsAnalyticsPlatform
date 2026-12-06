select
    -- Primary and foreign keys
    refund_id,
    payment_id,
    return_id,

    -- Refund details
    amount_gross,
    refund_status,
    reason,

    -- Timestamps
    requested_at,
    processed_at,
    updated_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'refunds') }}