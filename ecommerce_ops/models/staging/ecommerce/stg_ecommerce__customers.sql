select
    -- Primary key
    customer_id,

    -- Personal details
    first_name,
    last_name,
    email,
    phone,

    -- Address
    city,
    postal_code,

    -- Customer classification
    customer_type,
    company_name,
    tax_id,

    -- Timestamps
    created_at,
    updated_at,

    -- Source metadata
    ingestion_batch_id,
    source_file_name,
    ingested_at

from {{ source('ecommerce', 'customers') }}
