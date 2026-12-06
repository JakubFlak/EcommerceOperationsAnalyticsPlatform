select
    -- Primary and foreign keys
    shipment_event_id,
    shipment_id,

    -- Event details
    event_type,
    event_description,
    event_location,

    -- Timestamps
    occurred_at,
    created_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'shipment_events') }}
