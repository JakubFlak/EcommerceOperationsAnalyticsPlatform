with order_item_amounts as (

    select
        order_item_id,
        order_id,
        product_id,
        quantity,
        unit_price_net,
        vat_rate,
        discount_amount_net,

        round(
            quantity * unit_price_net - discount_amount_net,
            2
        ) as line_net_amount,

        round(
            (quantity * unit_price_net - discount_amount_net)
            * (vat_rate / 100.0),
            2
        ) as line_vat_amount,

        created_at

    from {{ ref('stg_ecommerce__order_items') }}

)

select
    order_item_id,
    order_id,
    product_id,
    quantity,
    unit_price_net,
    vat_rate,
    discount_amount_net,
    line_net_amount,
    line_vat_amount,
    line_net_amount + line_vat_amount as line_gross_amount,
    created_at

from order_item_amounts
