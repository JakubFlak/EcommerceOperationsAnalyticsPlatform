select
    -- Primary and foreign keys
    movement_id,
    warehouse_id,
    product_id,

    -- Movement details
    movement_type,
    quantity_change,
    reference_type,
    reference_id,

    -- Timestamps
    occurred_at,
    created_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'inventory_movements') }}
