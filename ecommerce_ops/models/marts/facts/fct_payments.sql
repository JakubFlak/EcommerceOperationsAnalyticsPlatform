{{ config(materialized='table') }}

with payments as (

    select
        payment_id,
        order_id,
        payment_method,
        amount_gross,
        payment_status,
        provider_reference,
        created_at,
        processed_at,
        updated_at
    from {{ ref('stg_payments__payments') }}

)

select
    payment_id,
    order_id,

    to_char(
        (created_at at time zone 'Europe/Warsaw')::date,
        'YYYYMMDD'
    )::integer as date_key,

    created_at as payment_created_at,
    processed_at as payment_processed_at,
    updated_at as payment_updated_at,

    payment_method,
    payment_status,
    amount_gross,
    provider_reference,

    case
        when processed_at is null then null
        else extract(epoch from (processed_at - created_at)) / 60.0
    end as processing_duration_minutes,

    payment_status = 'succeeded' as is_successful

from payments
