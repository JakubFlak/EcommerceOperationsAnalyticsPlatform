select
    warehouse_id,
    product_id
from {{ ref('int_inventory__stock_position') }}
group by
    warehouse_id,
    product_id
having count(*) > 1
