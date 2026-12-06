select
    order_item_id
from {{ ref('int_ecommerce__order_items') }}
where line_net_amount is distinct from round(
          quantity * unit_price_net - discount_amount_net,
          2
      )
   or line_vat_amount is distinct from round(
          (quantity * unit_price_net - discount_amount_net)
          * (vat_rate / 100.0),
          2
      )
   or line_gross_amount is distinct from line_net_amount + line_vat_amount
