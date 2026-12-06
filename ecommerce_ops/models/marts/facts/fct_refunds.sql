{{ config(materialized='table') }}

with refunds as (
    select
        refund_id,
        payment_id,
        return_id,
        amount_gross,
        refund_status,
        reason,
        requested_at,
        processed_at,
        updated_at
    from {{ ref('stg_payments__refunds') }}
),

payments as (
    select
        payment_id,
        order_id
    from {{ ref('stg_payments__payments') }}
)

select
    refunds.refund_id,
    refunds.payment_id,
    payments.order_id,
    refunds.return_id,

    to_char(
        (refunds.requested_at at time zone 'Europe/Warsaw')::date,
        'YYYYMMDD'
    )::integer as date_key,

    refunds.requested_at as refund_requested_at,
    refunds.processed_at as refund_processed_at,
    refunds.updated_at as refund_updated_at,

    refunds.amount_gross,
    refunds.refund_status,
    refunds.reason as refund_reason,

    case
        when refunds.processed_at is null then null
        else extract(
            epoch from (refunds.processed_at - refunds.requested_at)
        ) / 60.0
    end as processing_duration_minutes

from refunds
inner join payments
    on refunds.payment_id = payments.payment_id
