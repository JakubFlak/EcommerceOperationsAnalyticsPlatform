select
    -- Primary and foreign keys
    shipment_id,
    order_id,
    warehouse_id,

    -- Shipment details
    carrier,
    tracking_number,
    shipment_status,

    -- Delivery timestamps
    promised_delivery_at,
    shipped_at,
    delivered_at,

    -- Timestamps
    created_at,
    updated_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'shipments') }}
