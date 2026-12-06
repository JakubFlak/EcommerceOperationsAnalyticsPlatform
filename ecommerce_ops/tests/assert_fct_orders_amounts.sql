select
    order_id
from {{ ref('fct_orders') }}
where order_gross_amount is distinct from items_gross_amount + shipping_fee_gross
   or order_gross_amount is distinct from order_net_amount + order_vat_amount
