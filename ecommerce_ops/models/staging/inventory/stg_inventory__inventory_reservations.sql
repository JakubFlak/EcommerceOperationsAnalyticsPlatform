select
    -- Primary and foreign keys
    reservation_id,
    order_id,
    warehouse_id,
    product_id,

    -- Reservation details
    quantity,
    reservation_status,

    -- Timestamps
    created_at,
    updated_at,
    released_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'inventory_reservations') }}
