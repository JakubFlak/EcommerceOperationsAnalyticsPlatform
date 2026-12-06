with refunds_by_payment as (
    select
        payment_id,
        sum(amount_gross) filter (
            where refund_status = 'succeeded'
        ) as successful_refund_amount
    from {{ ref('fct_refunds') }}
    group by payment_id
)

select
    p.payment_id
from {{ ref('fct_payments') }} as p
inner join refunds_by_payment as r
    on p.payment_id = r.payment_id
where p.payment_status <> 'succeeded'
   or r.successful_refund_amount > p.amount_gross
