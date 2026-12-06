with shipments as (

    select
        shipment_id,
        order_id,
        carrier,
        shipment_status,
        promised_delivery_at,
        shipped_at,
        delivered_at,

        extract(
            epoch from (delivered_at - shipped_at)
        ) / 3600.0 as delivery_duration_hours,

        case
            when delivered_at is null
                or promised_delivery_at is null
                then null
            else delivered_at <= promised_delivery_at
        end as is_delivered_on_time,

        case
            when delivered_at is null
                or promised_delivery_at is null
                then null
            else greatest(
                extract(
                    epoch from (delivered_at - promised_delivery_at)
                ) / 3600.0,
                0
            )
        end as delay_hours

    from {{ ref('stg_logistics__shipments') }}

)

select *
from shipments
