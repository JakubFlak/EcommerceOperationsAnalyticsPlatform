with movement_summary as (

    select
        warehouse_id,
        product_id,
        sum(quantity_change) as on_hand_quantity

    from {{ ref('stg_inventory__inventory_movements') }}

    group by
        warehouse_id,
        product_id

),

reservation_summary as (

    select
        warehouse_id,
        product_id,
        sum(quantity) as reserved_quantity

    from {{ ref('stg_inventory__inventory_reservations') }}

    where reservation_status = 'active'

    group by
        warehouse_id,
        product_id

)

select
    coalesce(m.warehouse_id, r.warehouse_id) as warehouse_id,
    coalesce(m.product_id, r.product_id) as product_id,

    coalesce(m.on_hand_quantity, 0) as on_hand_quantity,
    coalesce(r.reserved_quantity, 0) as reserved_quantity,

    coalesce(m.on_hand_quantity, 0)
        - coalesce(r.reserved_quantity, 0) as available_quantity

from movement_summary m

full outer join reservation_summary r
    on m.warehouse_id = r.warehouse_id
    and m.product_id = r.product_id
