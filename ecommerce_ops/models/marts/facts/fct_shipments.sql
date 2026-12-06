{{ config(materialized='table') }}

with shipment_performance as (

    select *
    from {{ ref('int_logistics__shipment_performance') }}

),

shipments as (

    select
        shipment_id,
        warehouse_id
    from {{ ref('stg_logistics__shipments') }}

)

select
    sp.shipment_id,
    sp.order_id,

    dw.warehouse_key,
    dc.carrier_key,

    to_char(
        (sp.shipped_at at time zone 'Europe/Warsaw')::date,
        'YYYYMMDD'
    )::integer as shipped_date_key,

    to_char(
        (sp.promised_delivery_at at time zone 'Europe/Warsaw')::date,
        'YYYYMMDD'
    )::integer as promised_delivery_date_key,

    to_char(
        (sp.delivered_at at time zone 'Europe/Warsaw')::date,
        'YYYYMMDD'
    )::integer as delivered_date_key,

    sp.shipment_status,
    sp.promised_delivery_at,
    sp.shipped_at,
    sp.delivered_at,

    sp.delivery_duration_hours,
    sp.is_delivered_on_time,
    sp.delay_hours

from shipment_performance sp

inner join shipments s
    on sp.shipment_id = s.shipment_id

inner join {{ ref('dim_warehouse') }} dw
    on s.warehouse_id = dw.warehouse_key

inner join {{ ref('dim_carrier') }} dc
    on sp.carrier = dc.carrier_name
