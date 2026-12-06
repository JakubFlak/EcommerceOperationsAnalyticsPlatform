select
    warehouse_id,
    product_id
from {{ ref('int_inventory__stock_position') }}
where available_quantity is distinct from on_hand_quantity - reserved_quantity
