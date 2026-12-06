select
    -- Primary key
    warehouse_id,

    -- Warehouse details
    warehouse_name,
    city,
    is_active,

    -- Timestamps
    created_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'warehouses') }}
