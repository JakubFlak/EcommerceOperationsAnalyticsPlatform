select
    -- Primary and foreign keys
    order_status_history_id,
    order_id,

    -- Status change
    order_status,
    changed_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'order_status_history') }}