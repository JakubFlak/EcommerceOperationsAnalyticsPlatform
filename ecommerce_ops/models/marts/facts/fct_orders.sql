{{ config(materialized='table') }}

with order_items as (

    select
        order_id,
        count(*) as item_count,
        sum(quantity) as total_quantity,
        sum(line_net_amount) as items_net_amount,
        sum(line_vat_amount) as items_vat_amount,
        sum(line_gross_amount) as items_gross_amount
    from {{ ref('int_ecommerce__order_items') }}
    group by order_id

),

orders as (

    select
        order_id,
        customer_id,
        created_at,
        order_status,
        cancelled_at,
        completed_at,
        shipping_city,
        shipping_postal_code,
        shipping_fee_net,
        shipping_vat_rate
    from {{ ref('stg_ecommerce__orders') }}

),

payments as (

    select *
    from {{ ref('int_payments__order_payment_summary') }}

)

select
    o.order_id,

    to_char(
        (o.created_at at time zone 'Europe/Warsaw')::date,
        'YYYYMMDD'
    )::integer as date_key,

    o.customer_id as customer_key,

    o.created_at as order_created_at,
    o.order_status,
    o.cancelled_at,
    o.completed_at,

    o.shipping_city,
    o.shipping_postal_code,

    coalesce(oi.item_count, 0) as item_count,
    coalesce(oi.total_quantity, 0) as total_quantity,

    coalesce(oi.items_net_amount, 0) as items_net_amount,
    coalesce(oi.items_vat_amount, 0) as items_vat_amount,
    coalesce(oi.items_gross_amount, 0) as items_gross_amount,

    o.shipping_fee_net,

    round(
        o.shipping_fee_net * (o.shipping_vat_rate / 100.0),
        2
    ) as shipping_vat_amount,

    o.shipping_fee_net
        + round(
            o.shipping_fee_net * (o.shipping_vat_rate / 100.0),
            2
        ) as shipping_fee_gross,

    coalesce(oi.items_net_amount, 0)
        + o.shipping_fee_net as order_net_amount,

    coalesce(oi.items_vat_amount, 0)
        + round(
            o.shipping_fee_net * (o.shipping_vat_rate / 100.0),
            2
        ) as order_vat_amount,

    coalesce(oi.items_gross_amount, 0)
        + o.shipping_fee_net
        + round(
            o.shipping_fee_net * (o.shipping_vat_rate / 100.0),
            2
        ) as order_gross_amount,

    coalesce(p.payment_attempt_count, 0) as payment_attempt_count,
    coalesce(p.successful_payment_count, 0) as successful_payment_count,
    coalesce(p.successful_payment_amount, 0) as successful_payment_amount,
    coalesce(p.successful_refund_amount, 0) as successful_refund_amount,
    coalesce(p.net_paid_amount, 0) as net_paid_amount,
    coalesce(p.has_successful_payment, false) as has_successful_payment

from orders o

left join order_items oi
    on o.order_id = oi.order_id

left join payments p
    on o.order_id = p.order_id
